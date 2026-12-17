"""Decides each Claude tmux window's attention state for the tab colors
(tmux/tmux.conf) and the Cmd+K window picker (tmux/tmux-window-picker.sh).

The state isn't kept as one value that events overwrite. Each fact has one
owner, and `derive` turns the current facts into a state whenever anything
looks: the hooks, the picker, and the claude-window-state launchd agent every
minute, so a missed event or a stale hook corrects itself.

  activity   Claude Code's own record, ~/.claude/sessions/<pid>.json:
             status busy, idle, shell (idle with background shells) or
             waiting (a dialog), and the tmux pane. The hooks' facts below
             also mark activity; the newer signal wins, but a turn that
             ended while Claude Code stays busy runs background agents
  turn       hooks: when the turn started and ended, its last line, the
             transcript (turn.json)
  dialog     hooks: a permission or question dialog and when its tool ran
             (dialog.json)
  declared   the session: `set-state needs|waiting|done "<note>"`
             (declared.json), current until its next prompt; needs also
             ends once Daniel's reply shows in the transcript
  PRs        the PRs the session opened (the transcript's pr-link entries)
             as the supervisor last saw them (claude-supervisor/prs.json)
  unsent     text in the session's input box that wasn't sent
  seen       Daniel looked at the window since the turn ended: the tmux
             focus hooks and derive set the window's @claude-seen-at

States, first match wins (Cmd+K lists them in this order, but working
last, as it needs nothing from Daniel until the turn ends):
  needs     a dialog waits for Daniel, or the session declared needs and he
            hasn't replied
  working   a turn is running, or background agents the turn started
  unsent    the input box holds text Daniel typed but didn't send
  draft     a PR the session opened is still a draft, for Daniel to review,
            unless the session declared waiting: it isn't done with it yet
  finished  the turn ended and Daniel hasn't looked since
  review    the session's PRs are open, waiting for other reviewers
  waiting   the turn ended and the session declared what it waits for
  idle      nothing pending; "new session" before the first prompt

Facts live in ~/.local/state/claude-window-state/<session id>/, each file
written by its owner only, all under one lock, so they survive a restart and
a resumed session shows its last state at once. The window's @claude-state
and @claude-note options and state.json (read by the supervisor's
sessions.sh) are derived output.

Usage:
  claude-window-state hook <prompt|asking|answered|stop|start|end>
      a Claude Code hook, with the hook's JSON on stdin
  claude-window-state set <needs|waiting|done> [note]
      the session declares what it waits for (set-state, needs-daniel)
  claude-window-state refresh [--all | <pane>]
"""

import contextlib
import datetime
import fcntl
import glob
import json
import os
import re
import subprocess
import sys
import time

HOME = os.path.expanduser("~")
STATE_HOME = os.environ.get("XDG_STATE_HOME",
                            os.path.join(HOME, ".local/state"))
STATE = os.path.join(STATE_HOME, "claude-window-state")
SUPERVISOR_STATE = os.path.join(STATE_HOME, "claude-supervisor")
SESSIONS = os.path.join(HOME, ".claude/sessions")
PROJECTS = os.path.join(HOME, ".claude/projects")
PRUNE_SECONDS = 30 * 24 * 3600
# Sessions open every PR as a draft, so one the supervisor hasn't recorded
# yet counts as a draft for its first hour.
UNKNOWN_PR_DRAFT_SECONDS = 3600
TAIL_BYTES = 512 * 1024
TIMEOUT = 5
# Claude Code records idle well under a second after Stop; busy for longer
# means background agents still run.
HARNESS_LAG_SECONDS = 10

# First match wins when several panes share a window.
ORDER = ["needs", "working", "unsent", "draft", "finished", "review",
         "waiting", "idle"]
INTERRUPTED = "[Request interrupted by user"
ESCAPE = re.compile(r"\x1b\[([0-9;]*)m")


# Facts and their reading

def parse_time(value):
    """Epoch seconds from a transcript's ISO timestamp, or None."""
    if not value:
        return None
    try:
        return datetime.datetime.fromisoformat(
            value.replace("Z", "+00:00")).timestamp()
    except ValueError:
        return None


def harness_activity(harness):
    """(activity, epoch seconds) from Claude Code's session record."""
    if not harness:
        return None
    activity = {"busy": "busy", "idle": "idle", "shell": "idle",
                "waiting": "dialog"}.get(harness.get("status"))
    updated = harness.get("statusUpdatedAt")
    if activity is None or updated is None:
        return None
    return activity, updated / 1000


def hook_activity(turn, dialog):
    """The newest activity the hooks recorded, as (activity, seconds)."""
    signals = []
    if turn.get("startedAt"):
        signals.append(("busy", turn["startedAt"]))
    if turn.get("endedAt"):
        signals.append(("idle", turn["endedAt"]))
    if dialog.get("at"):
        signals.append(("dialog", dialog["at"]))
    if dialog.get("answeredAt"):
        signals.append(("busy", dialog["answeredAt"]))
    if not signals:
        return None
    return max(signals, key=lambda s: s[1])


def activity_of(harness, turn, dialog, now):
    """(activity, since): the newer of the harness's and the hooks' signal,
    the hooks' on a tie, as a hook's own event may not be in the harness
    file yet. A session with neither is a new one, idle. A turn that ended
    while the harness stays busy past its lag is background: Claude Code
    records idle a moment after Stop, but not while background agents or
    workflows run (background shells read shell, idle)."""
    hook = hook_activity(turn, dialog)
    record = harness_activity(harness)
    if hook and (not record or hook[1] >= record[1]):
        if (hook[0] == "idle" and record and record[0] == "busy"
                and now - hook[1] > HARNESS_LAG_SECONDS):
            return "background", hook[1]
        return hook
    return record or ("idle", 0)


def new_session(harness, turn):
    """Whether the session hasn't had a turn yet: no prompt recorded, and
    Claude Code's status unchanged since it started."""
    if turn.get("startedAt"):
        return False
    if not harness:
        return True
    changed = harness.get("statusUpdatedAt") or 0
    return changed - (harness.get("startedAt") or 0) < 10000


def current_dialog(dialog, turn):
    """The hooks' dialog when it's still open in the current turn."""
    at = dialog.get("at")
    if not at or at < (turn.get("startedAt") or 0):
        return None
    if (dialog.get("answeredAt") or 0) >= at:
        return None
    return dialog


def current_declaration(declared, turn):
    """The session's declaration, until its next prompt."""
    if (not declared.get("at")
            or declared["at"] <= (turn.get("startedAt") or 0)):
        return None
    return declared


def asks_question(message):
    """Whether a turn's last message ends by asking something: its last
    paragraph has a question mark outside code and links."""
    paragraphs = [p for p in re.split(r"\n\s*\n", message or "") if p.strip()]
    if not paragraphs:
        return False
    last = re.sub(r"`[^`]*`", "", paragraphs[-1])
    last = re.sub(r"https?://\S+", "", last)
    return "?" in last


def last_line(message):
    """A turn's last line, usually its question or outcome."""
    lines = [re.sub(r"^[-#>* ]*", "", line.replace("**", "")).strip()
             for line in (message or "").splitlines()]
    lines = [line for line in lines if line]
    return lines[-1] if lines else ""


def transcript_tail(path):
    """The transcript's last entries, as dicts."""
    try:
        with open(path, "rb") as f:
            f.seek(0, os.SEEK_END)
            f.seek(max(0, f.tell() - TAIL_BYTES))
            data = f.read().decode("utf-8", "replace")
    except OSError:
        return []
    entries = []
    for line in data.splitlines():
        try:
            entries.append(json.loads(line))
        except ValueError:
            continue
    return entries


def replied_since(entries, since):
    """Whether Daniel wrote in the session after `since`: a prompt (a user
    message with text content; tool results are lists), or a message sent
    mid-turn, which is logged as a queue-operation twice: enqueue when it's
    sent, remove when the session reads it. Other input (task
    notifications, subagent hand-backs, other sessions' messages, command
    output) starts with a tag."""
    for entry in entries:
        if entry.get("type") == "queue-operation":
            content = (entry.get("content")
                       if entry.get("operation") in ("enqueue", "remove")
                       else None)
        elif (entry.get("type") == "user" and not entry.get("isMeta")
              and not entry.get("isCompactSummary")
              and not entry.get("isVisibleInTranscriptOnly")):
            content = (entry.get("message") or {}).get("content")
        else:
            continue
        if (isinstance(content, str) and not content.startswith("<")
                and (parse_time(entry.get("timestamp")) or 0) > since):
            return True
    return False


def interrupted_since(entries, since):
    """Whether Daniel interrupted the turn that started at `since` (Esc): the
    transcript's last message is the interruption marker, logged after it."""
    messages = [e for e in entries if e.get("type") in ("user", "assistant")]
    if not messages:
        return False
    content = (messages[-1].get("message") or {}).get("content")
    if isinstance(content, list):
        content = (content[0] or {}).get("text", "") if content else ""
    return (str(content or "").startswith(INTERRUPTED)
            and (parse_time(messages[-1].get("timestamp")) or 0) > since)


def read_pr_links(cache, path):
    """The transcript's pr-link entries as {url: link}, reading only what was
    appended since the cache (keyed by path) was written, up to its last
    complete line. Returns (links, new cache)."""
    if cache.get("path") != path:
        cache = {"path": path, "offset": 0, "links": {}}
    links = dict(cache["links"])
    offset = cache["offset"]
    try:
        with open(path, "rb") as f:
            f.seek(offset)
            data = f.read()
    except OSError:
        return links, cache
    end = data.rfind(b"\n") + 1
    for line in data[:end].splitlines():
        if b'"type":"pr-link"' not in line:
            continue
        try:
            entry = json.loads(line)
        except ValueError:
            continue
        url = entry.get("prUrl")
        at = parse_time(entry.get("timestamp")) or 0
        if url and at >= links.get(url, {}).get("at", 0):
            links[url] = {"at": at, "repo": entry.get("prRepository", ""),
                          "number": entry.get("prNumber")}
    return links, {"path": path, "offset": offset + end, "links": links}


def pr_wait(links, prs, now):
    """What the session's PRs wait for: ("draft", names) while any is an open
    draft, else ("review", names) while any is open and not approved, else
    None."""
    waits = {"draft": [], "review": []}
    for url, link in sorted(links.items()):
        pr = prs.get(url)
        if pr is None:
            state = ("draft" if link["at"] > now - UNKNOWN_PR_DRAFT_SECONDS
                     else None)
        elif pr.get("state") != "OPEN":
            state = None
        elif pr.get("draft"):
            state = "draft"
        elif pr.get("decision") != "APPROVED":
            state = "review"
        else:
            state = None
        if state:
            name = f"{link['repo'].rsplit('/', 1)[-1]}#{link['number']}"
            if pr and pr.get("title"):
                name += f" {pr['title']}"
            waits[state].append(name)
    for state in ("draft", "review"):
        if waits[state]:
            return state, "; ".join(waits[state])
    return None


def sgr_dim(codes, dim):
    """Whether text is dim after an SGR sequence's codes: 2 sets it, 0, 22
    or an empty sequence clears it. A color's arguments (after 38, 48 or 58:
    5;n or 2;r;g;b) aren't attributes."""
    i = 0
    while i < len(codes):
        code = codes[i]
        if code in ("38", "48", "58"):
            i += 3 if codes[i + 1:i + 2] == ["5"] else 5
            continue
        if code == "2":
            dim = True
        elif code in ("0", "22", ""):
            dim = False
        i += 1
    return dim


def unsent_text(capture):
    """The text typed into Claude's input box but not sent, from
    `tmux capture-pane -ep`: the rows between the last two rules of ─, when
    the first starts with ❯ (a long or multi-line reply spans several).
    Dim text there is a suggestion, not Daniel's."""
    lines = capture.splitlines()
    rules = [i for i, line in enumerate(lines)
             if ESCAPE.sub("", line).strip().startswith("─")]
    if len(rules) < 2 or rules[-1] - rules[-2] < 2:
        return ""
    box = lines[rules[-2] + 1:rules[-1]]
    if not ESCAPE.sub("", box[0]).lstrip().startswith("❯"):
        return ""
    rows = []
    for line in box:
        text, dim = [], False
        for part in re.split(r"(\x1b\[[0-9;]*m)", line):
            match = ESCAPE.fullmatch(part)
            if match:
                dim = sgr_dim(match.group(1).split(";"), dim)
            elif not dim:
                text.append(part)
        rows.append("".join(text).replace("\xa0", " ").strip())
    rows[0] = rows[0].lstrip("❯").strip()
    return " ".join(row for row in rows if row)


def derive(facts, now):
    """The pane's state as (state, note, bell key or None). `facts` holds the
    session's harness record, turn, dialog, declared, supervisor flag, and
    what the I/O layer read for it: pr_wait, replied, interrupted, unsent,
    seen_at and looked_at."""
    harness = facts.get("harness")
    turn = facts.get("turn") or {}
    dialog = facts.get("dialog") or {}
    activity, since = activity_of(harness, turn, dialog, now)
    turn_over = activity in ("idle", "background")
    # Daniel writing in the session retires a declaration as its next prompt
    # does, also for sessions whose old hooks record no prompts.
    declared = (None if facts.get("replied") else
                current_declaration(facts.get("declared") or {}, turn))
    declared_state = declared["state"] if declared else None

    if activity == "dialog":
        hook_dialog = current_dialog(dialog, turn)
        if hook_dialog:
            return ("needs", hook_dialog.get("note", ""),
                    f"dialog:{hook_dialog['at']}")
        waiting_for = (harness or {}).get("waitingFor") or "input"
        return "needs", f"waiting for {waiting_for}", None
    if declared_state == "needs" and turn_over:
        return "needs", declared.get("note", ""), f"declared:{declared['at']}"
    if activity == "busy":
        return "working", "", None
    if activity == "background":
        note = declared_state == "waiting" and declared.get("note")
        return "working", f"background: {note or 'agents'}", None
    if facts.get("unsent"):
        return "unsent", f"unsent: {facts['unsent']}", None

    if facts.get("supervisor"):
        return "idle", "", None

    wait = facts.get("pr_wait")
    if wait and wait[0] == "draft" and declared_state != "waiting":
        return "draft", f"draft to review: {wait[1]}", None
    # When the turn ended: at Stop, or for a turn without one (Esc, an
    # error, an old hook) when Claude Code went idle. Claude Code records
    # idle a moment after Stop, so `since` would be later than the end
    # Daniel saw.
    ended = (turn["endedAt"] if (turn.get("endedAt") or 0)
             >= (turn.get("startedAt") or 1) else since)
    seen = (facts.get("looked_at")
            or (facts.get("seen_at") or 0) >= int(ended)
            or facts.get("interrupted"))
    fresh = new_session(harness, turn)
    if not seen and declared_state != "waiting" and not fresh:
        return "finished", turn.get("lastLine", ""), None
    if wait and wait[0] == "review":
        return "review", f"in review: {wait[1]}", None
    if declared_state == "waiting":
        return "waiting", f"waiting: {declared.get('note', '')}", None
    if fresh:
        return "idle", "new session", None
    return "idle", turn.get("lastLine", ""), None


def stop_guard(hook_input, facts):
    """The Stop hook's answer when a turn ends with a question and the
    session didn't say whether it waits for Daniel, else None."""
    turn = facts.get("turn") or {}
    if (hook_input.get("stop_hook_active") or hook_input.get("agent_id")
            or facts.get("supervisor")
            or current_declaration(facts.get("declared") or {}, turn)
            or not asks_question(hook_input.get("last_assistant_message"))):
        return None
    return {
        "decision": "block",
        "reason": (
            "Not an error, a check of the window's state: your reply "
            "ends with a question. If the session can't go on "
            "until Daniel answers it, run `set-state needs \"<the question, "
            "in a few words>\"`; otherwise run `set-state done`. Then end "
            "the turn without repeating your reply."),
    }


# I/O

def session_dir(session):
    return os.path.join(STATE, session)


def read_json(path, default=None):
    try:
        with open(path) as f:
            return json.load(f)
    except (OSError, ValueError):
        return {} if default is None else default


def write_json(path, value):
    os.makedirs(os.path.dirname(path), exist_ok=True)
    tmp = f"{path}.{os.getpid()}.tmp"
    with open(tmp, "w") as f:
        json.dump(value, f)
    os.replace(tmp, path)


def read_fact(session, name):
    return read_json(os.path.join(session_dir(session), f"{name}.json"))


def write_fact(session, name, value):
    write_json(os.path.join(session_dir(session), f"{name}.json"), value)


@contextlib.contextmanager
def locked():
    """The one lock every fact write and derive runs under, so a refresh
    never writes back an older result over a fresher one. Gives up after
    10 s rather than stall a session's hook."""
    os.makedirs(STATE, exist_ok=True)
    with open(os.path.join(STATE, "lock"), "w") as f:
        deadline = time.time() + 10
        while True:
            try:
                fcntl.flock(f, fcntl.LOCK_EX | fcntl.LOCK_NB)
                break
            except BlockingIOError:
                if time.time() > deadline:
                    raise TimeoutError("claude-window-state lock")
                time.sleep(0.05)
        try:
            yield
        finally:
            fcntl.flock(f, fcntl.LOCK_UN)


def tmux(*args):
    try:
        return subprocess.run(["tmux", *args], capture_output=True, text=True,
                              timeout=TIMEOUT).stdout
    except (OSError, subprocess.TimeoutExpired):
        return ""


def pid_alive(pid):
    try:
        os.kill(pid, 0)
    except ProcessLookupError:
        return False
    except PermissionError:
        return True
    return True


def read_harness():
    """{pane: record} for the live interactive sessions Claude Code tracks."""
    by_pane = {}
    for path in glob.glob(os.path.join(SESSIONS, "*.json")):
        record = read_json(path)
        if (record.get("kind") != "interactive"
                or record.get("entrypoint", "cli") != "cli"
                or not record.get("sessionId") or not record.get("tmux")
                or not pid_alive(int(record.get("pid") or 0))):
            continue
        pane = record["tmux"].rsplit(".", 1)[-1]
        newest = by_pane.get(pane, {}).get("startedAt", 0)
        if record.get("startedAt", 0) >= newest:
            by_pane[pane] = record
    return by_pane


def transcript_of(session, turn):
    path = turn.get("transcript")
    if path and os.path.exists(path):
        return path
    # A session that changed directory keeps writing to the transcript in
    # the project folder it started in; other folders only hold a stub.
    paths = glob.glob(os.path.join(PROJECTS, "*", f"{session}.jsonl"))
    return max(paths, key=os.path.getsize) if paths else None


def read_prs():
    return read_json(os.path.join(SUPERVISOR_STATE, "prs.json"))


def pane_facts(session, harness, capture, seen_at, looked_at, prs, now):
    """Everything derive needs for one pane's session."""
    turn = read_fact(session, "turn")
    facts = {
        "harness": harness, "turn": turn,
        "dialog": read_fact(session, "dialog"),
        "declared": read_fact(session, "declared"),
        "supervisor": (turn.get("supervisor")
                       or (harness or {}).get("name") == "supervisor"),
        "seen_at": seen_at, "looked_at": looked_at,
    }
    transcript = transcript_of(session, turn)
    if transcript:
        cache = read_fact(session, "prlinks")
        links, new_cache = read_pr_links(cache, transcript)
        if new_cache != cache:
            write_fact(session, "prlinks", new_cache)
        facts["pr_wait"] = pr_wait(links, prs, now)
        # Transcripts run to megabytes, so read their tail only when it can
        # change the state: a declaration Daniel may have answered, or a
        # turn that ended without Stop, which Esc or an error ends.
        declared = current_declaration(facts["declared"], turn)
        if declared and declared["state"] == "done":
            declared = None  # adds no state, so a reply changes nothing
        replied = read_fact(session, "replied")
        if declared and replied.get("declaredAt") == declared["at"]:
            facts["replied"] = True
            declared = None
        unstopped = ((turn.get("startedAt") or 0)
                     > (turn.get("endedAt") or 0) and not looked_at)
        if declared or unstopped:
            entries = transcript_tail(transcript)
            if declared and replied_since(entries, declared["at"]):
                # Kept, as the reply scrolls out of the tail read here.
                write_fact(session, "replied", {"declaredAt": declared["at"]})
                facts["replied"] = True
            facts["interrupted"] = interrupted_since(
                entries, turn.get("startedAt") or 0)
    facts["unsent"] = unsent_text(capture)
    return facts


def migrate(session, window, state, note, needs_since, seen_at, now):
    """Carries what the old hook knew about a session claude-window-state
    hasn't derived yet: a needs-daniel flag becomes a declaration, and a
    window in any other state but finished counts as seen (returns
    whether it does)."""
    # Only the old needs-daniel set @claude-needs-since; the new code's
    # needs, such as another pane's dialog, isn't this session's.
    if state == "needs" and needs_since:
        if not read_fact(session, "declared"):
            try:
                at = float(needs_since)
            except ValueError:
                at = now
            write_fact(session, "declared", {"state": "needs", "note": note,
                                             "at": at})
        tmux("set-option", "-wu", "-t", window, "@claude-needs-since")
    if not seen_at and state not in ("", "finished"):
        tmux("set-option", "-w", "-t", window, "@claude-seen-at",
             str(int(now)))
        return True
    return False


def capture_panes(panes):
    """{pane: its screen with escapes}, captured in parallel."""
    procs = {}
    for pane in panes:
        try:
            procs[pane] = subprocess.Popen(
                ["tmux", "capture-pane", "-ep", "-t", pane],
                stdout=subprocess.PIPE, stderr=subprocess.DEVNULL, text=True)
        except OSError:
            pass
    captures = {}
    for pane, proc in procs.items():
        try:
            captures[pane] = proc.communicate(timeout=TIMEOUT)[0]
        except subprocess.TimeoutExpired:
            proc.kill()
            captures[pane] = ""
    return captures


def ring_bell(tty):
    try:
        with open(tty, "w") as f:
            f.write("\a")
    except OSError:
        pass


def refresh(only_pane=None, now=None):
    """Derives the state of every window with a Claude pane, or only
    only_pane's window, and writes it where tmux and the supervisor read it.
    Windows whose Claude sessions all ended lose their state."""
    now = now or time.time()
    # The note comes last: one that broke over lines, as notes did before
    # refresh joined them into one, leaves its row whole, and the lines
    # after it, with fewer fields, are skipped.
    rows = [row for row in (line.split("\t") for line in tmux(
        "list-panes", "-a", "-F",
        "#{window_id}\t#{pane_id}\t#{pane_tty}\t#{@claude-session}"
        "\t#{@claude-seen-at}\t#{@claude-state}\t#{@claude-needs-since}"
        "\t#{@claude-note}"
    ).splitlines()) if len(row) == 8]
    if only_pane:
        window = next((r[0] for r in rows if r[1] == only_pane), None)
        rows = [r for r in rows if r[0] == window]
    looked_at = set(tmux("list-clients", "-F", "#{window_id}").split())
    harness = read_harness()
    prs = read_prs()
    claude = {}
    for (window, pane, tty, pane_session, seen_at, state, needs_since,
         note) in rows:
        # The session the hooks last saw in the pane stands in only when
        # Claude Code's records are missing altogether (a format change):
        # otherwise a session without a live record has exited, even
        # without SessionEnd (a crash).
        session = (harness.get(pane, {}).get("sessionId") if harness
                   else pane_session)
        if not session:
            continue
        turn = read_fact(session, "turn")
        if not harness.get(pane) and not turn:
            continue
        if (turn.get("exitedAt") or 0) > (turn.get("startedSessionAt") or 0):
            continue  # SessionEnd ran; the process may not have exited yet
        claude[pane] = session
    captures = capture_panes(claude)
    windows = {}
    for (window, pane, tty, pane_session, seen_at, state, needs_since,
         note) in rows:
        entry = windows.setdefault(window, {
            "state": state, "note": note, "seen_at": seen_at, "panes": []})
        session = claude.get(pane)
        if not session:
            continue
        record = harness.get(pane)
        try:
            seen = float(seen_at or 0)
        except ValueError:
            seen = 0
        if not read_fact(session, "state"):
            if migrate(session, window, state, note, needs_since, seen_at,
                       now):
                seen = now
        facts = pane_facts(session, record, captures.get(pane, ""), seen,
                           window in looked_at, prs, now)
        entry["panes"].append((session, tty, derive(facts, now), facts))

    for window, entry in windows.items():
        if not entry["panes"]:
            if entry["state"]:
                tmux("set-option", "-wu", "-t", window, "@claude-state")
                tmux("set-option", "-wu", "-t", window, "@claude-note")
            continue
        for session, tty, (state, note, key), facts in entry["panes"]:
            write_fact(session, "state", {
                "state": state, "note": note, "updatedAt": now})
            if key and key != read_fact(session, "rung").get("key"):
                write_fact(session, "rung", {"key": key})
                if not facts["looked_at"]:
                    ring_bell(tty)
        state, note = min(((s, n) for _, _, (s, n, _), _ in entry["panes"]),
                          key=lambda sn: ORDER.index(sn[0]))
        # One line: the picker reads a line per window, so a note's line
        # breaks (a multi-line set-state note) would list stray windows.
        note = " ".join(note.split())
        if window in looked_at:
            tmux("set-option", "-w", "-t", window, "@claude-seen-at",
                 str(int(now)))
        if (state, note) != (entry["state"], entry["note"]):
            tmux("set-option", "-w", "-t", window, "@claude-state", state)
            tmux("set-option", "-w", "-t", window, "@claude-note", note)


def prune(now):
    """Drops the facts of sessions gone for 30 days."""
    for path in glob.glob(os.path.join(STATE, "*", "")):
        try:
            if now - os.path.getmtime(path) > PRUNE_SECONDS:
                for name in os.listdir(path):
                    os.remove(os.path.join(path, name))
                os.rmdir(path)
        except OSError:
            pass


def log_event(event, session, pane, supervisor):
    """Appends a turn event to the supervisor's log
    (claude/skills/supervisor/scripts/watch.sh), except the supervisor's."""
    if supervisor or not os.path.isdir(SUPERVISOR_STATE):
        return
    with open(os.path.join(SUPERVISOR_STATE, "events.jsonl"), "a") as f:
        f.write(json.dumps({"ts": int(time.time()), "event": event,
                            "sessionId": session, "pane": pane},
                           separators=(",", ":")) + "\n")


def run_hook(role, hook_input, pane, now):
    """Records a hook's fact and derives the window. Prints the Stop guard's
    answer when it blocks the stop."""
    session = hook_input.get("session_id")
    if not session:
        return
    agent = hook_input.get("agent_id") or "main"
    turn = read_fact(session, "turn")
    supervisor = bool(os.environ.get("CLAUDE_SUPERVISOR"))
    if hook_input.get("transcript_path"):
        turn["transcript"] = hook_input["transcript_path"]
    turn["supervisor"] = supervisor or turn.get("supervisor", False)
    if pane:
        tmux("set-option", "-p", "-t", pane, "@claude-session", session)

    if role == "prompt":
        turn["startedAt"] = now
        log_event("running", session, pane, supervisor)
    elif role == "start":
        turn["startedSessionAt"] = now
    elif role == "end":
        turn["exitedAt"] = now
    elif role == "asking":
        log_event("needs-input", session, pane, supervisor)
        tool = hook_input.get("tool_name", "")
        dialog = read_fact(session, "dialog")
        if (current_dialog(dialog, turn) and dialog.get("agent") == agent
                and dialog.get("tool") == tool and now - dialog["at"] < 5):
            write_fact(session, "turn", turn)
            return  # PreToolUse and PermissionRequest of one question
        if pane:
            # Lets the hook after every tool call skip the rest
            # (claude/window-state-hook.sh) unless a dialog is open.
            tmux("set-option", "-p", "-t", pane, "@claude-dialog", "1")
        if tool == "AskUserQuestion":
            tool_input = hook_input.get("tool_input") or {}
            questions = tool_input.get("questions") or [{}]
            note = f"question: {questions[0].get('question', '')}"
        else:
            note = f"permission: {tool}"
        write_fact(session, "dialog", {"at": now, "agent": agent,
                                       "tool": tool, "note": note})
    elif role == "answered":
        dialog = read_fact(session, "dialog")
        open_dialog = current_dialog(dialog, turn)
        if (open_dialog and dialog.get("agent") == agent
                and dialog.get("tool") in (None, hook_input.get("tool_name"))):
            dialog["answeredAt"] = now
            write_fact(session, "dialog", dialog)
            open_dialog = None
        if not open_dialog and pane:
            tmux("set-option", "-pu", "-t", pane, "@claude-dialog")
    elif role == "stop":
        if agent != "main":
            return  # a subagent's turn, not the session's
        guard = stop_guard(hook_input, {
            "turn": turn, "supervisor": turn["supervisor"],
            "declared": read_fact(session, "declared")})
        line = last_line(hook_input.get("last_assistant_message"))
        if guard:
            # The reply's question, which the next Stop's message (after
            # set-state) no longer holds.
            turn["guardedLine"] = line
            write_fact(session, "turn", turn)
            print(json.dumps(guard))
            return
        turn["endedAt"] = now
        guarded = turn.pop("guardedLine", None)
        turn["lastLine"] = (guarded if guarded and
                            hook_input.get("stop_hook_active") else line)
        log_event("done", session, pane, supervisor)
    write_fact(session, "turn", turn)
    if role == "end" and pane:
        tmux("set-option", "-pu", "-t", pane, "@claude-session")
        tmux("set-option", "-pu", "-t", pane, "@claude-dialog")
    if pane:
        refresh(pane, now)


def declare(state, note, session, pane, now):
    write_fact(session, "declared", {"state": state, "note": note, "at": now})
    if pane:
        refresh(pane, now)


def main(argv):
    if not argv or argv[0] not in ("hook", "set", "refresh"):
        print(__doc__.split("Usage:\n", 1)[1], file=sys.stderr, end="")
        return 2
    command, args = argv[0], argv[1:]
    pane = os.environ.get("TMUX_PANE", "")
    now = time.time()

    if command == "hook":
        # Only interactive sessions mark their window: a `claude -p` run from
        # a session's shell inherits the pane but reports sdk-cli.
        if os.environ.get("CLAUDE_CODE_ENTRYPOINT", "cli") != "cli":
            return 0
        # A hook that fails leaves the window to the next refresh rather
        # than show Claude Code a hook error on every tool call.
        try:
            hook_input = json.loads(sys.stdin.read() or "{}")
            with locked():
                run_hook(args[0] if args else "", hook_input, pane, now)
        except (OSError, ValueError, TimeoutError) as error:
            print(f"claude-window-state: {error}", file=sys.stderr)
        return 0

    if command == "set":
        state = args[0] if args else ""
        if state not in ("needs", "waiting", "done"):
            print('usage: set-state needs|waiting|done "<note>"',
                  file=sys.stderr)
            return 2
        session = (os.environ.get("CLAUDE_CODE_SESSION_ID")
                   or read_harness().get(pane, {}).get("sessionId"))
        if not session:
            print("No Claude session to mark. Say it in the reply instead.")
            return 0
        with locked():
            declare(state, " ".join(args[1:]), session, pane, now)
        print({
            "needs": "Flagged: the window turns yellow and rings when this "
                     "turn ends, until Daniel replies.",
            "waiting": "Marked waiting until the next prompt.",
            "done": "Marked done: the window shows its PRs, or finished.",
        }[state])
        return 0

    with locked():
        if args[:1] == ["--all"]:
            refresh(None, now)
            prune(now)
        elif args:
            refresh(args[0], now)
        elif pane:
            refresh(pane, now)
    return 0


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))
