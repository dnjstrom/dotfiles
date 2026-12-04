"""Tests for pkill_guard.py, run by `nix flake check` (see flake.nix) or
directly: `python3 -m unittest claude/pkill_guard_test.py`.
"""

import json
import os
import subprocess
import sys
import unittest

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
from pkill_guard import find_problems  # noqa: E402

SCRIPT = os.path.join(os.path.dirname(os.path.abspath(__file__)),
                      "pkill_guard.py")

# The command that killed ~18 Claude sessions, Slack and Linear.
INCIDENT = 'pkill -f "merchant-health serve" -u $(id -u) --newest'

BLOCKED = [
    INCIDENT,
    'pgrep -lf "merchant-health serve" -u 501 --newest',
    "pkill -f foo bar",
    "pkill foo -9",
    "pgrep -f foo -n",
    "/usr/bin/pkill -f foo -u 501",
    "sudo pkill -f foo -u 501",
    "sudo -u root pkill -f foo -n",
    "command pkill -f foo -n",
    "env FOO=1 pkill -f foo -n",
    "FOO=1 nohup pkill -f foo -n",
    "timeout 5 pkill -f foo -n",
    "nice -n 5 pkill -f foo -n",
    "echo x; pkill -f foo -n",
    "cd /tmp && pkill -f foo -n",
    "false || pkill -f foo -n",
    "ps aux | pgrep -f foo -n",
    "echo x\npkill -f foo -n",
    "kill $(pgrep -f foo -u 501)",
    "kill `pgrep -f foo -u 501`",
    'kill "$(pgrep -f foo -u 501)"',
    "x=$(echo $(pgrep -f foo -n))",
    "(pkill -f foo -n)",
    "{ pkill -f foo -n; }",
    "if true; then pkill -f foo -n; fi",
    "bash -c 'pkill -f foo -n'",
    "sh -lc 'pkill -f foo -n'",
    "eval pkill -f foo -n",
    "echo foo | xargs pkill -f bar -n",
    "pkill -9 -f foo -n",
    "pkill -KILL -f foo bar",
    "pkill -f -- foo bar",
    "\\pkill -f foo -n",
    "pkill -f foo -n > /dev/null 2>&1",
]

ALLOWED = [
    'pkill -f -n "merchant-health serve"',
    'pkill -f -u 501 -n "merchant-health serve"',
    "pkill -fn -u501 foo",
    "pkill -9 -f foo",
    "pkill -SIGTERM foo",
    "pkill -P $$",
    "pkill -P $$ -f foo",
    "pgrep -lf foo",
    "pgrep -f foo > /dev/null 2>&1",
    "pgrep -f foo 2>/dev/null",
    "pgrep -f foo >/dev/null && echo up",
    "pgrep -q -f foo || start-it",
    "pgrep -d , -f foo",
    "pgrep -f -- -foo",
    "pkill -t - foo",
    "kill $(lsof -tiTCP:8080 -sTCP:LISTEN)",
    "kill $(pgrep -f -n foo)",
    "killall Slack Linear",
    "command -v pkill pgrep",
    "man pkill",
    "echo 'pkill -f foo -u 501'",
    'git commit -m "Refuse pkill -f foo -u 501"',
    "rg 'pkill -f foo -n' claude/",
    "cat <<'EOF' > note.md\npkill -f foo -u 501 --newest\nEOF\necho done",
    "cat <<-EOF\n\tpkill -f foo -n\n\tEOF",
    'git commit -m "$(cat <<\'EOF\'\nBlock pkill -f a -u 1\nEOF\n)"',
    "# pkill -f foo -n\necho x",
    "echo $((1 + 2))",
    "pgrep",
    "",
]


class FindProblemsTest(unittest.TestCase):
    def test_blocked(self):
        for command in BLOCKED:
            with self.subTest(command=command):
                self.assertTrue(find_problems(command))

    def test_allowed(self):
        for command in ALLOWED:
            with self.subTest(command=command):
                self.assertEqual(find_problems(command), [])

    def test_names_extra_patterns(self):
        [(call, extra)] = find_problems(INCIDENT)
        self.assertEqual(call, "pkill -f 'merchant-health serve' -u '$(...)'"
                         " --newest")
        self.assertEqual(extra, ["-u", "$(...)", "--newest"])

    def test_unbalanced_quotes(self):
        self.assertEqual(find_problems("echo 'pkill -f a b"), [])
        self.assertTrue(find_problems("pkill -f a b 'oops"))


class HookTest(unittest.TestCase):
    def run_hook(self, payload):
        return subprocess.run(
            [sys.executable, SCRIPT], input=payload, capture_output=True,
            text=True, check=True,
        ).stdout

    def test_denies_incident(self):
        out = json.loads(self.run_hook(json.dumps(
            {"tool_name": "Bash", "tool_input": {"command": INCIDENT}})))
        decision = out["hookSpecificOutput"]
        self.assertEqual(decision["permissionDecision"], "deny")
        self.assertIn("lsof -tiTCP", decision["permissionDecisionReason"])
        self.assertIn("'--newest'", decision["permissionDecisionReason"])

    def test_allows_well_formed(self):
        self.assertEqual(self.run_hook(json.dumps({
            "tool_name": "Bash",
            "tool_input": {"command": "pkill -f -n 'merchant-health serve'"},
        })), "")

    def test_ignores_other_input(self):
        self.assertEqual(self.run_hook("not json"), "")
        self.assertEqual(self.run_hook(json.dumps({"tool_input": {}})), "")


if __name__ == "__main__":
    unittest.main()
