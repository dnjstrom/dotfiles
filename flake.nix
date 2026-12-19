{
  description = "A flake template for nix-darwin and Determinate Nix";

  inputs = {
    nixpkgs.url = "https://flakehub.com/f/NixOS/nixpkgs/0";

    # Rolling nixpkgs-unstable; FlakeHub publishes it as the 0.1.x series,
    # while the release branches are 0.<yymm>.x (so plain "0" above resolves
    # to the newest release, not unstable).
    nixpkgs-unstable.url = "https://flakehub.com/f/NixOS/nixpkgs/0.1";

    nix-darwin = {
      url = "https://flakehub.com/f/nix-darwin/nix-darwin/0";
      inputs.nixpkgs.follows = "nixpkgs";
    };

    determinate = {
      url = "https://flakehub.com/f/DeterminateSystems/determinate/3";
      inputs.nixpkgs.follows = "nixpkgs";
    };

    home-manager = {
      url = "github:nix-community/home-manager/release-26.05";
      inputs.nixpkgs.follows = "nixpkgs";
    };
  };

  outputs =
    { self, ... }@inputs:
    let
      username = "daniel";
      system = "aarch64-darwin";
    in
    {
      darwinConfigurations."${username}-${system}" = inputs.nix-darwin.lib.darwinSystem {
        inherit system;

        # Lets configuration.nix reach other inputs (e.g. nixpkgs-unstable).
        specialArgs = { inherit inputs; };

        modules = [
          inputs.determinate.darwinModules.default
          self.darwinModules.base
          self.darwinModules.determinateNixConfig

          # Makes home-manager.users.<name> available.
          inputs.home-manager.darwinModules.home-manager
          {
            # Home Manager uses the nixpkgs instance from nix-darwin.
            home-manager.useGlobalPkgs = true;
            home-manager.useUserPackages = true;

            # Optional, but helpful if activation encounters an existing
            # unmanaged dotfile it must replace.
            home-manager.backupFileExtension = "hm-backup";

            # Only necessary later if user modules need flake inputs.
            home-manager.extraSpecialArgs = { inherit inputs; };
          }

          ./configuration.nix
        ];
      };

      darwinModules = {
        base =
          { ... }:
          {
            system.stateVersion = 1;
            system.primaryUser = username;

            users.users.${username} = {
              name = username;
              home = "/Users/${username}";
            };
          };

        determinateNixConfig =
          { ... }:
          {
            determinateNix = {
              enable = true;
              customSettings = {
                eval-cores = 0;
                extra-experimental-features = [
                  "build-time-fetch-tree"
                ];
              };
            };
          };
      };

      devShells.${system}.default =
        let
          pkgs = import inputs.nixpkgs { inherit system; };
        in
        pkgs.mkShellNoCC {
          packages = with pkgs; [
            (writeShellApplication {
              name = "apply-nix-darwin-configuration";
              runtimeInputs = [
                inputs.nix-darwin.packages.${system}.darwin-rebuild
              ];
              text = ''
                		flakeRoot="/Users/daniel/dotfiles"

                		echo "> Applying nix-darwin configuration..."
                		sudo darwin-rebuild switch --flake "$flakeRoot#${username}-${system}"
                		echo "> darwin-rebuild switch was successful ✅";
              '';
            })

            self.formatter.${system}
          ];
        };

      packages.${system} =
        let
          pkgs = inputs.nixpkgs.legacyPackages.${system};
        in
        {
          # tmux status-right segment, deployed by configuration.nix. The
          # writer pins Python and lints the script with flake8 at build time.
          tmux-claude-usage = pkgs.writers.writePython3 "tmux-claude-usage" { } (
            builtins.readFile ./tmux/tmux_claude_usage.py
          );

          # Claude Code PreToolUse hook refusing pkill/pgrep calls that BSD
          # would misread, wired up by configuration.nix.
          claude-pkill-guard = pkgs.writers.writePython3 "claude-pkill-guard" { } (
            builtins.readFile ./claude/pkill_guard.py
          );

          # Records tmux windows and their Claude sessions every minute for
          # the supervisor to restore after a restart, run by the
          # session-snapshot launchd agent in configuration.nix.
          session-snapshot = pkgs.writers.writePython3Bin "session-snapshot" { } (
            builtins.readFile ./claude/session_snapshot.py
          );

          # Each Claude window's attention state, for the Claude Code hooks,
          # the set-state command, the Cmd+K picker and the
          # claude-window-state launchd agent in configuration.nix.
          claude-window-state = pkgs.writers.writePython3Bin "claude-window-state" { } (
            builtins.readFile ./claude/window_state.py
          );

          # The `ha` command: Home Assistant's REST and websocket API with
          # the token from the Keychain, in home.packages.
          ha = pkgs.writers.writePython3Bin "ha" { libraries = [ pkgs.python3Packages.websockets ]; } (
            builtins.readFile ./homeassistant/ha.py
          );

          # Alacritty's bell command, deployed by configuration.nix.
          play-alert-sound = pkgs.runCommandCC "play-alert-sound" { } ''
            mkdir -p $out/bin
            $CC -Wall -Werror -o $out/bin/play-alert-sound ${./alacritty/play-alert-sound.c} \
              -framework AudioToolbox -framework CoreFoundation
          '';
        };

      checks.${system} =
        let
          pkgs = inputs.nixpkgs.legacyPackages.${system};
        in
        {
          tmux-claude-usage =
            let
              # tzdata for the DST test, as the build sandbox may lack the
              # system's zoneinfo.
              python = pkgs.python3.withPackages (ps: [ ps.tzdata ]);
            in
            pkgs.runCommand "tmux-claude-usage-test" { nativeBuildInputs = [ python ]; } ''
              cp ${./tmux/tmux_claude_usage.py} tmux_claude_usage.py
              cp ${./tmux/tmux_claude_usage_test.py} tmux_claude_usage_test.py
              python -m unittest -v tmux_claude_usage_test
              # The deployed build runs, printing nothing without a cache.
              [ -z "$(XDG_CACHE_HOME=$TMPDIR ${self.packages.${system}.tmux-claude-usage})" ]
              touch $out
            '';

          claude-pkill-guard =
            pkgs.runCommand "claude-pkill-guard-test" { nativeBuildInputs = [ pkgs.python3 ]; }
              ''
                cp ${./claude/pkill_guard.py} pkill_guard.py
                cp ${./claude/pkill_guard_test.py} pkill_guard_test.py
                python -m unittest -v pkill_guard_test
                # The deployed build denies the incident's command.
                echo '{"tool_input": {"command": "pkill -f a -u 501"}}' \
                  | ${self.packages.${system}.claude-pkill-guard} | grep -q '"deny"'
                touch $out
              '';

          session-snapshot =
            pkgs.runCommand "session-snapshot-test" { nativeBuildInputs = [ pkgs.python3 ]; }
              ''
                cp ${./claude/session_snapshot.py} session_snapshot.py
                cp ${./claude/session_snapshot_test.py} session_snapshot_test.py
                python -m unittest -v session_snapshot_test
                touch $out
              '';

          claude-window-state =
            pkgs.runCommand "claude-window-state-test" { nativeBuildInputs = [ pkgs.python3 ]; }
              ''
                cp ${./claude/window_state.py} window_state.py
                cp ${./claude/window_state_test.py} window_state_test.py
                python -m unittest -v window_state_test
                # The deployed build runs and prints its usage.
                usage=$(${self.packages.${system}.claude-window-state}/bin/claude-window-state 2>&1 || true)
                grep -q 'claude-window-state hook' <<<"$usage"
                touch $out
              '';
        };

      formatter.${system} = inputs.nixpkgs.legacyPackages.${system}.nixfmt;
    };
}
