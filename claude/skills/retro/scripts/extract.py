"""Digest Claude Code session transcripts into the signals /retro looks at.

Usage: extract.py <out-dir> [--since ISO-DATE] [--projects DIR] [--batch-bytes N]

Reads the main transcripts (not subagents) under ~/.claude/projects modified
since --since, and writes one markdown digest per session that has any signal
to <out-dir>/sessions/, the digests concatenated into batches of about
--batch-bytes each in <out-dir>/batches/batch-NN.md, <out-dir>/index.json
summarising the sessions, and <out-dir>/usage.json (skills invoked, kb notes
and memories read). Signals:

- Daniel's typed messages after the first, each with the end of the
  assistant text it answers: corrections, redirections, frustration.
- Relayed instructions ("Daniel says:" from the supervisor).
- Interrupts and rejected tool calls.
- Tools that errored repeatedly, with sample errors.

Prints the number of sessions scanned and digested, and the batch count.
"""

import argparse
import collections
import datetime
import json
import os
import pathlib
import re
import sys

PROJECTS = pathlib.Path.home() / ".claude" / "projects"
NOTES = str(pathlib.Path.home() / "notes")
MEMORY_DIR = re.compile(r"/\.claude/projects/[^/]+/memory/")
SKILL_BASE = re.compile(r"Base directory for this skill: \S*/skills/([\w:-]+)")
RELAY = re.compile(r"Daniel says:(.*)", re.S)
REJECTED = (
    "The user doesn't want to proceed",
    "user rejected",
    "Permission to use",
)
MAX_TEXT = 700
CONTEXT = 500
REPEATED_ERRORS = 3


def text_of(content):
    if isinstance(content, str):
        return content
    parts = []
    for block in content or []:
        if block.get("type") == "text":
            parts.append(block.get("text", ""))
    return "\n".join(parts)


def clip(text, limit):
    text = text.strip()
    return text if len(text) <= limit else text[:limit] + " …"


def tail(text, limit):
    text = text.strip()
    return text if len(text) <= limit else "… " + text[-limit:]


def tool_summary(block):
    name = block.get("name", "?")
    args = block.get("input") or {}
    detail = args.get("command") or args.get("file_path") or args.get("skill")
    if detail is None:
        detail = json.dumps(args)[:200]
    return f"{name}: {clip(str(detail), 200)}"


def digest(path):
    events = []
    usage = {"skills": collections.Counter(), "reads": collections.Counter()}
    errors = collections.defaultdict(list)
    tool_uses = {}
    last_assistant = ""
    first_prompt = None
    cwd = None
    started = None

    with open(path, encoding="utf-8") as f:
        for line in f:
            try:
                entry = json.loads(line)
            except json.JSONDecodeError:
                continue
            if entry.get("isSidechain"):
                continue
            cwd = cwd or entry.get("cwd")
            started = started or entry.get("timestamp")
            message = entry.get("message") or {}
            content = message.get("content")

            if entry.get("type") == "assistant":
                for block in content if isinstance(content, list) else []:
                    if block.get("type") == "tool_use":
                        tool_uses[block.get("id")] = block
                        path_arg = str((block.get("input") or {}).get("file_path", ""))
                        if path_arg.startswith(NOTES + "/kb/") or MEMORY_DIR.search(path_arg):
                            if block.get("name") == "Read":
                                usage["reads"][path_arg] += 1
                text = text_of(content)
                if text.strip():
                    last_assistant = text
                continue

            if entry.get("type") != "user":
                continue

            text = text_of(content)
            skill = SKILL_BASE.search(text)
            if skill:
                usage["skills"][skill.group(1)] += 1

            if isinstance(content, list):
                for block in content:
                    if block.get("type") != "tool_result":
                        continue
                    result = block.get("content")
                    result = result if isinstance(result, str) else json.dumps(result)
                    use = tool_uses.get(block.get("tool_use_id"), {})
                    if any(marker in result for marker in REJECTED):
                        events.append(("rejected", tool_summary(use), clip(result, 300)))
                    elif block.get("is_error"):
                        errors[use.get("name", "?")].append(clip(result, 200))

            if "[Request interrupted by user" in text:
                events.append(("interrupt", tail(last_assistant, CONTEXT), ""))
                continue

            relay = RELAY.search(text) if entry.get("promptSource") == "system" else None
            if relay:
                events.append(("relayed", tail(last_assistant, CONTEXT), clip(relay.group(1), MAX_TEXT)))
                continue

            if entry.get("promptSource") != "typed" or not text.strip():
                continue
            if first_prompt is None:
                first_prompt = text
                continue
            events.append(("typed", tail(last_assistant, CONTEXT), clip(text, MAX_TEXT)))

    for tool, samples in errors.items():
        if len(samples) >= REPEATED_ERRORS:
            sample_text = "\n".join(f"  - {s}" for s in samples[:3])
            events.append(("errors", f"{tool} failed {len(samples)} times", sample_text))

    return {
        "cwd": cwd,
        "started": started,
        "first_prompt": clip(first_prompt or "", MAX_TEXT),
        "events": events,
        "usage": usage,
    }


def render(session_id, d):
    lines = [
        f"# Session {session_id}",
        f"cwd: {d['cwd']}  started: {d['started']}",
        "",
        "## Task",
        d["first_prompt"] or "(none typed)",
        "",
    ]
    labels = {
        "typed": "Daniel",
        "relayed": "Daniel (relayed by supervisor)",
        "interrupt": "Interrupted",
        "rejected": "Rejected tool call",
        "errors": "Repeated tool errors",
    }
    for kind, context, text in d["events"]:
        lines.append(f"## {labels[kind]}")
        if kind == "rejected":
            lines += [f"Tool: {context}", f"Result: {text}"]
        elif kind == "errors":
            lines += [context, text]
        else:
            lines.append(f"> Claude: {context}" if context else "> Claude: (no text)")
            if text:
                lines.append(text)
        lines.append("")
    return "\n".join(lines)


def write_batches(batches_dir, index, batch_bytes):
    batches_dir.mkdir(exist_ok=True)
    batches, current, size = [], [], 0
    for item in sorted(index, key=lambda i: i["started"] or ""):
        if current and size + item["bytes"] > batch_bytes:
            batches.append(current)
            current, size = [], 0
        current.append(item)
        size += item["bytes"]
    if current:
        batches.append(current)
    for number, batch in enumerate(batches, 1):
        text = "\n\n".join(pathlib.Path(i["digest"]).read_text(encoding="utf-8") for i in batch)
        (batches_dir / f"batch-{number:02}.md").write_text(text, encoding="utf-8")
    return len(batches)


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument("out_dir", type=pathlib.Path)
    parser.add_argument("--since", help="ISO date; default 30 days ago")
    parser.add_argument("--projects", type=pathlib.Path, default=PROJECTS)
    parser.add_argument("--batch-bytes", type=int, default=120_000)
    args = parser.parse_args()

    if args.since:
        since = datetime.datetime.fromisoformat(args.since)
        if since.tzinfo is None:
            since = since.astimezone()
    else:
        since = datetime.datetime.now().astimezone() - datetime.timedelta(days=30)
    cutoff = since.timestamp()

    sessions_dir = args.out_dir / "sessions"
    sessions_dir.mkdir(parents=True, exist_ok=True)
    index = []
    skills = collections.Counter()
    reads = collections.Counter()
    scanned = 0

    for path in sorted(args.projects.glob("*/*.jsonl")):
        if os.path.getmtime(path) < cutoff:
            continue
        scanned += 1
        d = digest(path)
        skills.update(d["usage"]["skills"])
        reads.update(d["usage"]["reads"])
        if not d["events"]:
            continue
        out = sessions_dir / f"{path.stem}.md"
        out.write_text(render(path.stem, d), encoding="utf-8")
        counts = collections.Counter(kind for kind, _, _ in d["events"])
        index.append(
            {
                "session": path.stem,
                "transcript": str(path),
                "digest": str(out),
                "cwd": d["cwd"],
                "started": d["started"],
                "task": clip(d["first_prompt"], 160),
                "signals": dict(counts),
                "bytes": out.stat().st_size,
            }
        )

    batches = write_batches(args.out_dir / "batches", index, args.batch_bytes)
    (args.out_dir / "index.json").write_text(json.dumps(index, indent=2), encoding="utf-8")
    usage = {"skills": dict(skills.most_common()), "reads": dict(reads.most_common())}
    (args.out_dir / "usage.json").write_text(json.dumps(usage, indent=2), encoding="utf-8")
    print(
        f"Scanned {scanned} sessions since {since.date()}; {len(index)} digested into "
        f"{sessions_dir}; {batches} batches in {args.out_dir / 'batches'}"
    )


if __name__ == "__main__":
    sys.exit(main())
