# Triggers: one table says which workflow an issue's status starts; improve is removed

Source: bdridi/runwright#54, interactive shaping with the director of 2026-12-06 (`shape-req-0596`).

## Problem

What starts a workflow on an issue lives in three places, two of them in the code:

- `ready` starts the building (`building.py`: « le seul déclencheur du building »), then `[launch.by_type]` routes by
  type and, only when no type rule matches, `[launch.by_size]` by Size. A type rule always beats Size: a small Task
  goes to `improve` (an architect and a proposal gate), heavier than `strict-quick`; a big Task goes to `improve` too,
  which reports `blocked` (#35 was relaunched by hand as `build`).
- Size `tiny` and `large` have no rule: they fall back to `build` with « unknown Size ».
- `proposed` plus the type Opportunity starts `qualify`, hard-coded in `opportunities_to_qualify`.
- A deep merge overrides a key but cannot remove one: a project cannot undo `Task = "improve"`.

The director cannot read, in one place, what each status starts, nor change it per machine or per project.

## Proposal

One table, `[triggers]`, layered like `[trust]`: plugin `config/default.toml` < machine `~/.runwright/config.toml` <
project `.runwright/config.toml` < the mission's orders. A cell is `"<status>.<Type>.<size>" = "<workflow>"`, `*`
stands for any. The layers merge first, then the most specific cell wins: `status.Type.size`, then `status.Type`,
then `status.*.size`, then `status.*` (so a plugin `ready.Bug` still beats a project `ready.*`). A cell set to `""`
starts nothing and stops the lookup (it masks a weaker layer and the less specific cells). A status or a combination without a cell
starts nothing. The workflow may be the plugin's or the project's own.

Default table (plugin):

```toml
[triggers]
"proposed.Opportunity" = "qualify"
"ready.Bug"            = "heal"
"ready.*.tiny"         = "strict-quick"
"ready.*.small"        = "strict-quick"
"ready.*.medium"       = "build"
"ready.*.large"        = "build"
"ready.*"              = "build"
```

`[launch.by_type]` and `[launch.by_size]` disappear, and so does the `improve` workflow: no default cell names it,
and it nearly overlaps `build` (both take an issue to a merged pull request through the architect, the developer, the
proof, the reviewer and the CI; `improve` refuses what is big where `build` slices it). Its `proposal` gate and every
mention of it (skills, docs, config comments, dashboard) go away. `runwright launch <wf>` by hand and `workflow = "..."` in the
issue's runwright block still beat the table. `[launch] fallback` keeps its meaning for an issue with no Size.

## Criteria

**C1: the most specific cell wins, across the layers.**
Given the default table and a project whose config has `"ready.Task.large" = "frame"`, when a Task `large` of that
project becomes `ready`, then `frame` starts; a Task `small` becomes `ready`, then `strict-quick` starts (the type no
longer beats the size); a Task `tiny`, then `strict-quick`; a Bug `large`, then `heal`.
Given a machine config with `"ready.*.small" = "quick"` and no project cell for small, when a Task `small` becomes
`ready`, then `quick` starts. Given a project cell `"ready.*.small" = ""`, then a `small` issue that becomes `ready`
starts nothing.

**C2: `next` and `effective` say which cell decided, and from which layer.**
When the director runs `runwright effective --project flownest --issue 42` on a Task `large` `ready`, then it prints
`workflow  frame  (triggers ready.Task.large, project)`. On a Task with no Size: `workflow  build  (triggers ready.*,
plugin; no Size)`, and `[launch] fallback = "refuse"` still makes `next` refuse it, as today.

**C3: an Opportunity `proposed` is qualified through the table, as today.**
Given the default table, when an Opportunity becomes `proposed`, then `qualify` starts, exactly as before this
feature. Given a project cell `"proposed.Opportunity" = ""`, then no Opportunity of that project is qualified.

**C4: a wrong cell is refused when the config loads.**
Given a project cell `"ready.Task.large" = "biuld"`, when any `runwright` command loads that project's config, then
it refuses with `unknown workflow 'biuld' in [triggers] "ready.Task.large" (project)`. Given a cell
`"ready.Task.huge"`, then it refuses with `unknown size 'huge' in [triggers] "ready.Task.huge" (project): tiny,
small, medium, large`. A config that still has `[launch.by_type]` or `[launch.by_size]`: `launch` and `next`
on that project refuse with `[launch.by_type] and [launch.by_size] are replaced by [triggers]` and the cells to
write; `doctor`, `upgrade` and the monitor report it and keep working on the other projects.

**C5: improve is no longer a workflow.**
When the director runs `runwright launch improve --project runwright --issue 90`, then it refuses with
`unknown workflow 'improve'` and the list of known workflows, which no longer names it. The dashboard's Workflows page
and `runwright workflows` no longer list it. Given a cell `"ready.Task" = "improve"` in a project's `[triggers]`, or an
issue whose block has `workflow = "improve"`, then the refusal adds `improve was removed, use build`.

**C6: an improve run left parked or failed is not lost.**
Given an `improve` run parked before the upgrade, when the director or the first-mate resumes it, then it refuses with
`run <id> plays improve, which was removed: launch build on #<n>` and the run's worktree is kept.

## Glossary

- **trigger** (`[triggers]`, UI « trigger »): a cell of the table, a status, a type and a size that start a workflow.

Decisions: ADR `docs/adr/0001-triggers-resolved-by-next-fired-once-per-entry.md`.

## Out of scope

- Which statuses may carry a trigger, the project's own statuses, and firing again on each entry:
  `director-statuses`.
- `rework`: its own feature.
- A Capability `ready` starting `frame`: `capability-to-frame`.
- `build`'s reviewer order (after publish) is unchanged; the `proposal` gate's trust policies disappear with it.
- Trust is unchanged.
