# Orca removed: nothing of Orca is left in the product

Source: the director, interactive shaping of 2026-12-21 (`shape-req-f066`): leave Orca, whose updates broke the
factory (#250).

## Problem

Once mail, worktrees and sessions no longer need Orca, its adapter, its checks, its skill and its documentation
are dead weight that still names a tool the director no longer runs.

## Proposal

What is left of Orca disappears from the product (its adapter and its tool check left with `sessions-in-tmux`): the
`orca-upgrade-check` skill and the documentation.

## Criteria

**C1: a new machine never needs Orca.**
Given a machine with git, python3, gh, claude and tmux but no Orca, when the director follows
`docs/getting-started.md` and runs `/runwright:setup`, then the factory starts, and neither the skill, the guide
nor `runwright doctor` names Orca.

**C3: nothing of Orca is left in the plugin.**
Given this version installed, then `/runwright:orca-upgrade-check` no longer exists and `runwright --help`
describes Runwright without Orca.

## Out of scope

- Carrying anything over from Orca. The exit is made in one go, machine docked, no run live nor parked: mail,
  worktrees and sessions left in Orca are not migrated (director's decision, 2026-12-21).
- Removing the director's Orca application, its worktrees folder or its data.
