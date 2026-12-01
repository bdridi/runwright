---
name: setup
description: Sets up a machine for Adze, once: checks the tools (git, python3, gh, claude, orca), runs `adze setup` (`~/.adze/`, the first-mate's mailbox, the first-mate and monitor terminals), registers the projects, and opens the dashboard. Every step is safe to rerun.
---

# setup

You prepare the director's machine, which has the Orca desktop app open. Every step can be rerun; none creates a thing twice. Report one line per step, done or failed with what to do.

1. **Tools.** Run `git --version`, `python3 --version`, `gh auth status`, `claude --version`, `orca status --json`. `python3` must be recent (standard library only); `gh` logged in with the `repo` scope (plus `user` for a personal account: `gh auth refresh -h github.com -s user`, which only the director can run); Orca reachable (if not, ask the director to open the app, never run `orca open`). Stop at the first failure that blocks the rest.
2. **Machine.** Run `adze setup`: it creates `~/.adze/`, opens the first-mate's mailbox, opens the first-mate's and the monitor's Orca terminals in `~/.adze/` (they serve every project, never one) unless they are already alive, and registers them. It is safe to rerun and prints what it created and what already existed. Never open these boxes or terminals by hand.
3. **Projects.** Ask for each project a short alias and its home folder. Register it in the machine's registry, `~/.adze/config.toml`, one table per project (`project` = the GitHub repo that carries its issues, the `project` of its `.adze/config.toml`):
   ```toml
   [projects.flownest]
   project = "FlowNestFR/flownest-specs"
   path = "/path/to/flownest-specs"
   ```
   The monitor watches the registered projects, and every `adze ... --project <p>` finds the project's folder there. Then offer `init-project` to the ones without `.adze/config.toml`.
4. **Dashboard.** Start `adze dashboard` (port from `[dashboard]`) and give the director the address.
5. **Check.** `adze workflows` validates the built-in workflows; `adze status` shows the machine. Report them, with the lines `adze setup` printed.

Never start a second monitor or first-mate (`adze setup` already refuses to); never write outside `~/.adze/` and the registered projects' `.adze/`.
