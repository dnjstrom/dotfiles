"""Home Assistant's REST and websocket API, for Claude and Daniel.

The home-assistant MCP server covers states, history and logs; this covers
the rest (energy settings, the entity registry, ...). It authenticates with
a long-lived access token kept in the macOS Keychain, which needs no prompt
while the Mac is unlocked, and keeps the token out of commands and output.

  ha get <path>            GET /api/<path>
  ha post <path> [json]    POST /api/<path> with a JSON body
  ha ws <type> [json]      websocket command <type>, extra fields as JSON
  ha set-token             store a new token in the Keychain and 1Password

Pass - as the JSON to read it from stdin.
"""

import getpass
import json
import os
import subprocess
import sys
import urllib.error
import urllib.request

from websockets.sync.client import connect

BASE_URL = os.environ.get(
    "HA_URL", "https://home-assistant.tail463646.ts.net"
).rstrip("/")
KEYCHAIN_SERVICE = "home-assistant-token"
OP_ACCOUNT = "my.1password.com"
OP_TITLE = "Home Assistant token (Claude Code)"


def fail(message):
    print(f"ha: {message}", file=sys.stderr)
    sys.exit(1)


def keychain_token():
    result = subprocess.run(
        ["security", "find-generic-password",
         "-s", KEYCHAIN_SERVICE, "-w"],
        capture_output=True, text=True,
    )
    if result.returncode != 0:
        fail("no token in the Keychain; run `ha set-token`")
    return result.stdout.strip()


def rest(method, path, token, body=None):
    request = urllib.request.Request(
        f"{BASE_URL}/api/{path.lstrip('/')}",
        method=method,
        data=None if body is None else json.dumps(body).encode(),
        headers={
            "Authorization": f"Bearer {token}",
            "Content-Type": "application/json",
        },
    )
    try:
        with urllib.request.urlopen(request, timeout=30) as response:
            text = response.read().decode()
    except urllib.error.HTTPError as error:
        fail(f"{method} {path}: {error.code} {error.read().decode()}")
    except urllib.error.URLError as error:
        fail(f"{method} {path}: {error.reason}")
    try:
        return json.loads(text)
    except json.JSONDecodeError:
        return text


def websocket(command_type, fields, token):
    url = BASE_URL.replace("http", "ws", 1) + "/api/websocket"
    with connect(url, max_size=None, open_timeout=30) as ws:
        json.loads(ws.recv())  # auth_required
        ws.send(json.dumps({"type": "auth", "access_token": token}))
        auth = json.loads(ws.recv())
        if auth["type"] != "auth_ok":
            fail(f"websocket auth: {auth.get('message', auth['type'])}")
        ws.send(json.dumps({"id": 1, "type": command_type, **fields}))
        while True:
            message = json.loads(ws.recv(timeout=60))
            if message.get("id") == 1 and message["type"] == "result":
                break
    if not message["success"]:
        error = message["error"]
        fail(f"{command_type}: {error['code']}: {error['message']}")
    return message["result"]


def json_argument(args, default):
    # Reads stdin only for an explicit "-": a caller's stdin can be an open
    # pipe that never closes (Claude's Bash tool), which would hang.
    if not args:
        return default
    text = sys.stdin.read() if args[0] == "-" else args[0]
    try:
        return json.loads(text)
    except json.JSONDecodeError as error:
        fail(f"invalid JSON: {error}")


def set_token():
    token = getpass.getpass("Home Assistant long-lived access token: ")
    token = token.strip()
    if not token:
        fail("no token given")
    rest("GET", "", token)  # fails unless the token works
    subprocess.run(
        ["security", "add-generic-password", "-U",
         "-s", KEYCHAIN_SERVICE, "-a", getpass.getuser(),
         "-l", "Home Assistant token", "-w", token],
        check=True,
    )
    print("Stored in the Keychain.")
    fields = [f"credential[concealed]={token}", f"hostname[text]={BASE_URL}"]
    edit = subprocess.run(
        ["op", "item", "edit", OP_TITLE, "--account", OP_ACCOUNT, *fields],
        capture_output=True, text=True,
    )
    if edit.returncode != 0:
        subprocess.run(
            ["op", "item", "create", "--account", OP_ACCOUNT,
             "--category", "API Credential", "--title", OP_TITLE, *fields],
            check=True, stdout=subprocess.DEVNULL,
        )
    print(f"Stored in 1Password ({OP_ACCOUNT}) as '{OP_TITLE}'.")


def main():
    args = sys.argv[1:]
    if not args or args[0] in ("-h", "--help"):
        print(__doc__.strip())
        return
    command, rest_args = args[0], args[1:]
    if command == "set-token":
        set_token()
        return
    if command in ("get", "post", "ws") and not rest_args:
        fail(f"`ha {command}` needs an argument; see `ha --help`")
    if command == "get":
        result = rest("GET", rest_args[0], keychain_token())
    elif command == "post":
        body = json_argument(rest_args[1:], {})
        result = rest("POST", rest_args[0], keychain_token(), body)
    elif command == "ws":
        fields = json_argument(rest_args[1:], {})
        result = websocket(rest_args[0], fields, keychain_token())
    else:
        fail(f"unknown command {command!r}; see `ha --help`")
    if isinstance(result, str):
        print(result)
    else:
        print(json.dumps(result, indent=2, ensure_ascii=False))


if __name__ == "__main__":
    main()
