"""Tests for session_snapshot.py, run by `nix flake check` (see flake.nix) or
directly: `python3 -m unittest claude/session_snapshot_test.py`.
"""

import datetime
import os
import shlex
import sys
import tempfile
import unittest
from unittest import mock

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import session_snapshot as ss  # noqa: E402

NOW = datetime.datetime(2026, 12, 4, 9, 11, 30,
                        tzinfo=datetime.timezone(datetime.timedelta(hours=1)))
SERVER = 1795766276


def row(index, name, pid, cwd, command="zsh", auto="0", layout="L"):
    return [str(SERVER), "main", str(index), name, auto, layout, str(pid),
            command, cwd]


# Window 1: supervisor, typed into a shell (zsh 100 > caffeinate 101 >
# claude 102). Window 2: a window whose command is claude (caffeinate 200 >
# claude 201). Window 3: a plain shell, auto-named. Window 4: two panes,
# Claude in the second one's shell.
ROWS = [
    row(1, "supervisor", 100, "/Users/daniel/Dema.ai", ".claude-wrapped"),
    row(2, "Member tools", 200, "/Users/daniel/Dema.ai", ".claude-wrapped"),
    row(3, "dotfiles", 300, "/Users/daniel/dotfiles", auto="1"),
    row(4, "Split", 400, "/Users/daniel/notes", "nvim", layout="abcd,1x1"),
    row(4, "Split", 410, "/Users/daniel/Dema.ai/w", ".claude-wrapped",
        layout="abcd,1x1"),
]
PROCS = {
    100: (1, "/bin/zsh"), 101: (100, "caffeinate"),
    102: (101, ".claude-wrapped"),
    200: (1, "caffeinate"), 201: (200, ".claude-wrapped"),
    300: (1, "-zsh"),
    400: (1, "zsh"), 410: (1, "zsh"), 411: (410, ".claude-wrapped"),
    900: (1, ".claude-wrapped"),
}
AGENTS = [
    {"pid": 102, "sessionId": "sup", "name": "supervisor",
     "cwd": "/Users/daniel/Dema.ai", "status": "busy"},
    {"pid": 201, "sessionId": "s-1642", "name": "ship-EXP-1642",
     "cwd": "/Users/daniel/Dema.ai", "status": "busy"},
    {"pid": 411, "sessionId": "s-w", "name": None,
     "cwd": "/Users/daniel/Dema.ai/w", "status": "idle",
     "waitingFor": None},
    # Not in tmux, e.g. a background session.
    {"pid": 900, "sessionId": "bg", "name": "bg", "cwd": "/", "status": "idle"},
]


def snapshot():
    return ss.build_snapshot(ROWS, AGENTS, PROCS, NOW)


def launch_argv(entry):
    return shlex.split(entry["launch"])


class BuildSnapshotTest(unittest.TestCase):
    def test_groups_panes_into_windows(self):
        s = snapshot()
        self.assertEqual(s["tmuxServerStart"], SERVER)
        self.assertEqual(s["takenAt"], "2026-12-04T09:11:30+01:00")
        self.assertEqual([(w["index"], w["name"], len(w["panes"]))
                          for w in s["windows"]],
                         [(1, "supervisor", 1), (2, "Member tools", 1),
                          (3, "dotfiles", 1), (4, "Split", 2)])
        self.assertEqual([w["autoName"] for w in s["windows"]],
                         [False, False, True, False])

    def test_maps_claude_to_its_pane_through_wrappers(self):
        panes = [p for w in snapshot()["windows"] for p in w["panes"]]
        self.assertEqual([p["claude"] and p["claude"]["sessionId"]
                          for p in panes],
                         ["sup", "s-1642", None, None, "s-w"])

    def test_tells_claude_in_a_shell_from_claude_as_window_command(self):
        windows = snapshot()["windows"]
        self.assertTrue(windows[0]["panes"][0]["claude"]["inShell"])
        self.assertFalse(windows[1]["panes"][0]["claude"]["inShell"])
        self.assertTrue(windows[3]["panes"][1]["claude"]["inShell"])


class PlanTest(unittest.TestCase):
    def plan_after_restart(self):
        # A fresh tmux server: the supervisor's window and Alacritty's
        # first window, a shell in ~/dotfiles.
        live = ss.build_snapshot(
            [ROWS[0], row(2, "dotfiles", 300, "/Users/daniel/dotfiles",
                          auto="1")],
            [AGENTS[0]], PROCS, NOW)["windows"]
        return ss.plan(snapshot(), live, [AGENTS[0]])

    def test_restores_only_what_is_missing(self):
        self.assertEqual([e["name"] for e in self.plan_after_restart()],
                         ["Member tools", "Split"])

    def test_skips_sessions_live_by_id_or_name(self):
        live = snapshot()["windows"]
        renamed = dict(AGENTS[1], sessionId="new-id")
        self.assertEqual(ss.plan(snapshot(), live, [renamed, AGENTS[2]]),
                         [])

    def test_restores_one_plain_window_per_missing_copy(self):
        s = snapshot()
        s["windows"].append(dict(s["windows"][2], index=5))
        live = [s["windows"][2]]
        names = [e["name"] for e in ss.plan(s, live, AGENTS)]
        self.assertEqual(names.count("dotfiles"), 1)

    def test_resumes_claude_window_with_its_own_command(self):
        entry = self.plan_after_restart()[0]
        argv = launch_argv(entry)
        self.assertEqual(argv[:5], ["tmux", "new-window", "-d", "-t",
                                    "main:"])
        self.assertIn("Member tools", argv)
        cmd = argv[argv.index("--") + 1:]
        self.assertEqual(cmd[:9], [
            "direnv", "exec", "/Users/daniel/Dema.ai", "caffeinate", "-s",
            "claude", "--resume", "s-1642", "--name"])
        self.assertEqual(cmd[9], "ship-EXP-1642")
        self.assertIn("You were mid-turn", cmd[10])
        self.assertIn("09:11 on Dec 4", cmd[10])

    def test_wraps_claude_that_ran_in_a_shell(self):
        entry = self.plan_after_restart()[1]
        steps = entry["launch"].split(" && ")
        self.assertEqual(len(steps), 3)
        split = shlex.split(steps[1])
        self.assertEqual(split[:6], ["tmux", "split-window", "-d", "-t",
                                     "$w", "-c"])
        shell = split[split.index("--") + 1:]
        self.assertEqual(shell[:2], ["zsh", "-ic"])
        self.assertTrue(shell[2].endswith("; exec zsh"))
        inner = shlex.split(shell[2][:-len("; exec zsh")])
        self.assertEqual(inner[7], "s-w")
        self.assertNotIn("--name", inner)
        self.assertIn("otherwise reply in one line", inner[-1])
        self.assertIn("run set-state again", inner[-1])
        self.assertEqual(shlex.split(steps[2])[-1], "abcd,1x1")

    def test_auto_named_window_keeps_automatic_rename(self):
        live = snapshot()["windows"][:2]
        entry = ss.plan(snapshot(), live, AGENTS[:3])[0]
        self.assertEqual(entry["name"], "dotfiles")
        self.assertEqual(entry["claude"], [])
        argv = launch_argv(entry)
        self.assertNotIn("-n", argv)
        self.assertNotIn("--", argv)

    def test_creates_a_missing_tmux_session_once(self):
        entries = ss.plan(snapshot(), [], [])
        self.assertEqual([launch_argv(e)[1] for e in entries],
                         ["new-session", "new-window", "new-window"])
        self.assertEqual(launch_argv(entries[0])[3:5], ["-s", "main"])


class PreviousSnapshotTest(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        patcher = mock.patch.object(ss, "STATE", tmp.name)
        patcher.start()
        self.addCleanup(patcher.stop)

    def test_picks_newest_snapshot_of_an_earlier_server(self):
        old = snapshot()
        ss.write(old)
        ss.write(dict(old, takenAt="2026-12-04T09:12:30+01:00"))
        ss.write(dict(old, takenAt="2026-12-04T09:20:00+01:00",
                      tmuxServerStart=SERVER + 1000))
        path = ss.previous_snapshot(SERVER + 1000)
        self.assertTrue(path.endswith(f"2026-12-04T091230_{SERVER}.json"))
        self.assertEqual(ss.load(path)["windows"], old["windows"])

    def test_nothing_after_this_server_was_restored(self):
        ss.write(snapshot())
        open(ss.marker(SERVER + 1000), "w").close()
        self.assertIsNone(ss.previous_snapshot(SERVER + 1000))

    def test_keeps_each_servers_last_snapshot_longer(self):
        old = snapshot()
        for minute in ("09:10", "09:11"):
            ss.write(dict(old, takenAt=f"2026-12-04T{minute}:00+01:00"))
        open(ss.marker(SERVER + 1000), "w").close()
        paths = ss.snapshot_files()
        week = 7 * 24 * 3600
        for path in paths + [ss.marker(SERVER + 1000)]:
            os.utime(path, (NOW.timestamp() - week,) * 2)
        ss.prune(NOW.timestamp())
        self.assertEqual(ss.snapshot_files(), paths[-1:])
        self.assertTrue(os.path.exists(ss.marker(SERVER + 1000)))
        ss.prune(NOW.timestamp() + 30 * 24 * 3600)
        self.assertEqual(ss.snapshot_files(), [])
        self.assertFalse(os.path.exists(ss.marker(SERVER + 1000)))

    def test_nothing_without_an_earlier_server(self):
        ss.write(snapshot())
        self.assertIsNone(ss.previous_snapshot(SERVER))


if __name__ == "__main__":
    unittest.main()
