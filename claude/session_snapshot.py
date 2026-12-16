"""Records Daniel's tmux windows and the Claude Code session in each, so the
supervisor can bring them back after a restart or crash.

`session-snapshot` (run every minute by a launchd agent, see
configuration.nix) writes every tmux window's session, name, layout and
panes, with each pane's cwd, program and Claude session (ID, name, busy or
idle), to ~/.local/state/session-snapshots/. Snapshots are kept for two
days, but each tmux server's last one for 30, so a long weekend switched
off doesn't lose the windows to restore.
The session ID comes from the live session, not the pane's start command:
it changes on /clear and on resume.

`session-snapshot plan [FILE]` prints, as JSON, the windows in FILE that
aren't open now, each with a `launch` shell command that recreates it and
resumes its Claude session with a prompt saying it was restarted. Without
FILE it plans from the newest snapshot of an earlier tmux server, i.e. from
before the reboot or tmux crash, unless `session-snapshot mark-restored`
already ran for this server: after a restore, windows closed on purpose
mustn't come back on the next supervisor start. A Claude session counts as
open when a live session has its ID or name, and a window without Claude
when one with its name and cwd is open.
"""

import datetime
import glob
import json
import os
import shlex
import subprocess
import sys
import time

STATE = os.path.join(
    os.environ.get("XDG_STATE_HOME", os.path.expanduser("~/.local/state")),
    "session-snapshots")
KEEP_SECONDS = 2 * 24 * 3600
KEEP_LAST_SECONDS = 30 * 24 * 3600
SHELLS = {"zsh", "bash", "sh", "fish"}
PANE_FORMAT = "\t".join([
    "#{start_time}", "#{session_name}", "#{window_index}", "#{window_name}",
    "#{automatic-rename}", "#{window_layout}", "#{pane_pid}",
    "#{pane_current_command}", "#{pane_current_path}",
])


def run(*argv):
    return subprocess.run(argv, capture_output=True, text=True,
                          check=True).stdout


def read_panes():
    """tmux's panes as format rows, or None when no tmux server runs."""
    try:
        out = run("tmux", "list-panes", "-a", "-F", PANE_FORMAT)
    except subprocess.CalledProcessError:
        return None
    return [line.split("\t", 8) for line in out.splitlines() if line]


def read_processes():
    """{pid: (ppid, command name)} for every process."""
    procs = {}
    for line in run("ps", "-A", "-o", "pid=,ppid=,comm=").splitlines():
        pid, ppid, comm = line.split(None, 2)
        procs[int(pid)] = (int(ppid), comm)
    return procs


def read_agents():
    return json.loads(run("claude", "agents", "--json"))


def is_shell(comm):
    return os.path.basename(comm).lstrip("-") in SHELLS


def pane_of(pid, pane_pids, procs):
    """The pane pid among pane_pids that pid runs under, if any."""
    seen = set()
    while pid and pid not in seen:
        if pid in pane_pids:
            return pid
        seen.add(pid)
        pid = procs.get(pid, (0, ""))[0]
    return None


def build_snapshot(rows, agents, procs, now):
    pane_pids = {int(row[6]) for row in rows}
    claude_by_pane = {}
    for agent in agents:
        pane = pane_of(agent["pid"], pane_pids, procs)
        if pane is not None:
            claude_by_pane[pane] = agent

    windows = []
    for (start, session, index, name, auto, layout, pid, command,
         cwd) in rows:
        if not windows or (windows[-1]["session"],
                           windows[-1]["index"]) != (session, int(index)):
            windows.append({
                "session": session, "index": int(index), "name": name,
                "autoName": auto == "1", "layout": layout, "panes": [],
            })
        pane = {"cwd": cwd, "command": command, "claude": None}
        agent = claude_by_pane.get(int(pid))
        if agent:
            pane["claude"] = {
                "sessionId": agent["sessionId"],
                "name": agent.get("name"),
                "cwd": agent["cwd"],
                "status": agent.get("status"),
                "waitingFor": agent.get("waitingFor"),
                # The window closes when Claude exits, unless Claude runs
                # in a shell.
                "inShell": is_shell(procs.get(int(pid), (0, ""))[1]),
            }
        windows[-1]["panes"].append(pane)
    return {
        "takenAt": now.isoformat(timespec="seconds"),
        "tmuxServerStart": int(rows[0][0]),
        "windows": windows,
    }


def resume_prompt(claude, taken_at):
    when = datetime.datetime.fromisoformat(taken_at).strftime(
        "%H:%M on %b %-d")
    prompt = (
        "This session stopped in a restart or crash and has just been "
        f"resumed (last seen running at {when}). Background shells, "
        "Monitors, cron jobs and dex stacks from before are gone.")
    # This prompt retires what the session declared with set-state before.
    declare = (
        " Before ending the turn, run set-state again if it still waits:"
        " `set-state needs` on Daniel, `set-state waiting` on anything"
        " else.")
    if claude["status"] != "idle":
        return prompt + (
            " You were mid-turn: re-check where you were, restart whatever"
            " you need, and continue.") + declare
    return prompt + (
        " If you were waiting on one of them, restart it and carry on;"
        " otherwise reply in one line and wait.") + declare


def pane_command(pane, taken_at):
    claude = pane["claude"]
    if not claude:
        return []
    argv = ["direnv", "exec", claude["cwd"], "caffeinate", "-s", "claude",
            "--resume", claude["sessionId"]]
    if claude["name"]:
        argv += ["--name", claude["name"]]
    argv.append(resume_prompt(claude, taken_at))
    if claude["inShell"]:
        return ["zsh", "-ic", shlex.join(argv) + "; exec zsh"]
    return argv


def launch(window, taken_at, session_exists):
    first, *rest = window["panes"]
    start = (first["claude"] or {}).get("cwd") or first["cwd"]
    if session_exists:
        argv = ["tmux", "new-window", "-d", "-t", window["session"] + ":"]
    else:
        argv = ["tmux", "new-session", "-d", "-s", window["session"]]
    argv += ["-P", "-F", "#{window_id}", "-c", start]
    if not window["autoName"]:
        argv += ["-n", window["name"]]
    command = pane_command(first, taken_at)
    if command:
        argv += ["--"] + command
    if not rest:
        return shlex.join(argv)
    steps = [f"w=$({shlex.join(argv)})"]
    for pane in rest:
        args = ["-c", (pane["claude"] or {}).get("cwd") or pane["cwd"]]
        command = pane_command(pane, taken_at)
        if command:
            args += ["--"] + command
        steps.append(f'tmux split-window -d -t "$w" {shlex.join(args)}')
    steps.append(
        f'tmux select-layout -t "$w" {shlex.quote(window["layout"])}')
    return " && ".join(steps)


def plan(snapshot, live, agents):
    """The snapshot's windows that aren't open now, with how to reopen
    them. live is the current snapshot's windows."""
    live_ids = {a["sessionId"] for a in agents}
    live_names = {a.get("name") for a in agents} - {None}
    # Restoring is the supervisor's job, so it's always running already.
    live_names.add("supervisor")
    open_plain = [(w["session"], w["name"], w["panes"][0]["cwd"])
                  for w in live]
    sessions = {w["session"] for w in live}

    entries = []
    for window in snapshot["windows"]:
        claudes = [p["claude"] for p in window["panes"] if p["claude"]]
        if claudes:
            if any(c["sessionId"] in live_ids or c["name"] in live_names
                   for c in claudes):
                continue
        else:
            key = (window["session"], window["name"],
                   window["panes"][0]["cwd"])
            if key in open_plain:
                open_plain.remove(key)
                continue
        entries.append({
            "session": window["session"],
            "name": window["name"],
            "cwd": window["panes"][0]["cwd"],
            "commands": [p["command"] for p in window["panes"]],
            "claude": claudes,
            "launch": launch(window, snapshot["takenAt"],
                             window["session"] in sessions),
        })
        sessions.add(window["session"])
    return entries


def snapshot_files():
    """Snapshot paths, oldest first. Each is named <time>_<tmux server
    start>.json."""
    return sorted(glob.glob(os.path.join(STATE, "*_*.json")))


def server_of(path):
    return int(os.path.basename(path)[:-len(".json")].split("_")[1])


def load(path):
    with open(path) as f:
        return json.load(f)


def marker(server_start):
    return os.path.join(STATE, f"restored-{server_start}")


def previous_snapshot(server_start):
    """The newest snapshot of an earlier tmux server, if this server
    hasn't been restored yet."""
    if os.path.exists(marker(server_start)):
        return None
    for path in reversed(snapshot_files()):
        if server_of(path) != server_start:
            return path
    return None


def current():
    rows = read_panes()
    if not rows:
        return None, []
    agents = read_agents()
    now = datetime.datetime.now().astimezone()
    return build_snapshot(rows, agents, read_processes(), now), agents


def write(snapshot):
    os.makedirs(STATE, exist_ok=True)
    stamp = snapshot["takenAt"][:19].replace(":", "")
    path = os.path.join(
        STATE, f"{stamp}_{snapshot['tmuxServerStart']}.json")
    with open(path + ".tmp", "w") as f:
        json.dump(snapshot, f, indent=1)
    os.replace(path + ".tmp", path)
    prune(time.time())


def prune(now):
    """Drops snapshots older than KEEP_SECONDS, except each tmux server's
    last one, which goes after KEEP_LAST_SECONDS with the restore
    markers."""
    paths = snapshot_files()
    last = {server_of(path): path for path in paths}
    for path in paths + glob.glob(os.path.join(STATE, "restored-*")):
        age = now - os.path.getmtime(path)
        keep = (KEEP_LAST_SECONDS if path in last.values()
                or "restored-" in path else KEEP_SECONDS)
        if age > keep:
            os.remove(path)


def main(argv):
    snapshot, agents = current()
    if not argv:
        if snapshot:
            write(snapshot)
        return 0
    if snapshot is None:
        print("session-snapshot: no tmux server is running",
              file=sys.stderr)
        return 1
    server = snapshot["tmuxServerStart"]
    if argv == ["mark-restored"]:
        os.makedirs(STATE, exist_ok=True)
        open(marker(server), "w").close()
        return 0
    if argv[0] == "plan" and len(argv) <= 2:
        path = argv[1] if len(argv) == 2 else previous_snapshot(server)
        if path is None:
            print(json.dumps({"snapshot": None, "windows": []}))
            return 0
        old = load(path)
        print(json.dumps({
            "snapshot": path, "takenAt": old["takenAt"],
            "windows": plan(old, snapshot["windows"], agents),
        }, indent=1))
        return 0
    print("usage: session-snapshot [plan [FILE] | mark-restored]",
          file=sys.stderr)
    return 2


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))
