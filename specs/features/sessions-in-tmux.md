# Sessions in tmux: the agents' terminals no longer depend on Orca

Source: the director, interactive shaping of 2026-12-21 (`shape-req-f066`): leave Orca, whose updates broke the
factory (#250).

## Problem

Every agent (the first-mate, the captains, the runs and their workers, the monitor, the dashboard) runs in an Orca
terminal. An Orca restart invalidates the terminals Runwright remembers: agents can no longer be woken, nudged or
closed, and the director cannot upgrade Orca without risking the factory. Orca is also a desktop application: it
does not fit the hosted runner of the vision.

## Proposal

Runwright opens each agent in a tmux window and needs Orca for nothing. The factory has its own tmux server:
the director's own tmux sessions never meet it, and a plain `tmux attach` does not show it.

- one tmux session per project, named after the project, with one window per agent of that project (a run, each of
  its workers, a captain), titled as today's terminals;
- one tmux session `machine` for the machine's agents: first-mate, monitor, dashboard (never `runwright`: a project
  of that name exists).

The director sees and talks to an agent by attaching from any terminal application: `runwright attach [<project>]`
(the `machine` session without argument). tmux's own tree (`prefix s`) already lists the sessions by project.
Closing the terminal application stops nothing.

## Criteria

**C1: the machine runs without Orca.**
Given the Orca application closed, when the director runs
`runwright setup`, then the first-mate, the monitor and the dashboard run in the tmux session `machine`, and
`runwright doctor` checks `tmux` and no longer `orca`. Without tmux installed, setup and doctor say so and name
the fix.

**C2: a run and its workers are windows of their project.**
Given project `orchard`, when `runwright launch build --project orchard --issue 12` starts, then the tmux session
`orchard` holds a window for the run and one per worker it starts; a finished run's windows are closed, as its
terminals are today.

**C3: the director attaches and nothing dies when they leave.**
Given a live run, when the director runs `runwright attach orchard`, then they see the session's windows and can
type in a worker's; when they close their terminal application, the run goes on, and a second `runwright attach`
shows it again.

**C4: agents are woken, nudged and restarted as today.**
Given a first-mate idle in tmux, when an escalation reaches its mailbox, then the monitor wakes it; a silent worker
is nudged; `runwright upgrade` restarts the monitor and the dashboard in their windows.

**C5: a repository is trusted once, by the agent's own tool, and never in silence.**
Given a project registered today, whose repository Claude Code was never opened in, when the director runs
`runwright trust --project <p>` (which `/runwright:init-project` runs for a new project), then it opens Claude Code once in a session at the repository's root, the director answers
its "Trust this repository?" question there, and the session closes; the runs' worktrees of that repository then
start with no question. Runwright never writes the trust into an agent tool's own files (director's decision,
2026-12-21). Given a repository still untrusted by a tool Runwright knows how to read (Claude Code), then
`runwright doctor` reports it with its fix, and a launch on that project refuses before any worktree, naming the fix.
Given a session that still waits on a question at its start, whatever its tool, then the run escalates and names it
instead of waiting in silence.

## Out of scope

- Carrying anything over from Orca. The exit is made in one go, machine docked, no run live nor parked: mail,
  worktrees and sessions left in Orca are not migrated (director's decision, 2026-12-21).
- A setting to choose between Orca and tmux.
- The cockpit's sidebar (`cockpit-sidebar`).
- Reopening the sessions after the machine reboots: as today, the director runs `runwright setup` and resumes.
- A project and its tmux session on another machine.

## Glossary

- **session** of an agent (code `session`; UI "session"): where an agent runs and can be seen and typed to; with
  tmux, a tmux window.
