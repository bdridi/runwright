# ADR 0011: a session is a tmux window on Runwright's own tmux server, found by a handle Runwright mints

Status: proposed (shaping `shape-req-f066`, leave Orca, 2026-12-21); revised the same day for the exit in one go;
accepted when its specs merge. Decisions 7 and 8 wait for their spikes.
Features: `sessions-in-tmux`, `cockpit-sidebar`.
Extends: ADR 0009 (the `Sessions` port).

## Context

Tried on tmux next-3.8 with throwaway servers (`tmux -L`), 2026-12-21: `new-window -d -P -F '#{window_id}' -c <cwd>
-e NAME=value <command>` returns the window id and sets the environment; `send-keys -l` then `send-keys Enter` types
a line; `respawn-pane -k` replaces what runs; `kill-window` on a gone window fails with `can't find window`;
`display-message -t @99` on an unknown id succeeds (it falls back to another target); a process that exits closes its
window; a window option `@runwright` is readable in formats. Window ids start again at `@0` on a new server.

The exit from Orca is made in one go, machine docked, no run live nor parked (ADR 0009, Context): tmux is the only
adapter of `Sessions`, there is no setting to choose, and no Orca terminal is taken over.

## Decisions

1. **Runwright's sessions live on a tmux server of their own**, socket `runwright` (`tmux -L runwright`): the
   director's own tmux sessions, their names and their `kill-server` never meet the factory's. `runwright attach`
   is how the director gets in. The director's `~/.tmux.conf` still applies (their keys); the options Runwright
   depends on are set per window (`automatic-rename off`, `allow-rename off`).
2. **Layout as the feature says**: a tmux session `runwright` for the machine's agents, one tmux session per
   project, one window per agent, the window name being the terminal title of today.
3. **A handle is a token Runwright mints, `tmux:<8 hex>`, written on the window as the option `@runwright`** right
   after the window is created, and found again by `list-windows -a -F '#{@runwright} #{window_id}'`. It is known
   before the window exists, so the session receives it in its environment; a new server has no window carrying
   it, so a handle of a dead server reads as not alive, although window ids start again. The window id only serves
   inside one call; the name is for the director, never for the code.
4. **Mapping of the port.**

   | Port | tmux |
   |---|---|
   | `open_terminal(title, command, cwd)` | `new-session -d` if the session is missing, else `new-window -d`, with `-n title -c cwd -e RUNWRIGHT_SESSION=<handle> -P -F '#{window_id}'`, then `set-option -w @runwright <handle>` |
   | `send_to_terminal` / `nudge_worker` | `send-keys -l <text>`, then `send-keys Enter` |
   | `terminal_alive` | the handle is in `list-windows -a -F '#{@runwright}'`; never by targeting a window id |
   | `restart_in_terminal` | `respawn-pane -k <command>` (no Ctrl-C then typing: the window would close) |
   | `close_terminal` / `stop_worker` | `kill-window`; a window already gone is not an error |
   | `start_worker` | a window running the agent's CLI, with `RUNWRIGHT_WORKER` in its environment |

   A worker's state is not asked from tmux: the run knows a worker by its report and its silence, as today.
5. **The session's own identity is `RUNWRIGHT_SESSION`**, set by the adapter that opens it; `runwright run` reads
   it where it reads `ORCA_TERMINAL_HANDLE` today (to note its terminal, and to close it only from inside it).
   `RUNWRIGHT_WORKER` is the only identity of a worker. `sessions-in-tmux` removes both Orca variables
   (`ORCA_TERMINAL_HANDLE`, `ORCA_DISPATCH_ID`) from the code: nothing reads them as a fallback.
6. **When the tmux server dies, every session dies with it** and nothing restarts by itself: the monitor is one of
   them. The state and the mail are on disk; the director runs `runwright setup`, which reopens the machine's
   sessions (no window carries the old handles, so they read as not alive), then resumes the runs.
7. **Pending its spike: how a worker's CLI is started unattended is not decided here.** Orca starts its workers
   through its own launcher, which answers the permission prompts; a plain `claude "<prompt>"` in a new worktree
   follows the director's Claude Code settings (permission mode, folder trust). The spike settles the command, the prompt's
   transport, the nudge typed into the CLI and how a worker is stopped; with ADR 0010, it also says whether a late
   answer is typed into the worker's session.
8. **Pending its spike: the cockpit is a view on a second server.** If the spike confirms it, `runwright cockpit`
   runs an outer tmux
   server (socket `runwright-cockpit`, no prefix, no status line, mouse on) with two panes: a nested client attached
   to Runwright's server, and the sidebar, which selects with `switch-client -c <the nested client's tty>`. Killing
   the outer server ends only that client (tried: the sessions stay). No pane of an agent is ever moved
   (`swap-pane`, `join-pane`): a closed cockpit could take it along.

9. **`sessions-in-tmux` deletes the Orca adapter whole** (`runwright/adapters/orca.py`,
   `tests/test_orca_adapter.py`, ADR 0009 decision 7), replaces `orca` by `tmux` in doctor's tools and drops
   `open_folder` from `setup`. A terminal handle left in the database by Orca (`agents.terminal`, `runs.terminal`)
   needs no code: no window carries it, so it reads as not alive and `runwright setup` opens the session anew.

## Consequences

- The `tmux` adapter is a few subprocess calls, tested with a fake runner like the Orca adapter's; it runs under
  Python 3.11.
- `doctor` checks `tmux` (and a minimum version, to be fixed by the plan), and no longer `orca`.
- A plain `tmux attach` does not show the factory: `runwright attach` does.
