# Sessions in tmux: the agents' terminals no longer depend on Orca

Source: the director, interactive shaping of 2026-12-21 (`shape-req-f066`): leave Orca, whose updates broke the
factory (#250).

## Problem

Every agent (the first-mate, the captains, the runs and their workers, the monitor, the dashboard) runs in an Orca
terminal. An Orca restart invalidates the terminals Runwright remembers: agents can no longer be woken, nudged or
closed, and the director cannot upgrade Orca without risking the factory. Orca is also a desktop application: it
does not fit the hosted runner of the vision.

## Proposal

A machine-only setting says where the sessions open: `orca` (the default until `orca-removed`) or `tmux`. With
`tmux`, Runwright opens each agent in a tmux window and needs Orca for nothing:

- one tmux session per project, named after the project, with one window per agent of that project (a run, each of
  its workers, a captain), titled as today's terminals;
- one tmux session `runwright` for the machine's agents: first-mate, monitor, dashboard.

The director sees and talks to an agent by attaching from any terminal application: `runwright attach [<project>]`
(the machine's session without argument). tmux's own tree (`prefix s`) already lists the sessions by project.
Closing the terminal application stops nothing.

## Criteria

**C1: a machine set to tmux runs without Orca.**
Given `tmux` chosen in `~/.runwright/config.toml` and the Orca application closed, when the director runs
`runwright setup`, then the first-mate, the monitor and the dashboard run in the tmux session `runwright`, and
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

**C5: the switch is refused while a run is live.**
Given a live run opened in Orca, when the setting is changed to `tmux`, then every command that would open a
session refuses, naming the live runs and the way out (let them end or park them, then `runwright setup`). A
parked run resumes in tmux.

## Out of scope

- The cockpit's sidebar (`cockpit-sidebar`).
- Reopening the sessions after the machine reboots: as today, the director runs `runwright setup` and resumes.
- A project and its tmux session on another machine.

## Glossary

- **session** of an agent (code `session`; UI "session"): where an agent runs and can be seen and typed to; with
  tmux, a tmux window.
