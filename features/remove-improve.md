# Remove the improve workflow, absorbed by build

Source: bdridi/runwright#54, interactive shaping with the director of 2026-12-06 (`shape-req-0596`).

## Problem

`improve` and `build` nearly overlap: both take an issue to a merged pull request through the architect, the
developer, the proof, the reviewer and the CI. `improve` refuses what is big where `build` slices it, and its reviewer
runs before publish where `build`'s runs after. Two workflows for one job make the routing harder to read and the
skills longer. Once `[triggers]` routes a Task by its size, no default cell names `improve`.

## Proposal

The `improve` workflow, its `proposal` gate and every mention of it (skills, docs, config comments, dashboard) go
away. A Task is built by `strict-quick` (tiny, small) or `build` (medium, large), as `triggers-table` says.

## Criteria

**C1: improve is no longer a workflow.**
When the director runs `runwright launch improve --project runwright --issue 90`, then it refuses with
`unknown workflow 'improve'` and the list of known workflows, which no longer names it. The dashboard's Workflows page
and `runwright workflows` no longer list it.

**C2: a config or an issue that still names improve says what to do.**
Given a cell `"ready.Task" = "improve"` in a project's `[triggers]`, then loading the config refuses with
`unknown workflow 'improve' in [triggers] "ready.Task" (project): improve was removed, use build`. Given an issue
whose block has `workflow = "improve"`, then `next` refuses it with the same hint.

**C3: an improve run left parked or failed is not lost.**
Given an `improve` run parked before the upgrade, when the director or the first-mate resumes it, then it refuses with
`run <id> plays improve, which was removed: launch build on #<n>` and the run's worktree is kept.

## Out of scope

- The order of `build`'s reviewer (after publish) is unchanged.
- The `proposal` gate's trust policies disappear with it; the other gates are unchanged.
