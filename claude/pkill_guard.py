"""Claude Code PreToolUse hook that refuses pkill/pgrep calls macOS misreads.

macOS ships BSD pkill and pgrep, whose option parsing stops at the first
argument that isn't an option. Everything after it is another pattern,
matched (OR) against every process. GNU-style trailing options are the trap:
`pkill -f "merchant-health serve" -u $(id -u) --newest` also matches "-u",
"501" and "--newest", and on 2026-12-04 it SIGTERMed ~18 Claude sessions,
Slack and Linear. So this refuses any pkill/pgrep with more than one pattern,
wherever it sits in the command: after ;, &&, | or a newline, inside $(...),
backticks or `sh -c`, behind sudo, env, xargs and similar wrappers, or called
by full path. killall isn't checked: it matches exact process names, so more
names only ever mean more of what was asked for.

Reads the hook's JSON on stdin and prints a deny decision when it finds such
a call. Tested by pkill_guard_test.py (see flake.nix).
"""

import json
import os
import re
import shlex
import sys

# pkill/pgrep options that take an argument, from macOS's getopt string.
OPTS_WITH_ARG = set("FGMNPUdgjstu")

SIGNALS = {
    "HUP", "INT", "QUIT", "ILL", "TRAP", "ABRT", "IOT", "EMT", "FPE", "KILL",
    "BUS", "SEGV", "SYS", "PIPE", "ALRM", "TERM", "URG", "STOP", "TSTP",
    "CONT", "CHLD", "TTIN", "TTOU", "IO", "XCPU", "XFSZ", "VTALRM", "PROF",
    "WINCH", "INFO", "USR1", "USR2",
}

# Commands that run their arguments as another command, with the options of
# theirs that take an argument.
WRAPPERS = {
    "builtin": "",
    "caffeinate": "tw",
    "command": "",
    "doas": "Cu",
    "env": "CPSu",
    "exec": "a",
    "gtimeout": "ks",
    "nice": "n",
    "nohup": "",
    "sudo": "CDghpRrTtUu",
    "time": "",
    "timeout": "ks",
    "xargs": "EILJPRSns",
}
# Wrappers that take one positional argument before the command.
WRAPPER_POSITIONALS = {"timeout": 1, "gtimeout": 1}

SHELLS = {"sh", "bash", "zsh", "dash", "ksh"}

RESERVED = {
    "!", "{", "}", "if", "then", "else", "elif", "fi", "do", "done", "while",
    "until", "time",
}

SEPARATORS = {";", "&", "&&", "|", "||", "|&", ";;", "(", ")", "\n"}
OPERATORS = ["&&", "||", ";;", "|&", ";", "&", "|", "(", ")"]
REDIRECTIONS = [
    "&>>", "<<<", "<<-", "&>", "<<", ">>", "<&", ">&", "<>", ">|", "<", ">",
]

ASSIGNMENT = re.compile(r"[A-Za-z_][A-Za-z0-9_]*\+?=")

MAX_DEPTH = 8


def find_close(s, i):
    """Index of the ")" closing a "(" that ends just before s[i]."""
    depth = 1
    while i < len(s):
        c = s[i]
        if c == "\\":
            i += 2
            continue
        if c == "'":
            j = s.find("'", i + 1)
            i = len(s) if j < 0 else j + 1
            continue
        if c == '"':
            i = skip_double_quoted(s, i + 1)
            continue
        if c == "(":
            depth += 1
        elif c == ")":
            depth -= 1
            if depth == 0:
                return i
        i += 1
    return len(s)


def skip_double_quoted(s, i):
    """Index just past the '"' closing a string that starts at s[i]."""
    while i < len(s):
        if s[i] == "\\":
            i += 2
        elif s[i] == '"':
            return i + 1
        else:
            i += 1
    return len(s)


def find_backtick(s, i):
    """Index of the unescaped "`" at or after s[i]."""
    while i < len(s):
        if s[i] == "\\":
            i += 2
        elif s[i] == "`":
            return i
        else:
            i += 1
    return len(s)


def tokenize(s):
    """Split a shell command into words and operators.

    Returns (tokens, subs). tokens are (kind, text) pairs with kind "word",
    "op" or "redir"; a redirection's target is the word after it. subs are
    the command strings inside $(...), `...`, <(...) and >(...), to be
    checked on their own. Heredoc bodies are dropped. Unbalanced quotes run
    to the end of the string rather than failing.
    """
    tokens, subs, heredocs = [], [], []
    word, in_word, quoted = [], False, False
    expect_delimiter = None
    i, n = 0, len(s)

    def end_word():
        nonlocal word, in_word, quoted, expect_delimiter
        if in_word:
            text = "".join(word)
            tokens.append(("word", text))
            if expect_delimiter:
                heredocs.append((text, expect_delimiter == "<<-"))
                expect_delimiter = None
        word, in_word, quoted = [], False, False

    def substitution(start, end):
        nonlocal in_word
        subs.append(s[start:end])
        word.append("$(...)")
        in_word = True

    while i < n:
        c = s[i]
        if c == "\\":
            if s.startswith("\n", i + 1):
                i += 2
                continue
            word.append(s[i + 1:i + 2])
            in_word = quoted = True
            i += 2
        elif c == "'":
            j = s.find("'", i + 1)
            j = n if j < 0 else j
            word.append(s[i + 1:j])
            in_word = quoted = True
            i = j + 1
        elif c == '"':
            in_word = quoted = True
            i += 1
            while i < n and s[i] != '"':
                if s[i] == "\\" and s[i + 1:i + 2] in ('"', "\\", "$", "`"):
                    word.append(s[i + 1])
                    i += 2
                elif s.startswith("$(", i):
                    j = find_close(s, i + 2)
                    substitution(i + 2, j)
                    i = j + 1
                elif s[i] == "`":
                    j = find_backtick(s, i + 1)
                    substitution(i + 1, j)
                    i = j + 1
                else:
                    word.append(s[i])
                    i += 1
            i += 1
        elif s.startswith("$(", i) or (
            c in "<>" and s.startswith("(", i + 1) and not in_word
        ):
            j = find_close(s, i + 2)
            substitution(i + 2, j)
            i = j + 1
        elif c == "`":
            j = find_backtick(s, i + 1)
            substitution(i + 1, j)
            i = j + 1
        elif c in " \t":
            end_word()
            i += 1
        elif c == "\n":
            end_word()
            tokens.append(("op", "\n"))
            i += 1
            for delimiter, strip_tabs in heredocs:
                while i < n:
                    end = s.find("\n", i)
                    end = n if end < 0 else end
                    line = s[i:end]
                    i = end + 1
                    if (line.lstrip("\t") if strip_tabs else line) == (
                        delimiter
                    ):
                        break
            heredocs = []
        elif c == "#" and not in_word:
            end = s.find("\n", i)
            i = n if end < 0 else end
        elif c in "<>&" and (
            op := next((r for r in REDIRECTIONS if s.startswith(r, i)), None)
        ):
            # A bare number right before the operator is its file descriptor.
            if in_word and not quoted and "".join(word).isdigit():
                word, in_word = [], False
            end_word()
            tokens.append(("redir", op))
            if op in ("<<", "<<-"):
                expect_delimiter = op
            i += len(op)
        elif c in ";&|()":
            end_word()
            op = next(o for o in OPERATORS if s.startswith(o, i))
            tokens.append(("op", op))
            i += len(op)
        else:
            word.append(c)
            in_word = True
            i += 1
    end_word()
    return tokens, subs


def simple_commands(tokens):
    """The word lists of the simple commands, without redirections."""
    words, skip_next = [], False
    for kind, text in tokens:
        if kind == "op" and text in SEPARATORS:
            if words:
                yield words
            words, skip_next = [], False
        elif kind == "redir":
            skip_next = True
        elif skip_next:
            skip_next = False
        else:
            words.append(text)
    if words:
        yield words


def skip_options(args, opts_with_arg):
    """Index of the first argument after a getopt-style option list."""
    i = 0
    while i < len(args):
        a = args[i]
        if a == "--":
            return i + 1
        if not a.startswith("-") or a == "-":
            return i
        if not a.startswith("--"):
            for k, ch in enumerate(a[1:], 1):
                if ch in opts_with_arg:
                    if k == len(a) - 1:
                        i += 1
                    break
        i += 1
    return i


def unwrap(words):
    """The command a word list actually runs, as a word list, or None."""
    while words:
        while words and (words[0] in RESERVED or ASSIGNMENT.match(words[0])):
            words = words[1:]
        if not words:
            return None
        name = os.path.basename(words[0])
        if name not in WRAPPERS:
            return words
        args = words[1:]
        if name == "command" and any(
            a in ("-v", "-V") for a in args[:skip_options(args, "")]
        ):
            return None
        args = args[skip_options(args, WRAPPERS[name]):]
        while args and ASSIGNMENT.match(args[0]):
            args = args[1:]
        words = args[WRAPPER_POSITIONALS.get(name, 0):]
    return None


def is_signal(arg):
    if not arg.startswith("-"):
        return False
    name = arg[1:].upper()
    return name.isdigit() or name.removeprefix("SIG") in SIGNALS


def extra_patterns(name, args):
    """Arguments BSD pkill/pgrep would read as patterns after the first."""
    if name == "pkill" and args and is_signal(args[0]):
        args = args[1:]
    return args[skip_options(args, OPTS_WITH_ARG):][1:]


def shell_script(args):
    """The script a `sh -c script` call runs, or None."""
    for i, a in enumerate(args):
        if a == "--" or not a.startswith("-"):
            return None
        if not a.startswith("--") and "c" in a[1:]:
            return args[i + 1] if i + 1 < len(args) else None
    return None


def find_problems(command, depth=0):
    """(call, extra patterns) for each misread pkill/pgrep in command."""
    if depth > MAX_DEPTH:
        return []
    tokens, subs = tokenize(command)
    problems = []
    for words in simple_commands(tokens):
        words = unwrap(words)
        if not words:
            continue
        name, args = os.path.basename(words[0]), words[1:]
        if name in ("pkill", "pgrep"):
            extra = extra_patterns(name, args)
            if extra:
                problems.append((shlex.join(words), extra))
        elif name in SHELLS:
            script = shell_script(args)
            if script:
                problems += find_problems(script, depth + 1)
        elif name == "eval":
            problems += find_problems(" ".join(args), depth + 1)
    for sub in subs:
        problems += find_problems(sub, depth + 1)
    return problems


def reason(problems):
    calls = "\n".join(
        f"- `{call}` also matches {', '.join(map(repr, extra))}"
        for call, extra in problems
    )
    return (
        "Blocked: macOS's BSD pkill/pgrep stop reading options at the first"
        " pattern, so every later argument is another pattern, matched"
        " against every process's name (its full command line with -f). On"
        " 2026-12-04 `pkill -f \"merchant-health serve\" -u $(id -u)"
        " --newest` killed ~18 Claude sessions, Slack and Linear this"
        f" way.\n{calls}\n"
        "Kill by PID instead: `kill $(lsof -tiTCP:<port> -sTCP:LISTEN)` for"
        " a server, a PID saved when starting it (`cmd & echo $! > pidfile`),"
        " or `pkill -P $$` for this shell's children. If pkill/pgrep is"
        " needed, put every option before one pattern, e.g. `pkill -f -n"
        " 'merchant-health serve'`, and check what it matches with"
        " `pgrep -lf <same options and pattern>` first."
    )


def main():
    try:
        command = json.load(sys.stdin)["tool_input"]["command"]
    except (ValueError, KeyError, TypeError):
        return
    if not isinstance(command, str):
        return
    problems = find_problems(command)
    if problems:
        json.dump(
            {
                "hookSpecificOutput": {
                    "hookEventName": "PreToolUse",
                    "permissionDecision": "deny",
                    "permissionDecisionReason": reason(problems),
                }
            },
            sys.stdout,
        )


if __name__ == "__main__":
    main()
