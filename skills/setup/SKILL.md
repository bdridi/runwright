---
name: setup
description: Sets up a machine for Runwright, once: checks the tools (git, python3, gh, claude, orca), runs `runwright setup` (`~/.runwright/`, the `runwright` launcher in `~/.local/bin`, the first-mate's mailbox, the first-mate, monitor and dashboard terminals), registers the projects, and gives the dashboard's address. Every step is safe to rerun.
usage: '/runwright:setup'
examples:
  - '/runwright:setup'
---

# setup

You prepare the director's machine, which has the Orca desktop app open. Every step can be rerun; none creates a thing twice. Report one line per step, done or failed with what to do.

1. **Tools.** Run `git --version`, `python3 --version`, `gh auth status`, `claude --version`, `orca status --json`. `python3` must be recent (standard library only); `gh` logged in with the `repo` scope (plus `user` for a personal account: `gh auth refresh -h github.com -s user`, which only the director can run); Orca reachable (if not, ask the director to open the app, never run `orca open`). Stop at the first failure that blocks the rest.
2. **Machine.** Run `command -v runwright`. On a first install it is not on the `PATH` yet: run the plugin's own copy, `python3 "${CLAUDE_PLUGIN_ROOT}/bin/runwright" setup` (Claude Code replaces `${CLAUDE_PLUGIN_ROOT}` with the installed plugin's folder; it is also two folders above this skill's base directory). Otherwise run `runwright setup`. It creates `~/.runwright/` and, only if it is missing, `~/.runwright/config.toml` with every setting commented out (an existing file is left untouched), installs the launcher `~/.local/bin/runwright` (it always runs the newest plugin version Claude Code installed), opens the first-mate's mailbox, opens the first-mate's, the monitor's and the dashboard's Orca terminals in `~/.runwright/` (they serve every project, never one) unless they are already alive, and registers them. It is safe to rerun and prints what it created and what already existed. If it warns that `~/.local/bin` is not in the `PATH`, give the director the line to add to their shell profile. If it says an existing `~/.local/bin/runwright` is not runwright's launcher, stop and ask the director: never delete it yourself. Never open these boxes or terminals by hand.
3. **Projects.** Ask for each project a short alias and its home folder. Register it in the machine's registry, `~/.runwright/config.toml`, one table per project (`project` = the GitHub repo that carries its issues, the `project` of its `.runwright/config.toml`):
   ```toml
   [projects.flownest]
   project = "FlowNestFR/flownest-specs"
   path = "/path/to/flownest-specs"
   ```
   The monitor watches the registered projects, and every `runwright ... --project <p>` finds the project's folder there. Then offer `init-project` to the ones without `.runwright/config.toml`.
4. **Dashboard.** It runs in its own terminal (`runwright setup` opened it): give the director the address, `http://127.0.0.1:<port>` (port from `[dashboard]`, 7800 by default). Never start a second one.
5. **Check.** `runwright workflows` validates the built-in workflows; `runwright status` shows the machine. Report them, with the lines `runwright setup` printed.

Never start a second monitor, dashboard or first-mate (`runwright setup` already refuses to); to move to a new version, use `/runwright:upgrade`, not this skill; never write outside `~/.runwright/` and the registered projects' `.runwright/`.
