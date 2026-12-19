# AGENTS.md

This repo is Daniel's personal macOS system configuration — not an application.
It declaratively configures a single machine (`daniel-aarch64-darwin`) via
[nix-darwin](https://github.com/nix-darwin/nix-darwin),
[home-manager](https://github.com/nix-community/home-manager), and
[Determinate Nix](https://docs.determinate.systems/), using a Nix flake.
There is no build step — "correctness" means the config evaluates and
applying it produces the intended machine state. The few tests run as flake
checks (`nix flake check`).

## Layout

- `flake.nix` — entry point. Defines the `darwinConfigurations` for this
  machine, a `devShell` with an `apply-nix-darwin-configuration` script,
  `checks` (tests), and `formatter` (`nixfmt`).
- `configuration.nix` — the actual system config: Homebrew casks/taps, macOS
  `system.defaults`, and all `home-manager.users.daniel` programs. This is
  where most edits happen.
- `scripts/` — helper scripts, put on `PATH` inside the repo via `.envrc`
  (direnv's `PATH_add scripts`). Includes:
  - `apply-system-config` — thin wrapper around
    `nix develop --command apply-nix-darwin-configuration`, which itself runs
    `sudo darwin-rebuild switch --flake .#daniel-aarch64-darwin`.
  - `upgrade-system` — updates all flake inputs (`nix flake update`) then
    applies via the same `apply-nix-darwin-configuration` command.
- Per-program config folders, each pulled into `configuration.nix` via
  `.source`, `builtins.readFile`, `programs.git.includes`, or (for
  `claude/`) `programs.claude-code` options — **not managed standalone**;
  check `configuration.nix` before assuming how a given file is wired in,
  and update the reference there if you rename or move one of these files:
  - `tmux/` — `tmux.conf` (inlined via `builtins.readFile`),
    `tmux-window-picker.sh` (the Cmd+K window list, sorted by which Claude
    windows need Daniel; built with `writeShellApplication`),
    `tmux-pane-border.sh` and `tmux_claude_usage.py` (runtime helpers
    deployed to `~/.config/tmux/`, not meant to be run manually; the latter
    is built as a flake package), and `tmux_claude_usage_test.py`, run as a
    flake check; run it directly with
    `python3 -m unittest tmux/tmux_claude_usage_test.py` and update it
    alongside the script.
  - `nvim/` — `nvim.lua`, deployed as `~/.config/nvim/init.lua`.
  - `phoenix/` — `phoenix.js`, deployed as `~/.phoenix.js`.
  - `alacritty/` — `alacritty.toml`, deployed as
    `~/.config/alacritty/alacritty.toml`, and `play-alert-sound.c`, its bell
    command, built as a flake package and deployed next to it.
  - `claude/` — `agents/*.md` and `skills/<name>/` (including
    `communication` (voice, contact rules and per-destination format
    for anything others read, preloaded by the `admin` agent), `ship`, `ff`
    (opens the PRs a session created in Firefox), `overnight` (starts
    unattended `/ship` runs, one tmux window per ticket), `update-prs`
    (brings Daniel's PRs up to date with their base; its
    `update-branch.md` is the one branch-update procedure that
    `address-pr-comments`, `request-review` and `ship` point to),
    `request-review` (its `mark-ready.sh` is how it marks PRs ready
    without the prompt `permissions.ask` puts on `gh pr ready`), and
    `supervisor`, the session started by zshrc's `supervisor` function to
    supervise the others; these run their `scripts/` in place from
    `~/.claude/skills/<name>/`; `review-pr` and `retro`, whose
    parallel steps run as Workflow scripts, `workflow.js`, deployed to
    `~/.claude/workflows/` via `home.file` and run by name),
    wired via `programs.claude-code.agents`/`.skills`, plus
    `window_state.py`, the `claude-window-state` command (a flake package)
    that decides each window's attention state for the tab colors and
    window picker from facts its hooks, the session's `set-state` command
    and Claude Code's own session records give it, rings the bell and logs
    turns for the supervisor; the hooks call it through
    `window-state-hook.sh`, and the `claude-window-state` launchd agent
    refreshes every window each minute (its `window_state_test.py` runs as
    a flake check, or directly with
    `python3 -m unittest claude/window_state_test.py`), and
    `programs.claude-code.settings.hooks` builds in `notes-index.sh` (the
    SessionStart hook indexing `~/notes`), `pkill_guard.py`, the
    PreToolUse hook on Bash that refuses pkill/pgrep calls macOS's BSD
    versions would read as extra patterns (built as a flake package; its
    `pkill_guard_test.py` runs as a flake check, or directly with
    `python3 -m unittest claude/pkill_guard_test.py`), `session_snapshot.py`,
    the `session-snapshot` command (a flake package) that the
    `session-snapshot` launchd agent runs every minute to record tmux
    windows and their Claude sessions, and the supervisor restores from on
    start (its `session_snapshot_test.py` runs as a flake check, or
    directly with `python3 -m unittest claude/session_snapshot_test.py`),
    and `statusline.sh`, built into
    the script behind `programs.claude-code.settings.statusLine`, and
    `touch-id-available.sh`, the `touch-id-available` command in
    `home.packages` that Claude's instructions check before running sudo.
  - `ssh/` — `known_hosts`, referenced via `programs.ssh.settings.*
    .UserKnownHostsFile`.
  - `drata/` — `drata-agent-watchdog.sh`, the launchd user agent
    (`launchd.user.agents.drata-agent`) that relaunches the Drata Agent and
    saves diagnostics to `~/Library/Logs/drata-agent-watchdog/` when it stops.
  - `hotspot/` — `hotspot-rejoin.sh`, the launchd user agent
    (`launchd.user.agents.hotspot-rejoin`) that restarts Wi-Fi while the Mac
    is offline shortly after leaving the iPhone's Personal Hotspot, so macOS
    rejoins it as soon as the phone has coverage again; logs to
    `~/Library/Logs/hotspot-rejoin.log`.
  - `homeassistant/` — `ha.py`, the `ha` command (a flake package in
    `home.packages`) that calls Home Assistant's REST and websocket API
    with the long-lived token from the macOS Keychain; `ha set-token`
    stores a new token there and in Daniel's personal 1Password.
  - `zsh/` — `zshrc`, inlined via `builtins.readFile` into `programs.zsh`.
  - `git/` — `gitconfig`, referenced via `programs.git.includes`.

## Making changes

- Match existing style: 2-space indentation everywhere, no trailing tooling
  beyond what's already configured (e.g. `luacheck` for `nvim/nvim.lua`).
- Format changed `.nix` files with the flake's formatter
  (`nix fmt <files>`) before considering a change done. Always pass the
  files: the formatter is plain `nixfmt`, which without arguments reads
  stdin and hangs.
- Sanity-check Nix syntax with `nix-instantiate --parse configuration.nix`,
  and run the tests with `nix flake check`. Neither requires sudo; both are
  safe to run freely. New files must be `git add`ed (or `git add -N`) before
  the flake can see them.
- Skills with an `evals/` folder (`review-pr`, `retro`) have eval cases in
  the `claude plugin eval` layout. After changing such a skill, run them:
  `claude plugin eval claude/skills/<name> --scaffold --allow-tools
  Bash,Agent,Workflow` (real, billed model runs; results land in the
  git-ignored `evals/results/`). Add a case when fixing a behaviour the
  existing ones don't cover.
- Never commit secrets into `zsh/zshrc` or `git/gitconfig` — secrets are
  meant to be sourced from `~/.zshrc.secrets` (untracked, machine-local),
  not this repo.
- Keep commit messages short and imperative, matching `git log` (e.g. "Quick
  wins", "Finder, neovim theme/completion").

## Iterating, applying and committing

Daniel iterates on a change within a session until its design settles, one
change at a time, so:

- Before starting work, run `git status`. If the tree is already dirty, ask
  Daniel what to do with those changes before making any: usually a
  previous session forgot to commit them, and they should be committed (or
  dropped) first, so two changes are never built and applied together.
- Leave changes uncommitted while iterating. Commit only once Daniel says
  he's happy with the change, then commit on `main` (never a branch or PR)
  and push. Never amend or force-push.
- Apply (`scripts/apply-system-config`) mid-iteration only when the change
  has to be live to be tried out (a tmux color, a hook, the Cmd+K picker),
  and say that what's applied is uncommitted. The flake builds from the
  working tree, so an apply ships every uncommitted change in it; another
  session's changes appearing mid-work are a question for Daniel too.
- Once Daniel is happy, commit and apply the final state.

## Do not do without explicit confirmation

- **Never run `scripts/upgrade-system`, `darwin-rebuild switch` directly, or
  any other `sudo` command, and run `scripts/apply-system-config` only as
  described above.** These mutate the live machine (installs/removes
  Homebrew casks per `cleanup = "zap"`, changes system defaults, etc.) and
  are irreversible in practice. Only Daniel triggers an upgrade.
- Treat `flake.lock` as generated — don't hand-edit it; regenerate via
  `nix flake update` only if asked.
