# ADR 0011: a session is a tmux window on Runwright's own tmux server, found by a handle Runwright mints

Status: proposed (shaping `shape-req-f066`, leave Orca, 2026-12-21); revised the same day for the exit in one go;
accepted when its specs merge. Decision 7 rewritten after the worker spike; its permission mode is the director's,
still open; decision 8 rewritten after the cockpit spike, then renamed: the tmux view is the bridge (director, 2026-12-21; « cockpit » is kept for the web dashboard, later).
Features: `sessions-in-tmux`, `bridge-sidebar`, `bridge-session-identity`, `bridge-opens-in-the-directors-terminal`.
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

   **Amended 2026-12-22 (review of #256): the handle is on the window and on the agent's own pane.** A tmux command
   aimed at a window goes to its *active* pane: after the director's `prefix %`, a wake-up was typed into their shell.
   The adapter also writes the handle on the pane, as the pane option `@runwright_agent`, in the same `set-option`
   invocation; it finds an agent with `list-panes -a -F '#{@runwright_agent} #{pane_dead} #{pane_id}'` and types,
   watches, reads, restarts and closes that pane only. The two options have two names because a pane reads the options
   of its window: under one name, the director's pane would carry the handle too. `@runwright` stays on the window,
   with `@runwright_cli` and `@runwright_model`, for who lists the windows (the bridge, decision 8). The pane also gets
   `synchronize-panes off`: a line typed to the agent is never copied to its neighbours. Closing an agent removes
   `@runwright` from the window and kills its pane: the window goes with it, unless the director opened something
   beside it, which stays. An agent's pane the director closed by hand reads as not alive, although the window still
   carries `@runwright` until they close it.
4. **Mapping of the port.**

   | Port | tmux |
   |---|---|
   | `open_terminal(title, command, cwd, group)` | in the tmux session `group` (`machine`, or the project's name): `new-session -d` if the session is missing, else `new-window -d`, with `-n title -c cwd -e RUNWRIGHT_SESSION=<handle> -P -F '#{pane_id}'`, then, in one invocation, `set-option -w @runwright <handle>`, `set-option -p @runwright_agent <handle>` and `set-option -p synchronize-panes off` (amended 2026-12-22, decision 3) |
   | `send_to_terminal` / `nudge_worker` | (amended 2026-12-22: each time after `copy-mode -q`, in the same invocation, which leaves any mode the pane is in: tmux keeps the keys of a pane left scrolled up for its own bindings) `send-keys -l <text>`, then, about half a second later and in a second tmux invocation, `send-keys Enter` (in one invocation the Enter is sometimes swallowed); a session at work receives it at its next turn |
   | `terminal_alive` | `list-panes -a -F '#{@runwright_agent} #{pane_dead}'` holds the handle with `pane_dead` 0 (amended 2026-12-22, decision 3); a dead pane, no pane or no server is not alive; never by targeting an id |
   | `restart_in_terminal` | `respawn-pane -k <command>` (no Ctrl-C then typing: the window would close) |
   | `close_terminal` / `stop_worker` | `kill-pane` of the agent's pane (amended 2026-12-22, decision 3; `kill-window` before); a pane already gone is not an error |
   | `start_worker` | a window running the agent's CLI (decision 7), with `RUNWRIGHT_WORKER` in its environment, in the tmux session of the run that starts it |
   | `attach(group)` | `attach-session -t =<group>` on the caller's terminal |

   Amended 2026-12-22: every call but `attach` is given up after 10 seconds and refused (`SessionsUnavailable`), so a
   tmux that waits never blocks the monitor, which says it and tries again at its next round. A nudge that cannot be
   typed is said in the run's window and raises nothing: the worker's silence goes on, up to `worker.dead`.

   Amended 2026-12-22: a line is never typed into a session that waits on a question of its CLI's start (« Trust this
   folder? », the bypass mode's warning) nor into one that has shown nothing yet: « No, exit » is selected, and the Enter,
   even typed before the dialog shows, chooses it (seen with Claude Code 2.1.355). The screen of the agent's pane is
   read before the text and again before the Enter. The dialog is told from a conversation that quotes it by its choices
   being the last thing shown, with no input box under them. The refusal names the question and `runwright attach`; the
   monitor tries again at its next round.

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
   - **A repository an agent tool does not trust yet** stops the session on a dialog whatever the mode. Decided
     by the director (2026-12-21, replacing the decision of the same day to write the trust as Orca did):
     **Runwright never writes the trust into an agent tool's own files.**
     1. The trust is given once per repository and per tool, by the tool itself, at an attended moment:
        `runwright trust --project <p>`, which the `init-project` skill runs, opens each agent CLI the project's
        roles use (`Role.cli`) once, in a session at the root of each of the project's repositories; the director
        answers the tool's question there, then the session is closed. Claude records the trust on the main
        repository and its worktrees inherit it (seen by the spike on a scratch repository).
     2. Runwright only **reads**, for the tools it knows: a module of its own, `runwright/tool_trust.py`, answers
        `trusted`, `untrusted` or `unknown`, and the `Sessions` port carries the question (`trusts(cli, folder)`).
        Claude Code: `projects[<path>].hasTrustDialogAccepted` in `~/.claude.json`, for the folder, its real path
        and its main repository's root. A file that is missing, unreadable or of another shape, a set
        `CLAUDE_CONFIG_DIR` (where it moves the file is not established) and any other tool answer `unknown`,
        never a failure. `runwright doctor` reports an untrusted repository with its fix; `launch` and `resume`
        refuse before any worktree, naming the fix. Codex is not read yet; for later, its record is
        `[projects."<path>"] trust_level = "trusted"` in `~/.codex/config.toml` (read in Orca's bundle).
     3. Safety net, whatever the tool: a few seconds after a worker starts, the adapter reads its pane; a session
        that waits on a known question is closed and the run escalates `worker.blocked`, naming the question and
        the fix (three more lines in the engine: 498).
   - A late answer is not typed into the worker's session: ADR 0010, decision 4.
8. **The bridge is a view on a second server** (the spike of the view then called the cockpit, four rounds, through a
   fake terminal that injects real key and mouse bytes, the last round also seen in the director's Terminal.app 2.14).
   `runwright bridge` runs an outer tmux server (socket `runwright-bridge`, session `bridge`, its own empty
   configuration, no prefix, no status line, mouse on) with two panes: on the left the sidebar, of a fixed width kept
   by a `window-resized` hook; on the right a nested client attached to Runwright's server, in a loop that attaches
   again when the director detaches by reflex. The sidebar is a curses program of Runwright; it lists the windows that
   carry a handle, shows one with `switch-client -c <the nested client's tty>`, then gives the focus back to the right
   pane, and reads what is shown with `list-clients -f` (`display-message -c` does not say it). It asks the terminal
   for the mouse itself (modes 1000, 1003, 1006) and reads the SGR reports by hand, curses' mouse being unable to tell
   a wheel-down from a move. What it shows of a session that tmux does not know (its agent tool, its model) is written
   on the window as user options by the adapter that opens it (`@runwright_cli`, `@runwright_model`, beside
   `@runwright`). Killing the outer server ends only that client. No pane of an agent is ever moved (`swap-pane`,
   `join-pane`): a closed bridge could take it along. No pointer shape (tmux drops it, Apple's Terminal does not
   honour it).

   Amended 2026-12-22 (building and review of #258), after tries on tmux next-3.8, 3.4 and 3.2a:
   - The width is kept by a `window-layout-changed` hook, and the bridge's own client is found in Python among all of
     `list-clients`: tmux 3.2 has neither the `window-resized` hook nor `list-clients -f`.
   - A session is shown by a new client, not by `switch-client`: `copy-mode -q -t <the agent's pane>`, then `detach-client
     -t <the nested client's tty> -E 'exec tmux -L runwright attach-session -t <the agent's pane>'`, in one invocation. A
     question or a menu tmux had open in the nested client (`kill-window? (y/n)`) survives `switch-client`, and the next
     word typed would answer it; it ends with its client. No key is sent to close it: an Escape could reach an agent.
   - The outer server keeps none of tmux's root bindings (`unbind-key -a -T root`), which would leave the keyboard in the
     sidebar after a double, middle or right click, and offer menus that close or swap the panes. It binds F12,
     the drag that copies, and the three buttons: a press on either pane first gives the keyboard to the right pane, then
     reaches the pane under the mouse. The sidebar takes the keyboard by F12 only.
   - Option+Enter is not translated into Shift+Enter (director, 2026-12-22): the agent receives it as it is (`\x1b\r`), as
     through `runwright attach`. Translated, it arrived as an Enter on tmux next-3.8, which sends the message half
     written, and as the text `S-Enter` on 3.4 and 3.2a.
   - The sidebar's pane carries the option `@bridge_sidebar`: `runwright bridge` opens again the pane that ended.
   - The outer server starts at the size of the director's terminal: tmux next-3.8 forgets a resize still pending when a
     program enters the alternate screen, and the sidebar would draw for the former size.

   Amended 2026-12-23 (building and review of #268), after tries on tmux next-3.8 and 3.8a:
   - The sidebar writes its rows itself, with escape sequences; curses only reads the keys and the size of the pane. curses
     and tmux disagree on the width of 2,178 of the 57,959 characters tried, common emojis among them (✅ ❌ ⚡ ⭐: two cells
     for tmux, one for curses): one of them in the title of an issue shifted the rest of its row, the frame with it.
     `runwright/cells.py` counts as tmux does, but for 15 of these characters. The right edge is therefore written at its
     own column, and a row never wraps: a sign drawn wider than expected is cut and moves nothing.
   - Since nothing stands any more between a name and the terminal, the sidebar removes from the names, the projects and
     the models what a terminal obeys instead of drawing it: control characters, line and paragraph separators, marks that
     reverse the text; the joiner of emojis stays. A model comes from a project's configuration: `ESC [2J` would wipe the
     list, `ESC ]52` write the director's clipboard. In the listing asked of tmux, all but plain ASCII in the agent tool
     and the model is a `_`.
   - The outer server also has `alternate-screen off`, with `history-limit 0`: the starting size alone is not enough. tmux
     tells a pane its resizes 250 ms apart and drops those that wait when a program enters the alternate screen; each
     session shown is a new client, which enters it. A session shown just after the terminal was resized stayed drawn for
     the former size. Without the alternate screen nothing is dropped; without a history, what scrolls does not pile up.
9. **`sessions-in-tmux` deletes the Orca adapter whole** (`runwright/adapters/orca.py`,
   `tests/test_orca_adapter.py`, ADR 0009 decision 7), replaces `orca` by `tmux` in doctor's tools and drops
   `open_folder` from `setup`. A terminal handle left in the database by Orca (`agents.terminal`, `runs.terminal`)
   needs no code: no window carries it, so it reads as not alive and `runwright setup` opens the session anew.

## Consequences

- The `tmux` adapter is a few subprocess calls, tested with a fake runner like the Orca adapter's; it runs under
  Python 3.11.
- `doctor` checks `tmux` with `tmux -V` (tmux has no `--version`), 3.2 at least (`new-session -e`,
  `list-clients -f`; 3.2a, 3.4 and next-3.8 were tried, 2026-12-22), and no longer `orca`.
  Amended 2026-12-22 (director): 3.8 at least, the latest stable being 3.8a. On tmux 3.2a, built with ncurses 6.5, a drag
  or a double click that copies kills the server, and every agent with it, bridge or not: ncurses refuses to expand the
  clipboard sequence and tmux reads the empty answer. tmux corrected it in 3.4. The bridge and the adapter are tested on
  3.8a and on next-3.8, the director's build; 3.2a and 3.4 were tried before, no other version. What the code does for an
  older tmux (the hook and the filter of decision 8) stays: it works on 3.8 too.
- A plain `tmux attach` does not show the factory: `runwright attach` does.
