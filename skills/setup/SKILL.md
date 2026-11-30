---
name: setup
description: Sets up a machine for Adze, once: checks the tools (git, python3, gh, claude, orca), prepares `~/.adze/`, registers the projects, starts the monitor and the first-mate in their Orca terminals, and opens the dashboard. Every step is safe to rerun.
---

# setup

You prepare the director's machine, which has the Orca desktop app open. Every step can be rerun; none creates a thing twice. Report one line per step, done or failed with what to do.

1. **Tools.** Run `git --version`, `python3 --version`, `gh auth status`, `claude --version`, `orca status --json`. `python3` must be recent (standard library only); `gh` logged in with the `repo` scope (plus `user` for a personal account: `gh auth refresh -h github.com -s user`, which only the director can run); Orca reachable (if not, ask the director to open the app, never run `orca open`). Stop at the first failure that blocks the rest.
2. **State.** Create `~/.adze/` if missing, with `config.toml` (the machine's overrides: capacity, models, charters) and the database (`adze status` creates it).
3. **Projects.** Ask for each project a short alias and its home folder. Register it, then offer `init-project` to the ones without `.adze/config.toml`.
4. **Monitor.** Start `adze monitor` in its own Orca terminal. One only: check first that none runs.
5. **First-mate.** Start a `claude` session with the `first-mate` skill in its own Orca terminal, with the model `[agents.first-mate]` gives. One only.
6. **Dashboard.** Start `adze dashboard` (port from `[dashboard]`) and give the director the address.
7. **Check.** `adze workflows` validates the built-in workflows; `adze status` shows the machine. Report them.

Never start a second monitor or first-mate; never write outside `~/.adze/` and the registered projects' `.adze/`.
