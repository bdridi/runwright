---
name: setup
description: Sets up a machine for Runwright, once: checks the tools (git, python3, gh, claude, tmux), runs `runwright setup` (`~/.runwright/`, the `runwright` launcher in `~/.local/bin`, the first-mate, monitor and dashboard sessions in tmux), registers the projects, and gives the dashboard's address. Every step is safe to rerun.
usage: '/runwright:setup'
examples:
  - '/runwright:setup'
---

# setup

You prepare the director's machine. Every step can be rerun; none creates a thing twice. Report one line per step, done or failed with what to do.

1. **Tools.** Run `git --version`, `python3 --version`, `gh auth status`, `claude --version`, `tmux -V`. `python3` 3.15 or later (standard library only); `gh` logged in with the `repo` scope (plus `user` for a personal account: `gh auth refresh -h github.com -s user`, which only the director can run); `tmux` 3.8 or later (macOS: `brew install tmux`; Linux: a distribution may be behind, then the director builds it from https://github.com/tmux/tmux/releases). Stop at the first failure that blocks the rest.
2. **Machine.** Run `command -v runwright`. On a first install it is not on the `PATH` yet: run the plugin's own copy, `python3 "${CLAUDE_PLUGIN_ROOT}/bin/runwright" setup` (Claude Code replaces `${CLAUDE_PLUGIN_ROOT}` with the installed plugin's folder; it is also two folders above this skill's base directory). Otherwise run `runwright setup`. It creates `~/.runwright/` and, only if it is missing, `~/.runwright/config.toml` with every setting commented out (an existing file is left untouched), installs the launcher `~/.local/bin/runwright` (it always runs the newest plugin version Claude Code installed), opens the first-mate, the monitor and the dashboard in `~/.runwright/`, three tmux windows of the session `machine` (they serve every project, never one), unless they are already alive, and registers them. Tell the director to attach with `runwright attach` in their own terminal, and to answer Claude's question there right away if the first-mate shows one (« Trust this folder? »: « No, exit » is selected, choose Yes): until then nothing wakes the first-mate. Tell them too that workers start with `--permission-mode bypassPermissions` (the setting `[workers] permission_mode`): their commands are not asked about; what holds a worker is its worktree, its role, the gates and the review. Claude Code asks to accept that mode, which an unattended worker cannot do: the director sets `"skipDangerousModePermissionPrompt": true` in `~/.claude/settings.json` themselves, before the first launch; never write that file yourself. It is safe to rerun and prints what it created and what already existed. If it warns that `~/.local/bin` is not in the `PATH`, give the director the line to add to their shell profile and stop there: the monitor and the dashboard could not start, and the first-mate started without the `runwright` command. Once the line is added, they open a new terminal, end the first-mate in `runwright attach` (`/exit`, or « No, exit » if it shows its question) and leave (`Ctrl-b` then `d`), start Claude Code again from that terminal and rerun `/runwright:setup`, which reopens what is dead. If it says an existing `~/.local/bin/runwright` is not runwright's launcher, stop and ask the director: never delete it yourself. Never open these windows by hand.
3. **Projects.** Ask for each project a short alias and its home folder. Register it in the machine's registry, `~/.runwright/config.toml`, one table per project (`project` = the GitHub repo that carries its issues, the `project` of its `.runwright/config.toml`):
   ```toml
   [projects.orchard]
   project = "acme/orchard-specs"
   path = "/path/to/orchard-specs"
   ```
   The monitor watches the registered projects, and every `runwright ... --project <p>` finds the project's folder there. For a project that already has its `.runwright/config.toml`, run `runwright trust --project <alias>` in the background: each agent tool asks once whether it trusts the project's repositories; tell the director to answer with `runwright attach <alias>` in their own terminal, and report its lines. Offer `init-project`, which does it too, to the ones without a config.
4. **Dashboard.** It runs in its own tmux window (`runwright setup` opened it): give the director the address, `http://127.0.0.1:<port>` (port from `[dashboard]`, 7800 by default). Never start a second one.
5. **Check.** `runwright workflows` validates the built-in workflows; `runwright status` shows the machine. Report them, with the lines `runwright setup` printed.

Never start a second monitor, dashboard or first-mate (`runwright setup` already refuses to); to move to a new version, use `/runwright:upgrade`, not this skill; never write outside `~/.runwright/` and the registered projects' `.runwright/`.
