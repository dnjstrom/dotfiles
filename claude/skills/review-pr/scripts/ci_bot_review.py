"""Run the repo's CI review bot prompt on local changes, before there is a PR.

Usage: ci_bot_review.py <repo-path> <diff-base> [--intent FILE] [--dry-run]

Dema repos run Claude Code on every non-draft PR through the reusable
demaai/github-workflows claude-code-review.yml workflow. This runs the same
prompt, model and effort (and the caller's additional_prompt and skill
plugins) with headless `claude -p` against `git diff <diff-base>` in
<repo-path>, so its findings can be fixed before the PR is marked ready.

Prints the bot's reply, ending in a json block of findings. Exits 3 if the
repo has no CI review bot. --dry-run prints the command and prompt instead.
"""

import argparse
import base64
import json
import os
import re
import subprocess
import sys
from pathlib import Path

REUSABLE = re.compile(
    r"uses:\s*demaai/github-workflows/\.github/workflows/claude-code-review\.yml@(\S+)"
)
SKILLS_REPO = Path.home() / "Dema.ai/repositories/dema-agent-skills"

PREAMBLE = """\
Below, between the BEGIN and END markers, is the prompt this repository's CI \
review bot runs on every pull request. Run it now, ahead of the PR, on local \
changes, with these adaptations:

- The changes under review are everything since {base}: committed and \
uncommitted work, `git diff {base}` in the working directory, plus untracked \
files (`git ls-files --others --exclude-standard`), which count as added. \
There is no PR number or head SHA: where the prompt uses `gh pr view` or \
`gh pr diff`, list the changed files with `git diff --stat {base}` and fetch \
diffs one file at a time with `git diff {base} -- <file>`.
- Take the intent from `git log {base}..HEAD`{intent}. If `gh pr view` \
finds an open PR for the current branch, use its description and review \
threads too.
- Skip the "Re-reviews" and "Submitting" sections. Post nothing to GitHub \
and write no files.
- Instead of a review, end your reply with one fenced json block holding an \
array of findings, empty if there are none, each {{"file", "line", \
"end_line", "severity", "trigger", "consequence", "fix"}}: `line` and \
`end_line` in the working-tree version of the file, `severity` "important" \
for 🔴 and "nit" for 🟡, `trigger` the input or sequence of events, \
`consequence` what goes wrong, `fix` the change to make. Findings that \
would have gone in the review body still need a file and line.
- Unlike in CI, git history is available. Bash also allows `git diff`, \
`git log`, `git show`, `git status` and `git ls-files`, under the same \
one-plain-command rule.

BEGIN CI REVIEW PROMPT
{prompt}
END CI REVIEW PROMPT
"""


def section(text, key):
    """Return the value of the first `key:` in a YAML document, by indentation.

    A block scalar (`|`) or nested mapping comes back dedented, a plain
    scalar unquoted; None if the key is absent. Enough for GitHub workflow
    files, without a YAML dependency.
    """
    lines = text.splitlines()
    pattern = re.compile(r"^(\s*)(?:- )?" + re.escape(key) + r":(?:\s+(.*))?$")
    for i, line in enumerate(lines):
        match = pattern.match(line)
        if not match:
            continue
        indent, rest = len(match.group(1)), (match.group(2) or "").strip()
        if rest and not rest.startswith("|"):
            return rest.strip("'\"")
        body = []
        for child in lines[i + 1 :]:
            if child.strip() and len(child) - len(child.lstrip()) <= indent:
                break
            body.append(child)
        while body and not body[-1].strip():
            body.pop()
        if not body:
            return ""
        depth = min(len(b) - len(b.lstrip()) for b in body if b.strip())
        return "\n".join(b[depth:] for b in body)
    return None


def nested(text, *keys):
    for key in keys:
        if text is None:
            return None
        text = section(text, key)
    return text


def git(repo, *args):
    return subprocess.run(
        ["git", "-C", repo, *args], check=True, capture_output=True, text=True
    ).stdout.strip()


def find_caller(repo):
    workflows = Path(repo) / ".github/workflows"
    for path in sorted(workflows.glob("*.y*ml")) if workflows.is_dir() else []:
        text = path.read_text()
        match = REUSABLE.search(text)
        if match:
            return text[match.start() :], match.group(1)
    return None, None


def repo_slug(repo):
    url = git(repo, "remote", "get-url", "origin")
    return re.sub(r"\.git$", "", re.split(r"github\.com[:/]", url)[-1])


def main():
    parser = argparse.ArgumentParser(usage=__doc__.strip().splitlines()[2])
    parser.add_argument("repo")
    parser.add_argument("base")
    parser.add_argument("--intent", help="file stating what the change is for")
    parser.add_argument("--dry-run", action="store_true")
    args = parser.parse_args()
    repo = str(Path(args.repo).resolve())

    caller, ref = find_caller(repo)
    if caller is None:
        print(f"No CI review bot workflow in {repo}/.github/workflows", file=sys.stderr)
        sys.exit(3)
    inputs = section(caller, "with") or ""

    content = subprocess.run(
        [
            "gh", "api",
            f"repos/demaai/github-workflows/contents/.github/workflows/claude-code-review.yml?ref={ref}",
            "--jq", ".content",
        ],
        check=True, capture_output=True, text=True,
    ).stdout
    workflow = base64.b64decode(content).decode()

    def setting(name):
        return section(inputs, name) or nested(workflow, "inputs", name, "default")

    prompt = section(workflow, "prompt")
    prompt = "\n".join(l for l in prompt.splitlines() if "inputs.additional_prompt" not in l)
    prompt = prompt.replace("${{ github.repository }}", repo_slug(repo))
    prompt = re.sub(r"\$\{\{[^}]*\}\}", "<n/a: no PR yet>", prompt).rstrip()
    additional = section(inputs, "additional_prompt")
    if additional:
        prompt += "\n\nRepository-specific instructions:\n" + additional

    # Mirror CI's allowlist, minus Write/Edit (the bot only uses them for the
    # review payload) and gh's write paths, plus read-only git for the diff.
    tools = (
        "Read,Glob,Grep,WebSearch,WebFetch,"
        "Bash(gh pr view:*),Bash(gh pr list:*),Bash(gh pr checks:*),"
        "Bash(git diff:*),Bash(git log:*),Bash(git show:*),Bash(git status:*),Bash(git ls-files:*)"
    )
    extra_tools = setting("additional_allowed_tools")
    if extra_tools:
        tools += "," + extra_tools
    command = [
        "claude", "-p",
        "--model", setting("model"),
        "--effort", setting("effort"),
        "--allowedTools", tools,
        "--disallowedTools", "Write,Edit,NotebookEdit",
        "--permission-mode", "dontAsk",
        # CI has none of the user's settings, hooks, plugins or MCP servers.
        "--setting-sources", "project,local",
        "--strict-mcp-config",
        "--no-session-persistence",
    ]
    for plugin in filter(None, (p.strip() for p in (setting("skills_plugins") or "").split(","))):
        plugin_dir = SKILLS_REPO / "plugins" / plugin
        if plugin_dir.is_dir():
            command += ["--plugin-dir", str(plugin_dir)]
        else:
            print(f"warning: skill plugin {plugin} not found at {plugin_dir}", file=sys.stderr)

    intent = f" and from {args.intent}" if args.intent else ""
    full_prompt = PREAMBLE.format(base=args.base, intent=intent, prompt=prompt)
    if args.dry_run:
        print(json.dumps(command, indent=2))
        print(full_prompt)
        return

    env = {k: v for k, v in os.environ.items() if k != "TMUX_PANE"}
    result = subprocess.run(command, input=full_prompt, cwd=repo, env=env, text=True)
    sys.exit(result.returncode)


if __name__ == "__main__":
    main()
