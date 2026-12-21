# ADR 0011: a session is a tmux window on Runwright's own tmux server, found by a handle Runwright mints

Status: proposed (shaping `shape-req-f066`, leave Orca, 2026-12-21); revised the same day for the exit in one go;
accepted when its specs merge. Decision 7 rewritten after the worker spike; its permission mode is the director's,
still open; decision 8 rewritten after the cockpit spike.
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
   is how the director gets in. The director's `~/.tmux.conf` still applies (their keys). The server is Runwright's
   own, so the options it depends on are global and set once, when the adapter starts the server: it creates the
   machine's session `runwright` with a `keeper` window (`exec sleep 2147483647`: a server whose last window closes
   exits) and, in the same tmux invocation, sets `remain-on-exit on` (a session that ended keeps its last screen and
   its exit status until its window is closed), `detach-on-destroy off` (a client whose session ends moves to
   another one), `automatic-rename off` and `allow-rename off`. Every call to tmux strips `TMUX` and `TMUX_PANE`
   from its environment: Runwright is often called from inside another tmux.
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
   | `open_terminal(title, command, cwd, group)` | in the tmux session `group` (`runwright`, or the project's name): `new-session -d` if the session is missing, else `new-window -d`, with `-n title -c cwd -e RUNWRIGHT_SESSION=<handle> -P -F '#{window_id}'`, then `set-option -w @runwright <handle>` |
   | `send_to_terminal` / `nudge_worker` | `send-keys -l <text>`, then, about half a second later and in a second tmux invocation, `send-keys Enter` (in one invocation the Enter is sometimes swallowed); a session at work receives it at its next turn |
   | `terminal_alive` | `list-windows -a -F '#{@runwright} #{pane_dead}'` holds the handle with `pane_dead` 0; a dead pane, no window or no server is not alive; never by targeting a window id |
   | `restart_in_terminal` | `respawn-pane -k <command>` (no Ctrl-C then typing: the window would close) |
   | `close_terminal` / `stop_worker` | `kill-window`; a window already gone is not an error |
   | `start_worker` | a window running the agent's CLI (decision 7), with `RUNWRIGHT_WORKER` in its environment, in the tmux session of the run that starts it |
   | `attach(group)` | `attach-session -t =<group>` on the caller's terminal |

   A worker's state is not asked from tmux: the run knows a worker by its report and its silence, as today.
5. **The session's own identity is `RUNWRIGHT_SESSION`**, set by the adapter that opens it; `runwright run` reads
   it where it reads `ORCA_TERMINAL_HANDLE` today (to note its terminal, and to close it only from inside it).
   `RUNWRIGHT_WORKER` is the only identity of a worker. `sessions-in-tmux` removes both Orca variables
   (`ORCA_TERMINAL_HANDLE`, `ORCA_DISPATCH_ID`) from the code: nothing reads them as a fallback.
6. **When the tmux server dies, every session dies with it** and nothing restarts by itself: the monitor is one of
   them. The state and the mail are on disk; the director runs `runwright setup`, which reopens the machine's
   sessions (no window carries the old handles, so they read as not alive), then resumes the runs.
7. **A worker is `claude` started in its window with its prompt on standard input** (worker spike, Claude Code
   2.1.353, tmux next-3.8). The adapter writes the prompt in a file of mode 600 under `~/.runwright/sessions/` and
   runs `exec claude --model <model> --permission-mode <mode> < '<file>'`: the prompt arrives byte for byte
   whatever its size (an argument is refused by tmux from 16 000 bytes and shows in `ps`), the session stays
   interactive, so a nudge can be typed later, and the pane's process is `claude` itself. The worker's id is its
   handle: `RUNWRIGHT_WORKER` and `RUNWRIGHT_SESSION` carry it. A worker is stopped by `kill-window`, which takes
   its children with it; never by a signal to `claude`, which orphans them. A worker is known done by its
   `runwright report` only: an idle session is alive. Another CLI than `claude` is refused until it is tried.
   - **Open, the director's: the permission mode.** `bypassPermissions` is the only mode seen to run unattended
     (`acceptEdits` stops on the first shell command). Recommended: a setting, `[workers] permission_mode`, default
     `bypassPermissions`, read by `cli.wire`; nothing technical then restrains a worker, only its core, its
     worktree, the gates and the review.
   - **A repository Claude does not trust yet** stops the session on a dialog whatever the mode. Decided by the
     director (2026-12-21): Runwright grants the trust itself before it starts a session in a folder, as Orca did
     (`projects[<path>].hasTrustDialogAccepted` in Claude's own `~/.claude.json`, for the folder, its real path and
     its main repository; a small module of its own, `runwright/claude_trust.py`; it re-reads the file under its
     lock, writes aside and renames, and a failure never blocks the start), and, as a safety net, reads the pane a
     few seconds after a worker starts and fails the start with the fix when the dialog is there. The risk is
     accepted and stated: that file is Claude Code's, written by every running session, and its format is no
     public contract; Runwright writes it only when a key is missing, once per repository.
   - A late answer is not typed into the worker's session: ADR 0010, decision 4.
8. **The cockpit is a view on a second server** (cockpit spike, two rounds, through a fake terminal that injects
   real key and mouse bytes). `runwright cockpit` runs an outer tmux server (socket `runwright-cockpit`, its own
   empty configuration, no prefix, no status line, mouse on) with two panes: on the left the sidebar, 28 columns
   kept by a `window-resized` hook; on the right a nested client attached to Runwright's server, in a loop that
   attaches again when the director detaches by reflex. The sidebar is a curses program of Runwright; it lists the
   windows that carry a handle, shows one with `switch-client -c <the nested client's tty>`, then gives the focus
   back to the right pane, and reads what is shown with `list-clients -f` (`display-message -c` does not say it).
   It asks the terminal for mouse moves itself (mode 1003) to light the line under the mouse. Killing the outer
   server ends only that client. No pane of an agent is ever moved (`swap-pane`, `join-pane`): a closed cockpit
   could take it along. No pointer shape (tmux drops it, Apple's Terminal does not know it). Not yet seen in a real
   Terminal.app window: the plan ends on the director's check list.
9. **`sessions-in-tmux` deletes the Orca adapter whole** (`runwright/adapters/orca.py`,
   `tests/test_orca_adapter.py`, ADR 0009 decision 7), replaces `orca` by `tmux` in doctor's tools and drops
   `open_folder` from `setup`. A terminal handle left in the database by Orca (`agents.terminal`, `runs.terminal`)
   needs no code: no window carries it, so it reads as not alive and `runwright setup` opens the session anew.

## Consequences

- The `tmux` adapter is a few subprocess calls, tested with a fake runner like the Orca adapter's; it runs under
  Python 3.11.
- `doctor` checks `tmux` with `tmux -V` (tmux has no `--version`), 3.2 at least (`new-session -e`,
  `list-clients -f`; only next-3.8 was tried), and no longer `orca`.
- A plain `tmux attach` does not show the factory: `runwright attach` does.
