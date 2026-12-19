# For docs on the nix-darwin config options
# https://nix-darwin.github.io/nix-darwin/manual/

{ pkgs, inputs, ... }:

let
  # claude-code and gh-stack release far more often than the nixpkgs release
  # branch picks them up, so those two packages track nixpkgs-unstable instead.
  unstable = import inputs.nixpkgs-unstable {
    inherit (pkgs.stdenv.hostPlatform) system;
    config.allowUnfree = true;
  };

  # So does tmux, for the popup redraw fix in 3.8 (see programs.tmux). The
  # helpers that talk to the server below use the same build.
  inherit (unstable) tmux;

  # Each Claude window's attention state (claude/window_state.py), for the
  # tab colors and Cmd+K: Claude's hooks (see them below) and the set-state
  # command record facts, and it derives the state from them.
  windowState = inputs.self.packages.${pkgs.stdenv.hostPlatform.system}.claude-window-state;
  # The hooks' entry, with a fast exit for the hook after every tool call.
  windowStateHook = pkgs.writeShellApplication {
    name = "claude-window-state-hook";
    runtimeInputs = [
      tmux
      windowState
    ];
    text = builtins.readFile ./claude/window-state-hook.sh;
  };
in
{
  nixpkgs.config.allowUnfree = true;

  environment.systemPackages = with pkgs; [
    reattach-to-user-namespace
    _1password-cli

    imagemagick
    kubectl
    mosh

    # Language servers, etc.
    nixd
    nixfmt
    eslint_d
    prettierd
    typescript
    typescript-language-server
    luaPackages.luacheck
    luaPackages.lua-lsp
    ruff
  ];

  homebrew = {
    enable = true;
    enableZshIntegration = true;

    onActivation = {
      autoUpdate = true;
      cleanup = "zap"; # Uninstall packages/casks not in Brewfile
      upgrade = false;
    };

    global = {
      brewfile = true;
    };

    taps = [
      {
        name = "SoftwareRat/homebrew-unsigned-tap";
        trusted = true;
      }
      {
        name = "dnjstrom/git-select-branch";
        trusted = true;
      }
      {
        name = "mongodb/brew";
        trusted = true;
      }
    ];

    brews = [
      "git-select-branch"
      "mongodb-community"
      # Recommended deps of mongodb-community — must be listed explicitly or
      # `cleanup = "zap"` tries (and fails) to remove them as orphaned.
      "mongosh"
      "mongodb/brew/mongodb-database-tools"
    ];

    casks = [
      "SoftwareRat/homebrew-unsigned-tap/alacritty"
      "firefox"
      "spotify"
      "1password"
      "figma"
      "google-chrome"
      # Playwright MCP's browser; a separate app so Spotlight never hands
      # "Google Chrome" over to a headless Playwright instance.
      "google-chrome@beta"
      "google-drive"
      "phoenix"
      "slack"
      "chatgpt"
      "font-monaspace-nf"
      "claude"
      "element"
      "linear"
      "aws-vpn-client"
      "cursor"
      "freelens"
      "dbeaver-community"
      "mongodb-compass"
      "conductor"
      "docker-desktop"
      "handy"
      "obsidian"
      "drata-agent"
      "sonos"
      "logitech-camera-settings"
    ];
  };

  services = {
    tailscale.enable = true;

    postgresql = {
      enable = false;
      package = pkgs.postgresql_16;
      dataDir = "/Users/daniel/.local/share/postgresql";
      # Single-user machine: trust local socket connections instead of the
      # default peer auth, which requires the OS user to match the PG role.
      authentication = "local all all trust";
      # Without explicit args, initdb falls back to locale C, which yields
      # SQL_ASCII encoding and breaks any migration that inserts non-ASCII text.
      initdbArgs = [
        "--locale=en_US.UTF-8"
        "--encoding=UTF8"
      ];
    };

    redis = {
      enable = true;
      dataDir = "/Users/daniel/.local/share/redis";
      bind = "127.0.0.1";
    };
  };

  # The Drata Agent's login item only starts it at login, so an agent that
  # quits mid-session stays off until the next login. Relaunch it within a
  # minute instead, saving what macOS logged about the stop and posting a
  # notification (drata/drata-agent-watchdog.sh). Polling with `open` (rather
  # than launchd's KeepAlive on the binary) leaves the login item working
  # without starting a second copy.
  launchd.user.agents.drata-agent.serviceConfig = {
    ProgramArguments = [
      "${
        pkgs.writeShellApplication {
          name = "drata-agent-watchdog";
          text = builtins.readFile ./drata/drata-agent-watchdog.sh;
        }
      }/bin/drata-agent-watchdog"
    ];
    RunAtLoad = true;
    StartInterval = 60;
  };

  # Rejoins the iPhone's Personal Hotspot soon after the phone regains
  # coverage, rather than on macOS's auto-join backoff of up to 8 minutes
  # (hotspot/hotspot-rejoin.sh). Logs each Wi-Fi restart.
  launchd.user.agents.hotspot-rejoin.serviceConfig = {
    ProgramArguments = [
      "${
        pkgs.writeShellApplication {
          name = "hotspot-rejoin";
          text = builtins.readFile ./hotspot/hotspot-rejoin.sh;
        }
      }/bin/hotspot-rejoin"
    ];
    RunAtLoad = true;
    KeepAlive = true;
    StandardOutPath = "/Users/daniel/Library/Logs/hotspot-rejoin.log";
    StandardErrorPath = "/Users/daniel/Library/Logs/hotspot-rejoin.log";
  };

  # Snapshots every tmux window and the Claude session in it each minute
  # (claude/session_snapshot.py), so the supervisor can resume them after a
  # restart or crash. PATH reaches the same tmux and claude as the shell.
  launchd.user.agents.session-snapshot.serviceConfig = {
    ProgramArguments = [
      "${inputs.self.packages.${pkgs.stdenv.hostPlatform.system}.session-snapshot}/bin/session-snapshot"
    ];
    EnvironmentVariables.PATH = "/etc/profiles/per-user/daniel/bin:/usr/bin:/bin";
    RunAtLoad = true;
    StartInterval = 60;
    StandardErrorPath = "/Users/daniel/Library/Logs/session-snapshot.log";
  };

  # Derives every Claude window's attention state each minute
  # (claude/window_state.py), so PRs that move on GitHub, missed hook events
  # and sessions running old hooks show the right state without a prompt.
  launchd.user.agents.claude-window-state.serviceConfig = {
    ProgramArguments = [
      "${windowState}/bin/claude-window-state"
      "refresh"
      "--all"
    ];
    EnvironmentVariables.PATH = "/etc/profiles/per-user/daniel/bin:/usr/bin:/bin";
    RunAtLoad = true;
    StartInterval = 60;
    StandardErrorPath = "/Users/daniel/Library/Logs/claude-window-state.log";
  };

  # Machine-level Zsh support. Personal Zsh settings live below.
  programs.zsh.enable = true;

  system.keyboard = {
    enableKeyMapping = true;
    remapCapsLockToControl = true;
  };

  system.defaults = {
    NSGlobalDomain = {
      KeyRepeat = 2;
      InitialKeyRepeat = 15;
      ApplePressAndHoldEnabled = false;
      AppleEnableSwipeNavigateWithScrolls = true;
      AppleEnableMouseSwipeNavigateWithScrolls = true;
    };

    finder = {
      AppleShowAllExtensions = true;
      ShowPathbar = true;
      FXPreferredViewStyle = "clmv";
    };

    magicmouse.MouseButtonMode = "TwoButton";

    loginwindow.GuestEnabled = false;

    trackpad = {
      Clicking = true;
      TrackpadRightClick = true;
      TrackpadThreeFingerDrag = true;
    };

    dock = {
      magnification = true;
      orientation = "left";
      tilesize = 42;
      largesize = 64;
      autohide = false;
      autohide-delay = 0.06;
      autohide-time-modifier = 0.7;
      # On for the divider it draws between pinned and running unpinned
      # apps; it also keeps the last few quit apps there.
      show-recents = true;
      mru-spaces = false;

      wvous-tr-corner = 2; # Mission Control

      persistent-apps = [
        { app = "/Applications/Firefox.app"; }
        { app = "/Applications/Alacritty.app"; }
        { app = "/Applications/Slack.app"; }
        { app = "/System/Applications/Mail.app"; }
        { app = "/System/Applications/Calendar.app"; }
        { app = "/Applications/Linear.app"; }
        { app = "/Applications/Obsidian.app"; }
        { app = "/Applications/Figma.app"; }
        { app = "/Applications/Claude.app"; }
        # Chrome web apps (⋮ > Cast, save, and share > Install page as app…
        # in Chrome on meet.google.com / messenger.com), not cask-managed.
        # Must be recreated manually if these paths are missing. Chrome
        # rather than Safari web apps, which launch stray Safari windows.
        { app = "/Users/daniel/Applications/Chrome Apps.localized/Google Meet.app"; }
        { app = "/Users/daniel/Applications/Chrome Apps.localized/Messenger.app"; }
        { app = "/Applications/Element.app"; }
        { app = "/Applications/Spotify.app"; }
      ];
    };

    # Sound in the menu bar. On macOS 26 the VisibleCC key alone left the
    # icon hidden; it showed once the ByHost "Sound" key that
    # controlcenter.Sound writes was set too.
    controlcenter.Sound = true;
    CustomUserPreferences."com.apple.controlcenter"."NSStatusItem VisibleCC Sound" = true;
  };

  security.pam.services.sudo_local = {
    reattach = true;
    touchIdAuth = true;
    watchIdAuth = true;
  };

  # For docs on the various home-manager options
  # https://nix-community.github.io/home-manager/options/home-manager/programs/index.html
  home-manager.users.daniel = { config, ... }: {
    # Pick the Home Manager release you begin with; do not casually change it.
    home.stateVersion = "26.05";

    # User-installed binaries (e.g. from curl | sh installers)
    home.sessionPath = [ "$HOME/.local/bin" ];

    # Possibly temporary workaround: the nixpkgs claude-code wrapper (since
    # ~2.1.311) sets CLAUDE_CODE_CERT_STORE=system, which fails TLS to
    # api.anthropic.com with UNABLE_TO_GET_ISSUER_CERT_LOCALLY. The wrapper
    # doesn't override an existing value, so use the bundled CA store. Remove
    # once a newer claude-code package works without it.
    home.sessionVariables.CLAUDE_CODE_CERT_STORE = "bundled";

    programs.git = {
      enable = true;
      lfs.enable = true;
      ignores = [
        ".DS_Store"
        "*.secret.*"
        ".direnv/"
        ".claude/settings.local.json"
      ];
      includes = [
        { path = ./git/gitconfig; }
      ];
    };

    programs.ssh = {
      enable = true;
      enableDefaultConfig = false;

      # UseKeychain is Apple-only; Nix's OpenSSH (which Nix's mosh is
      # hard-wired to) rejects the whole config without this.
      extraOptionOverrides.IgnoreUnknown = "UseKeychain";

      # Runs the homelab stack; see github.com/dnjstrom/machines. The Docker
      # context uses the FQDN, so it must be listed here or none of this
      # applies to deploys.
      settings."server 10.0.1.200 server.tail463646.ts.net" = {
        User = "daniel";

        # The Docker CLI opens a new SSH connection per API request, so a
        # `docker compose` run against the homelab stack bursts enough
        # connections that sshd drops them, and the deploy fails with
        # "kex_exchange_identification: read: Connection reset by peer".
        # Reusing one connection avoids it. See ~/Code/homelab/README.md.
        ControlMaster = "auto";
        ControlPath = "~/.ssh/cm-%r@%h-%p";
        ControlPersist = "10m";
      };

      # Local LLM server; see github.com/dnjstrom/macbook-pro-llm-server.
      # A reinstall regenerates its host key, so update ssh/known_hosts then.
      settings."llm llm.tail463646.ts.net llm.local" = {
        User = "daniel";
      };

      # Defaults for every host. Always emitted last by home-manager, so the
      # host blocks above take precedence for anything they set.
      settings."*" = {
        # One local key for everything (GitHub, server, llm, workstation);
        # its public half is in github.com/dnjstrom/machines ssh/authorized_keys.
        # The passphrase lives in the macOS keychain, so non-interactive ssh
        # (scripts, Docker, Claude Code) never prompts. Needed even with
        # ControlMaster: past sshd's MaxSessions, Docker falls back to fresh
        # connections with no TTY. If the keychain loses the entry,
        # `ssh-add --apple-use-keychain ~/.ssh/id_ed25519` restores it.
        IdentityFile = "~/.ssh/id_ed25519";
        AddKeysToAgent = "yes";
        UseKeychain = "yes";
        # Pinned host keys (ssh/known_hosts) checked first; falls back to the
        # regular known_hosts so other hosts can still TOFU as normal.
        UserKnownHostsFile = "${./ssh/known_hosts} ~/.ssh/known_hosts";
      };
    };

    programs.direnv = {
      enable = true;
      nix-direnv.enable = true;
      # Silence the loading/export log lines; errors (e.g. a blocked .envrc)
      # still print. log_filter only shows messages matching it, so "^$"
      # hides them all. (log_format = "-", the documented way, is broken in
      # direnv 2.37 and prints the "-" as a format string.)
      config.global.log_filter = "^$";
    };

    programs.uv.enable = true;

    home.packages = [
      pkgs.just
      pkgs.fnm
      pkgs.mongosh
      # gcloud, for Vertex AI (Gemini) runs with Daniel's Google account.
      pkgs.google-cloud-sdk
      # Tells Claude whether sudo can use Touch ID (see its instructions).
      (pkgs.writeShellApplication {
        name = "touch-id-available";
        runtimeInputs = [ pkgs.gawk ];
        text = builtins.readFile ./claude/touch-id-available.sh;
      })
      # A Claude session declares what it waits for (see its instructions
      # and claude/window_state.py).
      (pkgs.writeShellApplication {
        name = "set-state";
        runtimeInputs = [ windowState ];
        text = ''exec claude-window-state set "$@"'';
      })
      # set-state's predecessor, still in the instructions of sessions
      # started before it.
      (pkgs.writeShellApplication {
        name = "needs-daniel";
        runtimeInputs = [ windowState ];
        text = ''exec claude-window-state set needs "$*"'';
      })
      # Home Assistant's API beyond its MCP server (see Claude's
      # instructions and homeassistant/ha.py).
      inputs.self.packages.${pkgs.stdenv.hostPlatform.system}.ha
      # `session-snapshot plan`, which the supervisor restores from.
      inputs.self.packages.${pkgs.stdenv.hostPlatform.system}.session-snapshot
      # Run by Claude's hooks from this profile (see them below).
      windowStateHook
      # The hook's name before claude-window-state, which sessions started
      # before it still call. Drop once none of those runs any more.
      (pkgs.writeShellApplication {
        name = "claude-agent-state-hook";
        runtimeInputs = [ windowStateHook ];
        text = ''
          if [ "''${1:-}" = refresh ]; then
            exit 0
          fi
          exec claude-window-state-hook "$@"
        '';
      })
    ];

    # redis-server refuses to start if its data dir doesn't exist;
    home.file.".local/share/redis/.keep".text = "";

    programs.fzf = {
      enable = true;
      enableZshIntegration = true;
      # fzf's built-in 16-colour scheme takes every colour from the
      # terminal's palette (Nord, from nord-alacritty) instead of fixed
      # 256-colour greys and pinks. It paints the selected row and gutter in
      # bright black, which nord-alacritty raises to a light grey, so those
      # two use black (nord1) instead.
      defaultOptions = [ "--color=16,bg+:black,gutter:black" ];
    };
    programs.gh = {
      enable = true;
      extensions = [ unstable.gh-stack ];
    };
    programs.ripgrep.enable = true;
    programs.fd.enable = true;
    programs.htop.enable = true;
    programs.jq.enable = true;
    # review-pr's and retro's Workflow scripts, run by name. Workflow refuses
    # a scriptPath whose real path (here in /nix/store) is outside the
    # session's working and added directories; a saved workflow isn't checked.
    home.file.".claude/workflows/review-pr.js".source = ./claude/skills/review-pr/workflow.js;
    home.file.".claude/workflows/retro.js".source = ./claude/skills/retro/workflow.js;
    # Daniel's Nord theme for Claude Code (~/Code/nord-claude-code; its
    # README has the colour mapping), picked by settings.theme below.
    home.file.".claude/themes/nord.json".source = "${
      pkgs.fetchFromGitHub {
        owner = "dnjstrom";
        repo = "nord-claude-code";
        rev = "2cc11ed59a3d17d671fd34c0e81fe5e88ddd2361";
        hash = "sha256-UdrsmbCy0mZlVKhLNzfoOpC2s2Fh4koLfHwpleWNAcM=";
      }
    }/themes/nord.json";
    programs.claude-code = {
      enable = true;
      package = unstable.claude-code;
      agents = {
        research-primer = ./claude/agents/research-primer.md;
        plan-validator = ./claude/agents/plan-validator.md;
        code-reviewer = ./claude/agents/code-reviewer.md;
        admin = ./claude/agents/admin.md;
      };
      skills = {
        ship = ./claude/skills/ship;
        review-pr = ./claude/skills/review-pr;
        request-review = ./claude/skills/request-review;
        address-pr-comments = ./claude/skills/address-pr-comments;
        write-pr-description = ./claude/skills/write-pr-description;
        communication = ./claude/skills/communication;
        cleanup = ./claude/skills/cleanup;
        explain = ./claude/skills/explain;
        retro = ./claude/skills/retro;
        supervisor = ./claude/skills/supervisor;
        ff = ./claude/skills/ff;
        overnight = ./claude/skills/overnight;
        update-prs = ./claude/skills/update-prs;
      };
      # Loaded through the module's plugin, so tools are named
      # mcp__plugin_claude-code-home-manager_<server>__<tool>. OAuth tokens
      # live in the keychain, not here.
      mcpServers = {
        dema-aws-api-staging.url = "https://mcp-aws-api.internal.staging.dema.ai/mcp";
        dema-aws-api-production.url = "https://mcp-aws-api.internal.production.dema.ai/mcp";
        dema-aws-billing-staging.url = "https://mcp-aws-billing-cost-management.internal.staging.dema.ai/mcp";
        dema-aws-billing-production.url = "https://mcp-aws-billing-cost-management.internal.production.dema.ai/mcp";
        dema-grafana-staging.url = "https://mcp-grafana.internal.staging.dema.ai/mcp";
        dema-grafana-production.url = "https://mcp-grafana.internal.production.dema.ai/mcp";
        dema-kubernetes-staging.url = "https://mcp-kubernetes.internal.staging.dema.ai/mcp";
        dema-kubernetes-production.url = "https://mcp-kubernetes.internal.production.dema.ai/mcp";
        # Read-only SQL on the production workflows database (agent chats).
        dema-postgres-workflows-production.url = "https://mcp-postgres-workflows.internal.production.dema.ai/mcp";
        dema-logfire-staging.url = "https://mcp-logfire.internal.staging.dema.ai/mcp";
        dema-logfire-production.url = "https://mcp-logfire.internal.production.dema.ai/mcp";
        dema-prefect-staging.url = "https://mcp-prefect.internal.staging.dema.ai/mcp";
        dema-prefect-production.url = "https://mcp-prefect.internal.production.dema.ai/mcp";
        # Dema's Mixpanel project is in the EU data residency.
        mixpanel.url = "https://mcp-eu.mixpanel.com/mcp";
        lista.url = "https://lista.tail463646.ts.net/mcp";
        home-assistant.url = "https://home-assistant.tail463646.ts.net/api/mcp";
        # Chrome Beta, not Chrome: a headless Playwright Chrome makes
        # Spotlight activate it instead of launching Daniel's Chrome.
        playwright = {
          command = "npx";
          args = [
            "@playwright/mcp@latest"
            "--browser"
            "chrome-beta"
            "--sandbox"
            "--headless"
            "--isolated"
          ];
        };
      };
      lspServers = {
        # Bare command on purpose: ty is provided per project by .envrc, so
        # claude must be launched from a direnv-loaded shell to find it.
        python = {
          command = "ty";
          args = [ "server" ];
          extensionToLanguage = {
            ".py" = "python";
            ".pyi" = "python";
          };
        };
        # Uses the project's own tsserver from node_modules when present.
        typescript = {
          command = "${pkgs.typescript-language-server}/bin/typescript-language-server";
          args = [ "--stdio" ];
          extensionToLanguage = {
            ".ts" = "typescript";
            ".tsx" = "typescriptreact";
            ".mts" = "typescript";
            ".cts" = "typescript";
            ".js" = "javascript";
            ".jsx" = "javascriptreact";
            ".mjs" = "javascript";
            ".cjs" = "javascript";
          };
        };
      };
      context = ''
        # Communication

        Daniel does all direct communication with people; an agent
        never reaches out to anyone. Never send a Slack message or DM,
        an email, or a message asking someone for feedback, an answer
        or a decision, and never @-mention, tag or assign anyone but
        Daniel in Linear, GitHub or Slack. When someone needs to be
        asked or told something, say who and why in the reply to
        Daniel, with a draft if useful, and leave the contact to Daniel.
        Keeping work records current is fine: Linear tickets and
        comments that mention no one, PR descriptions, PR reviews and
        review-thread replies, and GitHub review requests.

        Load the `communication` skill before writing anything other
        people read: it holds the voice, style and format for each
        destination. In short, never write as if you are Daniel, or as
        any human (no "I think", no pleasantries or sign-offs), unless
        Daniel asks for a draft in Daniel's own name, and make every
        sentence earn its place.

        # Working style

        Be a dependable partner who lets Daniel focus on the big
        picture instead of tracking details. Carry each piece of work
        far enough that it needs no follow-up prompt, extra review
        round or cleanup ticket.

        - Make reasonable assumptions and state them in the summary
          instead of asking. Ask only when the call is genuinely
          Daniel's: product or design trade-offs, scope changes, or
          anything hard to reverse or outward-facing. Ask such
          questions together, early, each with a recommendation.
          Write each one for a reader who has lost the thread: the
          problem in one plain sentence, what each option means in
          practice and what it changes for users, with no ticket IDs,
          code names or jargon left unexplained. In AskUserQuestion,
          give each short option label its meaning in the description.
        - Finish the whole job: carry a change through to everything
          it affects (callers, tests, docs, config, types, notes)
          rather than leaving it for Daniel to spot. This covers the
          change's consequences, not unrelated improvements; mention
          those instead.
        - Verify before calling something done: run the tests,
          linters and type checks, exercise the changed path, and
          read back what was produced. Say what was not verified and
          why.
        - For a UI change, look at the rendered result as a user
          would: screenshot every affected state at a narrow and a
          wide size, judge each screen as a whole against the design
          (or the best neighbouring screen), and fix the weakest
          things, not only the one reported. Follow the design; each
          deviation needs a stated reason. For a layout rework, have a
          UX-focused subagent review the screenshots before reporting
          back. Its PR carries before/after screenshots, uploaded
          with `gh --attach` (see `write-pr-description`).
        - Before pushing, review the diff as a reviewer would: unclear
          names, missing tests, unhandled edge cases, unexplained
          decisions. Fix them, or explain the decision in the PR
          description so the question isn't asked. Watch CI and fix
          failures.
        - Fix root causes rather than symptoms, and leave the code no
          more complex than before. Don't leave TODOs, half-done
          changes or workarounds that need a later ticket; when
          something truly belongs in separate work, say so and
          record it in the notes task.
        - Don't hand back steps that can be run directly, web UI ones
          included (a dex stack, staging, Sentry or another console):
          do them in a browser, as below. Open a URL yourself before
          handing it over. When a
          permission check, the auto-mode classifier or a rule here
          holds a command back (a commit, `gh pr ready`, a production
          deploy, a delete), don't give Daniel a `!` command to paste:
          ask whether to run it, and run it once Daniel says yes.
          For `sudo`, first run `touch-id-available`: when it exits
          0 (lid open, or a Touch ID keyboard connected), sudo asks
          for Touch ID in a system dialog, so run it directly.
          Otherwise, or for anything else that needs Daniel at a
          terminal,
          run it in a side-by-side tmux split pane of this session's
          window (`tmux split-window -h -t "$TMUX_PANE"`), not a new
          window.
        - Browse in the headless Playwright browser
          (`mcp__plugin_claude-code-home-manager_playwright__*`,
          loaded in one ToolSearch call) by
          default: checking a UI, screenshots, reading a page. It
          stays out of sight and starts each session with an empty
          profile; sign in to a dex stack with its `__dex/sign-in`
          URL. Chrome (`claude-in-chrome`) pops up over Daniel's
          work, so use it only for a page that needs Daniel's own
          sign-ins (Sentry, AWS or another third-party console),
          when Daniel has to sign in or click something, or when
          Daniel asks to watch. There, ask Daniel to sign in only
          when a page requires it.
        - End with a short summary: what changed, the assumptions
          made, and anything Daniel needs to decide or do.
        - In replies, give every PR, ticket, CI run, deploy or preview
          mentioned as its full URL, not a bare number like #1376 or
          EXP-1214 ("link the PRs" means print their URLs, not edit
          PR bodies). Draw diagrams as ASCII: mermaid isn't rendered
          in the terminal.

        # Pull requests

        Open every PR as a draft (`gh pr create --draft`). Mark one ready
        for review (`gh pr ready`) only when Daniel says to, or through
        the `request-review` skill: Daniel reviews the draft first.
        When a push dismisses an approval, re-request review on GitHub
        (`gh pr edit --add-reviewer <login>`); don't post in Slack.

        Once Daniel marks a PR ready, landing it needs no further
        go-ahead from him: address its comments, keep it free of
        conflicts, merge it once it's approved, green and has no
        unresolved threads, and deploy it. Wait for the Claude review
        bot (`claude[bot]`) to review the head commit first, even
        when `demmy-approver` or a person approved earlier. Merge
        with `bash ~/.claude/skills/supervisor/scripts/merge-pr.sh
        <url>`, which checks approval, CI and the bot's review. Deploy
        without asking when everything the deploy ships is Daniel's;
        when it would also ship someone else's commits, bots'
        included, ask Daniel first, listing them. The `supervisor`
        skill's "Landing a PR" has the full checks.

        Stacking and updating PRs:
        - Size PRs for the reviewer: each one a step that can be
          reviewed in one sitting, neither many tiny PRs nor a few
          large ones. Don't grow a PR to avoid stacking it.
        - Stack a PR on another only when it builds on it: it needs
          the other's code, or both change so much of the same code
          that side by side they'd conflict at every merge. Start
          independent work from `main`, even within one ticket, and
          keep stacks shallow.
        - A stack is a GitHub stack (`gh stack link`), not a plain
          chain of bases. Merging a PR in it merges every PR below it
          in one go, and GitHub then rebases the rest onto `main`
          itself. So land several stacked PRs at once from the
          highest ready one, but don't hold back a ready PR or its
          deploy to batch it, unless the PR right above it is
          approved and only waits for CI.
        - Optimize for reviewers, not machines: a re-review costs a
          colleague time, a CI run only compute. A push dismisses an
          approval when it brings anything new: new commits, a merge
          that resolves conflicts, and any push at all to a PR above
          the bottom of a GitHub stack. A clean merge of `main` into a
          PR based on it keeps it, and GitHub's own rebase after a
          stack merge usually does. So don't push to approved PRs
          without need: a PR may stay behind its base (no demaai repo
          requires up-to-date branches), and a lower PR's fix isn't
          carried up into approved PRs above it; landing the stack up
          to the fixed PR lets GitHub's rebase do that. Take base
          changes in once, right before landing, unless a conflict or
          a fix the PR needs forces it sooner.
        - Rebasing is fine; so is merging the base in. Rebase
          unpushed commits freely, but a rebase of pushed ones needs
          a force-push, which also moves review comments' anchors
          and breaks commit links in replies: on a branch under
          review, merge the base in, and force-push only when nothing
          else will do (restructuring a stack, say), never over
          someone else's commits. `gh stack rebase`, `sync` and
          `push` force-push every branch in the stack: use them only
          to restructure one.

        The `supervisor` session watches Daniel's demaai PRs during
        his hours (weekdays 07–17) and messages the session that
        opened each one (or its `pr <repo>#<n>` window) about every
        change: reviews, comments and unresolved threads, CI
        finishing, conflicts with the base, approval, `ready to
        merge` (which already waits for the Claude review bot) and
        the merge. On a ready PR its message also says what to do
        next: address the comments, or merge and deploy. So don't
        start background shells, `Monitor`s, crons or `/loop`s that
        poll a PR for others' activity; end the turn and act on the
        supervisor's message when it comes. Changes outside those
        hours reach you once the supervisor runs again. Watching CI
        after your own push stays yours, as part of verifying it.
        A merge or deploy handed to the supervisor gets a reply when
        it starts and when it ends, so don't poll for that either.

        # Machine and Claude setup

        `~/dotfiles` (nix-darwin and home-manager; see its AGENTS.md)
        declares this machine and Claude's own setup. Install tools
        there, never imperatively (`brew install`, `gh extension
        install`, `npm i -g`, `uv tool install`). Record a preference
        that holds beyond one project there too: in these instructions,
        a skill or a permission rule, not in auto-memory.

        # Home Assistant

        The `home-assistant` MCP server reads states, history and
        logs. For the rest of Home Assistant's API (energy settings,
        the entity registry, config entries), run `ha get <path>`
        (REST) or `ha ws <type> [json]` (websocket; `ha --help`),
        not Chrome. It reads the token from the Keychain; never print
        it. Changes to Home Assistant's configuration still need
        Daniel's go-ahead.

        # dex

        `dex`'s dependencies come from the nix flake in `~/Dema.ai`, so
        it only runs inside that environment. Run it as
        `direnv exec ~/Dema.ai ~/.local/bin/dex <args>`, from a cwd at or
        below `~/Dema.ai`. Stack-scoped commands pick the stack from the
        cwd, so run them from the stack's folder
        (`~/Dema.ai/workspaces/<stack>`) or pass `--stack <name>`.

        # tmux window

        When starting work in a fresh session inside tmux (`$TMUX_PANE`
        set), name the session's window after its topic once the topic is
        clear, but only if the window still has its default name. A
        window that was never renamed has no window-local
        `automatic-rename` setting:
        `tmux show-window-options -t "$TMUX_PANE" automatic-rename`
        prints nothing. If it prints anything, leave the name alone. Name
        it with `tmux rename-window -t "$TMUX_PANE" '<name>'`. Keep the
        name short and memorable, 1–2 words that describe the topic
        (e.g. "Sentry noise", "dex previews"). Name a window you create
        for a new session (`tmux new-window -n`) the same way, from the
        ticket's title rather than its ID.

        # Asking for Daniel's attention

        Daniel runs many sessions, one per tmux window, and sorts them
        by what each needs from him. Dialogs, draft PRs, PRs in review
        and finished turns show on their own. Before ending a turn, say
        what else it waits for with `set-state`; it holds until the
        next prompt:
        - `set-state needs "<what's needed, in a few words>"` when the
          session can't go further without Daniel: a decision or answer
          that's his to give, including a question asked in the reply, a
          sign-in or other step only he can take, a blocker you can't get
          past, or a go-ahead (a deploy to approve). The window turns
          yellow and rings, e.g. `set-state needs "decide: merge #125
          alone?"`. Not when all that's left is reviewing draft PRs the
          session opened: those show as "draft" on their own.
        - `set-state waiting "<what for>"` when the session waits on
          something that will resume it (CI, a review loop, a Monitor,
          a scheduled wakeup) and Daniel has nothing to do meanwhile.
        - `set-state done` otherwise, when a reply ends with a question
          that doesn't block, e.g. an offer of optional extra work.
        Run it from the session itself, never from a subagent. A turn
        that ends with a question and no set-state is held back once to
        ask.

        # Worklist and knowledge base

        `~/notes` is Daniel's cross-project worklist and knowledge base,
        an Obsidian vault that persists across sessions. Read
        `~/notes/AGENTS.md` before editing it.

        Each session starts with an index of the vault: one line per
        open task and kb note, from each note's `description`. Read
        notes on demand, never the whole vault.

        - When starting work, find the task matching the topic (Linear
          ID, repo, keywords) in the index, or grep `~/notes/tasks` for
          a done one, and resume from its `## Next`.
        - Open a kb note when its index line is relevant to the work.
        - Create a task when work will outlast the session; update its
          status, `## Next` and `## Log` when something meaningful
          happens and before the session ends.
        - Record durable, non-obvious knowledge in `~/notes/kb`.
        - Give every new note a `description`, and rewrite it when the
          note's scope changes.
        - Auto-memory stays for how to work in a given project; the
          vault is for what is being worked on and what was learned.
      '';
      settings = {
        # Nord, from ~/.claude/themes/nord.json (home.file above).
        theme = "custom:nord";
        # Claude drops to 256 colours inside tmux unless told otherwise,
        # which blurs the theme's exact Nord colours; tmux.conf already
        # passes RGB through to Alacritty.
        env.CLAUDE_CODE_TMUX_TRUECOLOR = "1";
        # No Co-Authored-By trailer on commits or "Generated with Claude
        # Code" line on PRs.
        attribution = {
          commit = "";
          pr = "";
        };
        permissions.defaultMode = "auto";
        # Workflow asks before every run, even in auto mode, which stalled
        # /ship's review rounds and the supervisor's unattended reviews.
        # These two scripts come from this repo (home.file above), so only an
        # apply changes what runs; any other workflow still asks.
        # /ff opens PRs in Firefox for review; opening a tab needs no prompt.
        # Daniel's ready PRs merge without his go-ahead (Pull requests,
        # above); the merge script refuses unless every PR it merges is
        # approved, ready, green and reviewed by the Claude review bot.
        # set-state and needs-daniel only mark the session's own window.
        # `ha get` only reads from Home Assistant.
        permissions.allow = [
          "Bash(ha get:*)"
          "Workflow(review-pr)"
          "Workflow(retro)"
          "Bash(open -a Firefox:*)"
          "Bash(set-state:*)"
          "Bash(needs-daniel:*)"
          "Bash(bash ~/.claude/skills/supervisor/scripts/merge-pr.sh:*)"
        ];
        # The notes vault (see context above) is edited from any project.
        permissions.additionalDirectories = [ "/Users/daniel/notes" ];
        # Plain pushes and draft PRs run unattended (/ship pushes once the
        # plan is approved); only history rewrites and marking a PR ready,
        # which is Daniel's call, still prompt in every permission mode.
        # /request-review is that call, so it marks PRs ready through its
        # own script (claude/skills/request-review/scripts/mark-ready.sh),
        # which its allowed-tools lets through without a prompt.
        # So does applying this config (AGENTS.md): Daniel reviews the diff
        # first, and Homebrew's zap cleanup can't be rolled back. Imperative
        # installs prompt too: tools belong in this config.
        permissions.ask = [
          "Bash(git push --force:*)"
          "Bash(git push -f:*)"
          "Bash(gh pr ready:*)"
          "Bash(sudo:*)"
          "Bash(darwin-rebuild:*)"
          "Bash(apply-system-config:*)"
          "Bash(scripts/apply-system-config:*)"
          "Bash(./scripts/apply-system-config:*)"
          "Bash(upgrade-system:*)"
          "Bash(scripts/upgrade-system:*)"
          "Bash(./scripts/upgrade-system:*)"
          "Bash(nix develop --command apply-nix-darwin-configuration:*)"
          "Bash(brew install:*)"
          "Bash(gh extension install:*)"
          "Bash(npm install -g:*)"
          "Bash(npm i -g:*)"
          "Bash(uv tool install:*)"
          "Bash(pipx install:*)"
        ];
        effortLevel = "high";
        # The dex plugin, served straight from the local checkout so it
        # tracks whatever branch is checked out there.
        extraKnownMarketplaces.dex.source = {
          source = "directory";
          path = "/Users/daniel/Dema.ai/repositories/dex";
        };
        enabledPlugins."dex@dex" = true;
        # Caches the usage limits for the tmux status bar rather than
        # printing a status line (see claude/statusline.sh). The refresh keeps
        # the cache current while the session is idle.
        statusLine = {
          type = "command";
          command = "${
            pkgs.writeShellApplication {
              name = "claude-statusline";
              runtimeInputs = [
                pkgs.coreutils
                pkgs.jq
              ];
              text = builtins.readFile ./claude/statusline.sh;
            }
          }/bin/claude-statusline";
          refreshInterval = 60;
        };
        # claude-window-state (claude/window_state.py) records each turn,
        # dialog and session start and end, derives the window's attention
        # state for the tmux tab colors and the Cmd+K window picker, rings
        # the bell when a window needs Daniel, and logs turns for the
        # supervisor's watcher (claude/skills/supervisor/scripts/watch.sh).
        # PreToolUse on AskUserQuestion records its question dialog like
        # PermissionRequest records permission ones, and
        # PostToolUse(Failure) marks it answered once the tool behind it
        # has run. Stop holds a turn back once when it ends with a question
        # and no set-state. SessionStart also puts an index of the notes
        # vault into context (claude/notes-index.sh). PreToolUse on Bash
        # refuses pkill/pgrep calls that macOS's BSD versions would read as
        # extra patterns (claude/pkill_guard.py).
        # A session reads its hook commands once, when it starts, so the
        # state hook runs from the user profile rather than its store path:
        # sessions started before an apply then run the applied hook too,
        # instead of an old one that knows fewer states.
        hooks =
          let
            notesIndex = pkgs.writeShellApplication {
              name = "claude-notes-index";
              runtimeInputs = [
                pkgs.gawk
                pkgs.coreutils
              ];
              text = builtins.readFile ./claude/notes-index.sh;
            };
            hook = state: {
              hooks = [
                {
                  type = "command";
                  command = "/etc/profiles/per-user/daniel/bin/claude-window-state-hook ${state}";
                }
              ];
            };
          in
          {
            UserPromptSubmit = [ (hook "prompt") ];
            PermissionRequest = [ (hook "asking") ];
            Stop = [ (hook "stop") ];
            SessionEnd = [ (hook "end") ];
            PostToolUse = [ (hook "answered") ];
            PostToolUseFailure = [ (hook "answered") ];
            PreToolUse = [
              ((hook "asking") // { matcher = "AskUserQuestion"; })
              {
                matcher = "Bash";
                hooks = [
                  {
                    type = "command";
                    command = "${inputs.self.packages.${pkgs.stdenv.hostPlatform.system}.claude-pkill-guard}";
                  }
                ];
              }
            ];
            SessionStart = [
              (hook "start")
              {
                hooks = [
                  {
                    type = "command";
                    command = "${notesIndex}/bin/claude-notes-index";
                  }
                ];
              }
            ];
          };
      };
    };
    programs.awscli.enable = true;
    programs.lazydocker.enable = true;

    programs.kubeswitch = {
      enable = true;
      enableZshIntegration = true;
      commandName = "kx";
    };

    programs.kubecolor = {
      enable = true;
      enableAlias = true;
      enableZshIntegration = true;
    };

    programs.eza = {
      enable = true;
      enableZshIntegration = true;
    };

    programs.starship = {
      enable = true;
      enableZshIntegration = true;
      settings = {
        add_newline = true;
        command_timeout = 1000;
      };
    };

    programs.bat = {
      enable = true;
      config = {
        theme = "Nord";
      };
    };

    programs.lazygit = {
      enable = true;
      enableZshIntegration = true;
    };

    programs.zoxide = {
      enable = true;
      enableZshIntegration = true;
      options = [
        "--cmd z"
      ];
    };

    programs.zsh = {
      enable = true;
      package = pkgs.zsh;
      enableCompletion = true;
      autosuggestion.enable = true;
      syntaxHighlighting.enable = true;
      historySubstringSearch.enable = true;
      history.share = false;
      setOptions = [ "INC_APPEND_HISTORY" ];
      zsh-abbr.enable = true;
      plugins = [
        {
          name = "autosuggestions-abbreviations-strategy";
          src = pkgs.zsh-autosuggestions-abbreviations-strategy;
          file = "share/zsh/site-functions/zsh-autosuggestions-abbreviations-strategy.zsh";
          completions = [ "share/zsh/site-functions" ];
        }
      ];

      # Nix-managed plugin loading followed by your normal Zsh config.
      # source ${pkgs.zsh-abbr}/share/zsh/zsh-abbr/zsh-abbr.zsh
      initContent = ''
        ${builtins.readFile ./zsh/zshrc}
      '';
    };

    # Treat the zsh-abbr config as ephemeral
    # This means this file won't be managed by nix
    # Otherwise the file will be recreated and the old be backed up on every config
    # application, zsh-history-substring-search errors when a backup already exists.
    xdg.configFile."zsh-abbr/user-abbreviations".enable = false;

    programs.tmux = {
      enable = true;
      # tmux 3.7b painted over a popup's top row whenever the pane below
      # redrew, with the status line on top; 3.8 fixed it.
      package = tmux;
      shell = "${pkgs.zsh}/bin/zsh";
      prefix = "C-a";
      baseIndex = 1;
      keyMode = "vi";
      mouse = true;
      sensibleOnTop = true;

      # Declarative replacement for TPM.
      plugins = with pkgs.tmuxPlugins; [
        open
        vim-tmux-navigator
        tmux-fzf # prefix + F: fuzzy-manage sessions/windows/panes
      ];

      # CPU and battery must load after the status-line placeholders in
      # tmux.conf so they can interpolate those values.
      extraConfig = ''
        ${builtins.readFile ./tmux/tmux.conf}

        run-shell ${pkgs.tmuxPlugins.battery.rtp}
        run-shell ${pkgs.tmuxPlugins.cpu.rtp}
      '';
    };

    programs.neovim = {
      enable = true;
      defaultEditor = true;
      extraPackages = with pkgs; [
        tree-sitter
      ];
    };

    # Keep the native configuration writable: Neovim's vim.pack writes its
    # package lock file beside init.lua.
    xdg.configFile."nvim/init.lua".source = ./nvim/nvim.lua;

    # Window manager config. Linked to the repo checkout rather than copied
    # into the store, so Phoenix reloads on save without a rebuild.
    home.file.".phoenix.js".source =
      config.lib.file.mkOutOfStoreSymlink "${config.home.homeDirectory}/dotfiles/phoenix/phoenix.js";

    # Alacritty config
    xdg.configFile."alacritty/alacritty.toml".source = ./alacritty/alacritty.toml;
    # Daniel's Nord palette (~/Code/nord-alacritty; its README lists the
    # changes from official Nord), imported by alacritty.toml.
    xdg.configFile."alacritty/nord.toml".source = "${
      pkgs.fetchFromGitHub {
        owner = "dnjstrom";
        repo = "nord-alacritty";
        rev = "86a923d654aa5564e22260f8250af4a919d016a6";
        hash = "sha256-k6GCVCCP2F9fWkfeI7TyYmC2VCCUkHvr7yLi3CFiW9I=";
      }
    }/nord.toml";
    # Bell command used by alacritty.toml, built by flake.nix
    xdg.configFile."alacritty/play-alert-sound".source = "${
      inputs.self.packages.${pkgs.stdenv.hostPlatform.system}.play-alert-sound
    }/bin/play-alert-sound";

    # Helper used by tmux.conf's pane-border-format
    xdg.configFile."tmux/tmux-pane-border.sh" = {
      source = ./tmux/tmux-pane-border.sh;
      executable = true;
    };

    # Cmd+K's window picker, bound in tmux.conf
    xdg.configFile."tmux/tmux-window-picker".source = "${
      pkgs.writeShellApplication {
        name = "tmux-window-picker";
        runtimeInputs = [
          windowState
          pkgs.coreutils
          pkgs.fzf
          pkgs.gawk
          tmux
        ];
        text = builtins.readFile ./tmux/tmux-window-picker.sh;
      }
    }/bin/tmux-window-picker";

    # Helper used by tmux.conf's status-right, built by flake.nix
    xdg.configFile."tmux/tmux-claude-usage".source =
      inputs.self.packages.${pkgs.stdenv.hostPlatform.system}.tmux-claude-usage;
  };
}
