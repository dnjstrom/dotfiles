"""Tests for window_state.py, run by `nix flake check` (see flake.nix) or
directly: `python3 -m unittest claude/window_state_test.py`.
"""

import contextlib
import io
import json
import os
import sys
import tempfile
import unittest

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import window_state as ws  # noqa: E402

T = 1797400000.0  # a turn's start, in epoch seconds
NOW = T + 600
DIM, RESET, RULE = "\x1b[2m", "\x1b[0m", "\x1b[38;5;244m" + "─" * 40


def harness(status, at, **extra):
    """Claude Code's session record; its times are epoch milliseconds."""
    return {"status": status, "statusUpdatedAt": int(at * 1000),
            "startedAt": int((T - 3600) * 1000), **extra}


def facts(**kw):
    base = {"harness": None, "turn": {}, "dialog": {}, "declared": {}}
    base.update(kw)
    return base


def ended(at=T + 60, **kw):
    """A turn that started at T and ended at `at`, by the hooks."""
    return {"startedAt": T, "endedAt": at, "lastLine": "All done.", **kw}


def state(f, now=NOW):
    return ws.derive(f, now)[0]


class Activity(unittest.TestCase):
    def test_hook_event_newer_than_a_lagging_harness_file(self):
        # Stop ran, but Claude Code still reads busy from the turn's start.
        f = facts(harness=harness("busy", T), turn=ended())
        self.assertEqual(state(f, T + 61), "finished")

    def test_dialog_hook_newer_than_harness_busy_needs_and_rings(self):
        f = facts(harness=harness("busy", T), turn={"startedAt": T},
                  dialog={"at": T + 5, "agent": "main", "note": "permission: Bash"})
        self.assertEqual(ws.derive(f, NOW),
                         ("needs", "permission: Bash", f"dialog:{T + 5}"))

    def test_harness_newer_than_hooks_esc_ends_the_turn(self):
        f = facts(harness=harness("idle", T + 30), turn={"startedAt": T},
                  interrupted=True)
        self.assertEqual(state(f), "idle")

    def test_turn_ending_without_stop_or_marker_is_finished(self):
        # An API error or rate limit: no Stop, no interruption marker.
        f = facts(harness=harness("idle", T + 30), turn={"startedAt": T})
        self.assertEqual(state(f), "finished")

    def test_tie_goes_to_the_hook(self):
        f = facts(harness=harness("busy", T + 60), turn=ended(T + 60))
        self.assertEqual(state(f, T + 61), "finished")

    def test_mixed_units_are_compared_as_seconds(self):
        # Harness ms (T + 10 s) is older than the hook's end (T + 60 s);
        # compared raw, the ms value would always win.
        f = facts(harness=harness("busy", T + 10), turn=ended(T + 60))
        self.assertEqual(state(f, T + 61), "finished")

    def test_shell_status_is_turn_over(self):
        f = facts(harness=harness("shell", T + 30), turn={"startedAt": T})
        self.assertEqual(state(f), "finished")

    def test_harness_only_session_on_the_old_hook(self):
        self.assertEqual(state(facts(harness=harness("busy", T))), "working")
        self.assertEqual(state(facts(harness=harness("idle", T))), "finished")

    def test_harness_only_dialog_needs_without_a_bell(self):
        f = facts(harness=harness("waiting", T, waitingFor="input needed"))
        self.assertEqual(ws.derive(f, NOW),
                         ("needs", "waiting for input needed", None))

    def test_answered_dialog_is_working_again(self):
        f = facts(turn={"startedAt": T},
                  dialog={"at": T + 5, "agent": "main", "answeredAt": T + 9})
        self.assertEqual(state(f), "working")


class States(unittest.TestCase):
    def test_new_session(self):
        f = facts(harness={"status": "idle", "statusUpdatedAt": int(T * 1000),
                           "startedAt": int(T * 1000)})
        self.assertEqual(ws.derive(f, NOW), ("idle", "new session", None))
        self.assertEqual(ws.derive(facts(), NOW), ("idle", "new session", None))

    def test_background_tasks_dont_hide_draft_or_review(self):
        # Case 1: preview servers and PR watches kept windows on waiting.
        # The harness reads shell (idle with background shells).
        for wait in ("draft", "review"):
            f = facts(harness=harness("shell", T + 61), turn=ended(),
                      pr_wait=(wait, "mh#140 Judge usage"), seen_at=NOW)
            self.assertEqual(state(f), wait)

    def test_background_agents_are_working(self):
        # Case 6: a session ran review rounds in background subagents after
        # its turn ended and declared waiting; Claude Code stays busy.
        f = facts(harness=harness("busy", T + 10), turn=ended(),
                  pr_wait=("draft", "x"),
                  declared={"state": "waiting", "note": "review round 1",
                            "at": T + 30})
        self.assertEqual(ws.derive(f, NOW),
                         ("working", "background: review round 1", None))
        f["declared"] = {"state": "done", "note": "", "at": T + 30}
        self.assertEqual(ws.derive(f, NOW),
                         ("working", "background: agents", None))
        # A question asked meanwhile still shows.
        f["declared"] = {"state": "needs", "note": "q", "at": T + 30}
        self.assertEqual(state(f), "needs")
        # Once Claude Code records idle, the turn's outcome shows.
        f = facts(harness=harness("idle", T + 61), turn=ended())
        self.assertEqual(state(f), "finished")

    def test_supervisor_reported_windows(self):
        # Sessions on an old hook: harness facts only, plus their PRs.
        old = harness("idle", T + 60)
        self.assertEqual(state(facts(harness=old, pr_wait=("draft", "mh#140"),
                                     seen_at=NOW)), "draft")
        self.assertEqual(state(facts(harness=old, pr_wait=("review", "mh#132"),
                                     seen_at=NOW)), "review")

    def test_declared_needs_shows_once_the_turn_ends(self):
        declared = {"state": "needs", "note": "decide: merge?", "at": T + 30}
        busy = facts(turn={"startedAt": T}, declared=declared)
        self.assertEqual(state(busy), "working")
        f = facts(turn=ended(), declared=declared)
        self.assertEqual(ws.derive(f, NOW),
                         ("needs", "decide: merge?", f"declared:{T + 30}"))

    def test_reply_clears_declared_needs(self):
        # Case 2: a reply queued mid-turn, delivered after the flag.
        f = facts(turn=ended(), replied=True, seen_at=NOW,
                  declared={"state": "needs", "note": "x", "at": T + 30})
        self.assertEqual(state(f), "idle")

    def test_next_prompt_retires_the_declaration(self):
        f = facts(turn=ended(T + 100, startedAt=T + 50), seen_at=NOW,
                  declared={"state": "waiting", "note": "CI", "at": T + 30})
        self.assertEqual(state(f), "idle")

    def test_working_beats_everything_but_needs(self):
        # A running turn read as an idle draft or as unsent text.
        f = facts(turn={"startedAt": T}, unsent="yes, commit it",
                  pr_wait=("draft", "x"))
        self.assertEqual(ws.derive(f, NOW), ("working", "", None))
        f["dialog"] = {"at": T + 5, "agent": "main", "note": "q"}
        self.assertEqual(state(f), "needs")

    def test_unsent_beats_the_rest(self):
        f = facts(turn=ended(), unsent="yes, commit it", pr_wait=("draft", "x"))
        self.assertEqual(ws.derive(f, NOW),
                         ("unsent", "unsent: yes, commit it", None))

    def test_precedence(self):
        # needs > working > unsent > draft > finished > review > waiting > idle
        f = facts(turn=ended(), pr_wait=("review", "x"))
        self.assertEqual(state(f), "finished")
        f["seen_at"] = NOW
        self.assertEqual(state(f), "review")
        f = facts(turn=ended(), pr_wait=("draft", "x"))
        self.assertEqual(state(f), "draft")
        f = facts(turn={"startedAt": T}, pr_wait=("draft", "x"))
        self.assertEqual(state(f), "working")
        # A declared wait is usually on the PRs' reviews: review shows more.
        f = facts(turn=ended(), seen_at=NOW, pr_wait=("review", "x"),
                  declared={"state": "waiting", "note": "CI", "at": T + 30})
        self.assertEqual(state(f), "review")

    def test_declared_waiting_hides_drafts_until_the_session_resumes(self):
        # Case 5: a session waiting on background replays showed its drafts
        # as ready for review.
        f = facts(harness=harness("shell", T + 61), turn=ended(),
                  pr_wait=("draft", "demmy#261"),
                  declared={"state": "waiting", "note": "replays",
                            "at": T + 30})
        self.assertEqual(ws.derive(f, NOW),
                         ("waiting", "waiting: replays", None))

    def test_declared_waiting_is_not_finished(self):
        f = facts(turn=ended(),
                  declared={"state": "waiting", "note": "CI", "at": T + 30})
        self.assertEqual(ws.derive(f, NOW), ("waiting", "waiting: CI", None))

    def test_declared_done_falls_back_to_the_inferred_state(self):
        f = facts(turn=ended(),
                  declared={"state": "done", "note": "", "at": T + 30})
        self.assertEqual(state(f), "finished")

    def test_seen(self):
        self.assertEqual(state(facts(turn=ended(), looked_at=True)), "idle")
        # Focus in the same second as the turn's end counts as seen.
        self.assertEqual(state(facts(turn=ended(T + 60.7), seen_at=T + 60)),
                         "idle")
        self.assertEqual(state(facts(turn=ended(T + 60.7), seen_at=T + 59)),
                         "finished")

    def test_supervisor_is_never_finished_or_waiting(self):
        f = facts(turn=ended(), supervisor=True,
                  declared={"state": "waiting", "note": "x", "at": T + 30})
        self.assertEqual(state(f), "idle")
        f["dialog"] = {"at": T + 70, "agent": "main", "note": "q"}
        self.assertEqual(state(f), "needs")


class StopGuard(unittest.TestCase):
    def guard(self, message, **kw):
        hook_input = {"last_assistant_message": message, **kw}
        return ws.stop_guard(hook_input, {"turn": {"startedAt": T},
                                          "declared": kw.pop("declared", {})})

    def test_plain_question_is_blocked_once(self):
        # Case 3: a question in plain text, without AskUserQuestion.
        self.assertEqual(self.guard("Done.\n\nShould it merge alone?")["decision"],
                         "block")
        self.assertIsNone(self.guard("Should it?", stop_hook_active=True))

    def test_no_question_or_already_declared(self):
        self.assertIsNone(self.guard("Done? Yes.\n\nAll merged."))
        self.assertIsNone(self.guard("See `a?b` and https://x.io/?q=1"))
        hook_input = {"last_assistant_message": "Merge it?"}
        self.assertIsNone(ws.stop_guard(hook_input, {
            "turn": {"startedAt": T},
            "declared": {"state": "done", "at": T + 1}}))

    def test_subagents_and_supervisor_pass(self):
        self.assertIsNone(self.guard("Merge?", agent_id="a1"))
        self.assertIsNone(ws.stop_guard({"last_assistant_message": "Merge?"},
                                        {"supervisor": True}))


class Parsing(unittest.TestCase):
    def box(self, line):
        return "\n".join(["history", RULE, line, RULE, "", "  auto mode on"])

    def test_unsent_text(self):
        # Case 4, as captured from a live session on 2.1.311.
        self.assertEqual(ws.unsent_text(self.box("\x1b[39m❯\xa0hello draft")),
                         "hello draft")
        self.assertEqual(ws.unsent_text(
            self.box(f"\x1b[39m❯ {DIM}Try \"refactor nvim.lua\"{RESET}")), "")
        self.assertEqual(ws.unsent_text(self.box("\x1b[39m❯ ")), "")
        # Earlier ❯ lines are sent messages, and dialog options aren't
        # between rules.
        history = ("\x1b[48;5;237m❯ sent before\n" + RULE + "\n❯ \n" + RULE)
        self.assertEqual(ws.unsent_text(history), "")
        self.assertEqual(ws.unsent_text("❯ 1. Yes\n  2. No"), "")
        # Color arguments aren't attributes: 2 in 38;2;r;g;b isn't dim.
        truecolor = "\n".join(
            ["x", RULE, "\x1b[38;2;200;100;50m❯\x1b[39m hello", RULE])
        self.assertEqual(ws.unsent_text(truecolor), "hello")
        # A long reply wraps onto further rows of the box.
        wrapped = "\n".join(["x", RULE, "❯\xa0a long reply that", "  wraps on", RULE])
        self.assertEqual(ws.unsent_text(wrapped), "a long reply that wraps on")

    def test_replied_since(self):
        entries = [
            {"type": "queue-operation", "operation": "enqueue",
             "content": "<task-notification>", "timestamp": "2026-12-16T08:00:10Z"},
            {"type": "queue-operation", "operation": "enqueue",
             "content": "yes, go", "timestamp": "2026-12-16T08:00:05Z"},
        ]
        since = ws.parse_time("2026-12-16T08:00:00Z")
        self.assertTrue(ws.replied_since(entries, since))
        self.assertFalse(ws.replied_since(entries, since + 6))
        # A prompt typed at the idle prompt; tool results are lists.
        prompt = [{"type": "user", "timestamp": "2026-12-16T08:00:20Z",
                   "message": {"content": "go ahead"}},
                  {"type": "user", "timestamp": "2026-12-16T08:00:30Z",
                   "message": {"content": [{"type": "tool_result"}]}}]
        self.assertTrue(ws.replied_since(prompt, since + 6))
        self.assertFalse(ws.replied_since(prompt, since + 25))
        # A compaction's summary isn't Daniel's.
        summary = [{"type": "user", "timestamp": "2026-12-16T08:00:20Z",
                    "isCompactSummary": True,
                    "message": {"content": "This session is being continued"}}]
        self.assertFalse(ws.replied_since(summary, since))

    def test_interrupted_since(self):
        entries = [{"type": "user", "timestamp": "2026-12-16T08:00:05.120Z",
                    "message": {"content": [{"type": "text",
                                             "text": ws.INTERRUPTED + "]"}]}}]
        since = ws.parse_time("2026-12-16T08:00:00Z")
        self.assertTrue(ws.interrupted_since(entries, since))
        self.assertFalse(ws.interrupted_since(entries, since + 10))

    def test_pr_links_cache_reads_only_complete_appended_lines(self):
        def link(n, ts):
            return json.dumps({"type": "pr-link", "timestamp": ts,
                               "prUrl": f"https://github.com/o/mh/pull/{n}",
                               "prRepository": "o/mh", "prNumber": n},
                              separators=(",", ":")) + "\n"
        with tempfile.TemporaryDirectory() as d:
            path = os.path.join(d, "t.jsonl")
            with open(path, "w") as f:
                f.write(link(1, "2026-12-16T08:00:00Z") + link(2, "2026-12-16T08:00:00Z")[:30])
            links, cache = ws.read_pr_links({}, path)
            self.assertEqual(list(links), ["https://github.com/o/mh/pull/1"])
            with open(path, "w") as f:
                f.write(link(1, "2026-12-16T08:00:00Z") + link(2, "2026-12-16T08:00:00Z"))
            links, cache = ws.read_pr_links(cache, path)
            self.assertEqual(len(links), 2)
            # Another transcript path starts over.
            other = os.path.join(d, "u.jsonl")
            open(other, "w").close()
            self.assertEqual(ws.read_pr_links(cache, other)[0], {})

    def test_pr_wait(self):
        links = {f"u{n}": {"at": T, "repo": "o/mh", "number": n}
                 for n in (1, 2, 3)}
        prs = {"u1": {"state": "OPEN", "draft": False, "decision": "REVIEW_REQUIRED",
                      "title": "A"},
               "u2": {"state": "MERGED", "draft": False}}
        self.assertEqual(ws.pr_wait(links, prs, T + 60), ("draft", "mh#3"))
        self.assertEqual(ws.pr_wait(links, prs, T + 7200), ("review", "mh#1 A"))
        prs["u1"]["decision"] = "APPROVED"
        self.assertIsNone(ws.pr_wait(links, prs, T + 7200))

    def test_last_line_and_question(self):
        self.assertEqual(ws.last_line("**Done.**\n\n- Merge it?\n"), "Merge it?")
        self.assertTrue(ws.asks_question("x\n\nShip it?"))


class Hooks(unittest.TestCase):
    """The hooks' fact writes and events, with tmux and refresh stubbed."""

    def setUp(self):
        self.dir = tempfile.TemporaryDirectory()
        self.saved = (ws.STATE, ws.SUPERVISOR_STATE, ws.refresh, ws.tmux)
        ws.STATE = os.path.join(self.dir.name, "state")
        ws.SUPERVISOR_STATE = os.path.join(self.dir.name, "supervisor")
        os.makedirs(ws.SUPERVISOR_STATE)
        ws.refresh = lambda pane, now: None
        ws.tmux = lambda *args: ""
        os.environ.pop("CLAUDE_SUPERVISOR", None)

    def tearDown(self):
        ws.STATE, ws.SUPERVISOR_STATE, ws.refresh, ws.tmux = self.saved
        self.dir.cleanup()

    def events(self):
        path = os.path.join(ws.SUPERVISOR_STATE, "events.jsonl")
        if not os.path.exists(path):
            return []
        with open(path) as f:
            return [json.loads(line)["event"] for line in f]

    def test_turn_events_and_guard(self):
        ws.run_hook("prompt", {"session_id": "s"}, "%1", T)
        out = io.StringIO()
        with contextlib.redirect_stdout(out):
            ws.run_hook("stop", {"session_id": "s",
                                 "last_assistant_message": "Merge it?"}, "%1", T + 9)
        self.assertEqual(json.loads(out.getvalue())["decision"], "block")
        # Blocked: no end recorded, no done event.
        self.assertNotIn("endedAt", ws.read_fact("s", "turn"))
        ws.declare("needs", "merge?", "s", "", T + 10)
        ws.run_hook("stop", {"session_id": "s", "stop_hook_active": True,
                             "last_assistant_message": "Merge it?"}, "%1", T + 11)
        self.assertEqual(ws.read_fact("s", "turn")["endedAt"], T + 11)
        self.assertEqual(self.events(), ["running", "done"])

    def test_supervisor_events_are_not_logged(self):
        os.environ["CLAUDE_SUPERVISOR"] = "1"
        try:
            ws.run_hook("prompt", {"session_id": "s"}, "%1", T)
        finally:
            del os.environ["CLAUDE_SUPERVISOR"]
        self.assertEqual(self.events(), [])

    def test_dialog_is_answered_by_the_same_agent_only(self):
        ws.run_hook("prompt", {"session_id": "s"}, "%1", T)
        ws.run_hook("asking", {"session_id": "s", "agent_id": "a1",
                               "tool_name": "Bash"}, "%1", T + 1)
        ws.run_hook("answered", {"session_id": "s", "tool_name": "Bash"}, "%1", T + 2)
        self.assertNotIn("answeredAt", ws.read_fact("s", "dialog"))
        ws.run_hook("answered", {"session_id": "s", "agent_id": "a1",
                                 "tool_name": "Bash"}, "%1", T + 3)
        self.assertEqual(ws.read_fact("s", "dialog")["answeredAt"], T + 3)
        self.assertEqual(self.events(), ["running", "needs-input"])

    def test_guarded_turn_keeps_the_question_as_its_last_line(self):
        ws.run_hook("prompt", {"session_id": "s"}, "%1", T)
        with contextlib.redirect_stdout(io.StringIO()):
            ws.run_hook("stop", {"session_id": "s",
                                 "last_assistant_message": "Ship it?"}, "%1", T + 9)
        ws.declare("needs", "ship?", "s", "", T + 10)
        ws.run_hook("stop", {"session_id": "s", "stop_hook_active": True,
                             "last_assistant_message": ""}, "%1", T + 11)
        self.assertEqual(ws.read_fact("s", "turn")["lastLine"], "Ship it?")

    def test_each_dialog_of_a_turn_is_recorded(self):
        # A poll showed working while the first dialog's tool ran, so its
        # answer may not have been recorded; the next dialog is still new.
        calls = []
        ws.tmux = lambda *args: calls.append(args) or ""
        ws.run_hook("prompt", {"session_id": "s"}, "%1", T)
        ws.run_hook("asking", {"session_id": "s", "tool_name": "Bash"}, "%1", T + 5)
        ws.run_hook("asking", {"session_id": "s", "tool_name": "Edit"}, "%1", T + 90)
        dialog = ws.read_fact("s", "dialog")
        self.assertEqual((dialog["at"], dialog["note"]), (T + 90, "permission: Edit"))
        # AskUserQuestion fires PreToolUse and PermissionRequest: one dialog.
        ws.run_hook("asking", {"session_id": "s", "tool_name": "Edit"}, "%1", T + 91)
        self.assertEqual(ws.read_fact("s", "dialog")["at"], T + 90)
        self.assertIn(("set-option", "-p", "-t", "%1", "@claude-dialog", "1"), calls)
        # Another tool of the agent finishing doesn't answer it.
        ws.run_hook("answered", {"session_id": "s", "tool_name": "Read"}, "%1", T + 92)
        self.assertNotIn("answeredAt", ws.read_fact("s", "dialog"))
        ws.run_hook("answered", {"session_id": "s", "tool_name": "Edit"}, "%1", T + 95)
        self.assertEqual(calls[-1], ("set-option", "-pu", "-t", "%1", "@claude-dialog"))

    def test_subagent_stop_is_ignored(self):
        ws.run_hook("stop", {"session_id": "s", "agent_id": "a1",
                             "last_assistant_message": "Merge?"}, "%1", T)
        self.assertEqual(ws.read_fact("s", "turn"), {})
        self.assertEqual(self.events(), [])


class Refresh(unittest.TestCase):
    """refresh against a fake tmux: bell once per needs instance, seen-at
    recorded while watched, ended sessions dropped, the poll logs nothing."""

    def setUp(self):
        self.dir = tempfile.TemporaryDirectory()
        self.saved = (ws.STATE, ws.SUPERVISOR_STATE, ws.SESSIONS, ws.tmux,
                      ws.capture_panes, ws.ring_bell, ws.pid_alive)
        ws.STATE = os.path.join(self.dir.name, "state")
        ws.SUPERVISOR_STATE = os.path.join(self.dir.name, "supervisor")
        ws.SESSIONS = os.path.join(self.dir.name, "sessions")
        os.makedirs(ws.SESSIONS)
        os.makedirs(ws.SUPERVISOR_STATE)
        self.options = {"state": "", "note": "", "seen": ""}
        self.pane_session = ""
        self.needs_since = ""
        self.client_window = "@9"
        self.rings = []
        ws.tmux = self.fake_tmux
        ws.capture_panes = lambda panes: {p: "" for p in panes}
        ws.ring_bell = self.rings.append
        ws.pid_alive = lambda pid: True
        self.write_harness("busy", T)

    def tearDown(self):
        (ws.STATE, ws.SUPERVISOR_STATE, ws.SESSIONS, ws.tmux,
         ws.capture_panes, ws.ring_bell, ws.pid_alive) = self.saved
        self.dir.cleanup()

    def write_harness(self, status, at):
        with open(os.path.join(ws.SESSIONS, "1.json"), "w") as f:
            json.dump({**harness(status, at), "pid": 1, "sessionId": "s",
                       "kind": "interactive", "entrypoint": "cli",
                       "tmux": "main:@1.%1"}, f)

    def fake_tmux(self, *args):
        if args[0] == "list-panes":
            o = self.options
            return (f"@1\t%1\t/dev/ttys001\t{self.pane_session}\t{o['seen']}"
                    f"\t{o['state']}\t{self.needs_since}\t{o['note']}\n")
        if args[0] == "list-clients":
            return self.client_window + "\n"
        if args[0] == "set-option" and "-w" in args:
            key = {"@claude-state": "state", "@claude-note": "note",
                   "@claude-seen-at": "seen"}[args[4]]
            self.options[key] = args[5]
        if args[0] == "set-option" and "-wu" in args:
            if args[4] == "@claude-needs-since":
                self.needs_since = ""
            else:
                self.options[{"@claude-state": "state",
                              "@claude-note": "note"}[args[4]]] = ""
        return ""

    def test_bell_rings_once_per_dialog(self):
        ws.write_fact("s", "turn", {"startedAt": T})
        ws.write_fact("s", "dialog", {"at": T + 5, "agent": "main", "note": "q"})
        ws.refresh(None, T + 6)
        ws.refresh(None, T + 66)
        self.assertEqual(self.options["state"], "needs")
        self.assertEqual(self.rings, ["/dev/ttys001"])
        self.assertFalse(os.path.exists(
            os.path.join(ws.SUPERVISOR_STATE, "events.jsonl")))

    def test_needs_seen_while_watched_never_rings(self):
        self.client_window = "@1"
        ws.write_fact("s", "turn", {"startedAt": T})
        ws.write_fact("s", "dialog", {"at": T + 5, "agent": "main", "note": "q"})
        ws.refresh(None, T + 6)
        self.client_window = "@9"
        ws.refresh(None, T + 66)
        self.assertEqual(self.rings, [])

    def test_watched_through_turn_end_stays_idle_after_leaving(self):
        self.client_window = "@1"
        ws.write_fact("s", "turn", ended())
        ws.refresh(None, T + 61)
        self.assertEqual(self.options["state"], "idle")
        self.write_harness("idle", T + 60.2)
        self.client_window = "@9"
        ws.refresh(None, T + 121)
        self.assertEqual(self.options["state"], "idle")

    def test_seen_compares_with_the_stop_not_the_later_idle_record(self):
        # Stop's derive runs while Claude Code still reads busy; it records
        # idle a moment later, in the next second.
        self.client_window = "@1"
        ws.write_fact("s", "turn", ended(T + 60.8))
        ws.refresh(None, T + 60.8)
        self.write_harness("idle", T + 61.2)
        self.client_window = "@9"
        ws.refresh(None, T + 100)
        self.assertEqual(self.options["state"], "idle")

    def test_windows_from_before_count_as_seen(self):
        self.write_harness("idle", T)
        self.options["state"] = "idle"
        ws.refresh(None, T + 60)
        self.assertEqual(self.options["state"], "idle")
        self.assertEqual(self.options["seen"], str(int(T + 60)))

    def test_only_windows_from_before_count_as_seen(self):
        # A window the new code derived and Daniel never focused (an
        # overnight run) isn't taken as seen.
        ws.write_fact("s", "state", {"state": "draft"})
        ws.write_fact("s", "turn", ended())
        self.write_harness("idle", T + 60.2)
        self.options["state"] = "draft"
        ws.refresh(None, T + 120)
        self.assertEqual(self.options["state"], "finished")

    def test_needs_daniel_flags_from_before_carry_over(self):
        self.write_harness("idle", T)
        self.options.update(state="needs", note="decide: merge?", seen="")
        self.needs_since = str(int(T - 30))
        ws.refresh(None, T + 60)
        self.assertEqual((self.options["state"], self.options["note"]),
                         ("needs", "decide: merge?"))
        self.assertEqual(ws.read_fact("s", "declared")["at"], T - 30)

    def test_new_session_doesnt_inherit_another_panes_needs(self):
        self.write_harness("idle", T)
        self.options.update(state="needs", note="permission: Bash", seen=str(int(T)))
        ws.refresh(None, T + 60)
        self.assertEqual(ws.read_fact("s", "declared"), {})
        self.assertEqual(self.rings, [])

    def test_crashed_session_clears_the_window(self):
        # No SessionEnd and no live record: Claude Code's records hold
        # another session, so the pane's own option doesn't count.
        ws.write_fact("s", "turn", {"startedAt": T})
        self.pane_session = "s"
        self.options["state"] = "working"
        with open(os.path.join(ws.SESSIONS, "1.json"), "w") as f:
            json.dump({**harness("busy", T), "pid": 1, "sessionId": "o",
                       "kind": "interactive", "entrypoint": "cli",
                       "tmux": "main:@2.%2"}, f)
        ws.refresh(None, T + 60)
        self.assertEqual(self.options["state"], "")

    def test_reply_in_the_transcript_retires_a_declaration(self):
        # Sessions on the old hook record no prompts; the transcript does.
        path = os.path.join(self.dir.name, "t.jsonl")
        with open(path, "w") as f:
            f.write(json.dumps({"type": "user", "timestamp": "2026-12-16T08:00:20Z",
                                "message": {"content": "go"}}) + "\n")
        at = ws.parse_time("2026-12-16T08:00:00Z")
        self.write_harness("idle", at + 30)
        ws.write_fact("s", "turn", {"transcript": path})
        ws.write_fact("s", "declared", {"state": "needs", "note": "x", "at": at})
        self.options["state"] = "needs"
        self.options["seen"] = str(int(at + 40))
        ws.refresh(None, at + 60)
        self.assertEqual(self.options["state"], "idle")
        self.assertEqual(self.rings, [])
        # Kept once the reply scrolls out of the transcript's tail.
        open(path, "w").close()
        ws.refresh(None, at + 120)
        self.assertEqual(self.options["state"], "idle")

    def test_multi_line_note_is_one_line(self):
        # The picker reads a line per window: a line break listed strays.
        # A note written before broke over lines too, and refresh's own
        # reading of the panes.
        self.write_harness("idle", T)
        self.options.update(state="needs", note="old:\n- x\n- y")
        ws.write_fact("s", "turn", ended())
        ws.write_fact("s", "declared", {"state": "needs", "at": T + 30,
                                        "note": "question:\n- a\n- b\tc"})
        ws.refresh("%1", T + 120)
        self.assertEqual((self.options["state"], self.options["note"]),
                         ("needs", "question: - a - b c"))

    def test_pr_link_in_the_transcript_shows_draft(self):
        path = os.path.join(self.dir.name, "t.jsonl")
        url = "https://github.com/o/mh/pull/7"
        with open(path, "w") as f:
            f.write(json.dumps({"type": "pr-link", "timestamp": "2026-12-16T08:00:00Z",
                                "prUrl": url, "prRepository": "o/mh",
                                "prNumber": 7}, separators=(",", ":")) + "\n")
        with open(os.path.join(ws.SUPERVISOR_STATE, "prs.json"), "w") as f:
            json.dump({url: {"state": "OPEN", "draft": True, "title": "T"}}, f)
        ws.write_fact("s", "turn", ended(transcript=path))
        self.write_harness("idle", T + 60.2)
        ws.refresh(None, T + 120)
        self.assertEqual((self.options["state"], self.options["note"]),
                         ("draft", "draft to review: mh#7 T"))

    def test_ended_session_clears_the_window(self):
        ws.write_fact("s", "turn", {"startedAt": T})
        ws.refresh(None, T + 1)
        self.assertEqual(self.options["state"], "working")
        ws.write_fact("s", "turn", {"startedAt": T, "exitedAt": T + 2})
        ws.refresh(None, T + 3)
        self.assertEqual(self.options["state"], "")
        self.assertEqual(ws.read_fact("s", "state")["state"], "working")


if __name__ == "__main__":
    unittest.main()
