# Workspace

Set up where the work happens, using the primer to decide which repos it
touches. For dema repos (cloned in `~/Dema.ai/repositories`), a `dex`
stack is the preferred way to start; see the `dex` skill for its commands
and rules, and run it inside `~/Dema.ai`'s environment as the global
instructions describe. Stacks live in `~/Dema.ai/workspaces/<stack>`.

- Reuse the stack or branch step 1 found for this ticket instead of
  making a second one.
- Otherwise run `dex new <TICKET-ID> <repo…> -d`, naming every repo
  the primer says the change touches, including repos dex doesn't run
  (they get a worktree too). It puts each worktree on the issue's Linear
  branch. Without a Linear ticket (only if Daniel declined one), use a
  short kebab-case name instead of the ID. `-d` returns once the worktrees
  exist, so planning can continue while the stack installs.
- Move the session there. If it already runs in the stack's folder
  (`dex path <stack>`) or one of its checkouts, nothing to do.
  Otherwise switch into the main repo's worktree with `EnterWorktree`
  (`path: <stack folder>/<repo>`). If that's rejected (it only accepts
  worktrees of a repo under the launch directory), work in the stack
  with absolute paths and `git -C`, and tell the user that
  `dex cd <stack>` followed by `claude` gives a session with the whole
  stack as its cwd.
- Never edit a primary clone in `~/Dema.ai/repositories` directly.
- For work outside dema's repos, or if `dex` isn't available, say so
  and use the current checkout on a new branch, named after the issue's
  Linear branch name, from an up-to-date default branch.
- Report the stack name, its folder, and each repo's branch, and record
  them in the plan file's state section.
