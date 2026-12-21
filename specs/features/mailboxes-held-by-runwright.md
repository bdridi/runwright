# Mailboxes held by Runwright: mail no longer depends on Orca

Source: the director, interactive shaping of 2026-12-21 (`shape-req-f066`): leave Orca, whose updates broke the
factory (#250).

## Problem

The mail between a run, the first-mate, the captains and the workers lives in Orca, which binds a mailbox to the
terminal that created it and has no per-message acknowledgement. Every Orca restart or update can leave a mailbox
unreadable (`consumer_fenced`, `stable_pane_required`): nobody is woken, a gate waits for hours (#28, #46, #74,
#85, #250). The director loses the factory for a reason that has nothing to do with their work.

## Proposal

Runwright keeps the mail itself, in the machine's folder. A mailbox belongs to its address (`run:<id>`,
`first-mate`, `captain:<project>:<mission>`), never to a terminal: whoever reads for that address reads it, from
any terminal. Each message is acknowledged on its own.

## Criteria

**C1: mail survives its terminal.**
Given a note sent with `runwright tell first-mate "hello"`, when the first-mate's terminal is closed and the
first-mate is reopened in a new one, then `runwright check` shows the note there.

**C2: mail needs no Orca.**
Given the Orca application closed, when the director runs `runwright tell first-mate "hello"` then
`runwright check`, then both succeed and the note is shown.

**C3: an acknowledged message never comes back, and hides nothing.**
Given 150 messages acknowledged in the first-mate's mailbox and one new note, when `runwright check` runs, then it
shows the new note only, and `runwright doctor` reports no acknowledged mail left unread.

**C4: a worker's question waits for its answer.**
Given a developer that asks the architect with `runwright ask`, when the answer comes 40 minutes later, then the
developer receives it and goes on; when the run is stopped meanwhile and resumed, the question is still pending.

## Out of scope

- Carrying anything over from Orca. The exit is made in one go, machine docked, no run live nor parked: mail,
  worktrees and sessions left in Orca are not migrated (director's decision, 2026-12-21).
- Where the terminals open (`sessions-in-tmux`) and the worktrees (`worktrees-by-git`).
- Mail between two machines (a laptop and a VPS).
