# Worktrees by git: a run's worktree no longer depends on Orca

Source: the director, interactive shaping of 2026-12-21 (`shape-req-f066`): leave Orca, whose updates broke the
factory (#250).

## Problem

A run's worktree is created and removed through Orca, in Orca's own folder (`~/orca/workspaces/`). With Orca closed
or changed, no run can start nor be cleaned up, and Orca may rename the branch behind Runwright's back (#29, #49).

## Proposal

Runwright creates and removes worktrees with `git` itself, in its own folder:
`~/.runwright/worktrees/<project>/<branch, slashes as dashes>`, and
`~/.runwright/worktrees/<project>/<repo>/<branch>` when the project declares several repos (they share the branch
name). The branch is exactly the one the run asked for.

## Criteria

**C1: a run starts with Orca closed.**
Given the Orca application closed, when the director runs `runwright workspace "a request"` in project `orchard`,
then it prints a worktree under `~/.runwright/worktrees/orchard/`, on the branch it names, from the default
branch's remote head.

**C2: the branch is never renamed.**
Given a branch `feat/12-sign-in` that already has a worktree, when a run asks for a worktree of that branch, then it
gets that same worktree back, never a suffixed branch.

**C3: removal is safe to repeat.**
Given a parked run whose worktree folder was deleted by hand, when the director runs `runwright abandon <id>`, then
it succeeds and the run is abandoned.

## Out of scope

- Carrying anything over from Orca. The exit is made in one go, machine docked, no run live nor parked: mail,
  worktrees and sessions left in Orca are not migrated (director's decision, 2026-12-21).
- Moving the existing worktrees to the new folder.
- A setting for the worktrees' folder.
