# Orca removed: tmux is the only place sessions open

Source: the director, interactive shaping of 2026-12-21 (`shape-req-f066`): leave Orca, whose updates broke the
factory (#250).

## Problem

Once mail, worktrees and sessions no longer need Orca, keeping it as a choice keeps its adapter, its checks, its
skill and its documentation alive, and every one of them can still break at the next Orca update.

## Proposal

tmux becomes the only place sessions open. Orca disappears from the product: the setting, the tool checks, the
`orca-upgrade-check` skill and the documentation.

## Criteria

**C1: a new machine never needs Orca.**
Given a machine with git, python3, gh, claude and tmux but no Orca, when the director follows
`docs/getting-started.md` and runs `/runwright:setup`, then the factory starts, and neither the skill, the guide
nor `runwright doctor` names Orca.

**C2: a machine still on Orca is told what to do.**
Given a machine whose config still says `orca`, when it is upgraded to this version, then `runwright upgrade`
refuses while a run is live in Orca, and otherwise reopens the machine's sessions in tmux and says the setting is
no longer read.

**C3: nothing of Orca is left in the plugin.**
Given this version installed, then `/runwright:orca-upgrade-check` no longer exists and `runwright --help`
describes Runwright without Orca.

## Out of scope

- Removing the director's Orca application, its worktrees folder or its data.
