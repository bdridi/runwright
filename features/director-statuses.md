# Director statuses: only the director's statuses trigger, a project adds its own, each entry fires once

Source: bdridi/runwright#54, interactive shaping with the director of 2026-12-06 (`shape-req-0596`).

## Problem

Once `[triggers]` exists, nothing says which statuses may carry a cell. A run sets `running`, `to-approve`,
`approved`, `blocked` and `qualified` itself: a cell on one of them would start a workflow without the director's
word (a `qualified` Opportunity shaped before the director accepts the qualification) or loop (a run sets `blocked`,
a cell on `blocked` relaunches it). A project that writes its own workflow (a `spike`) has no status of its own to
start it, only a manual launch. And an Opportunity put back to `proposed` is never qualified again: `qualify` skips
any Opportunity that already had a `qualify` run.

## Proposal

The statuses split in two:

- **director statuses**, set by the director (or the shaping on publish): they alone may carry a trigger. Plugin
  default: `proposed`, `ready` (`rework` joins them with its own feature).
- **internal statuses**, set by the runs: `qualified`, `running`, `to-approve`, `approved`, `blocked`. Never a trigger.

The list lives in `[queue] director`. A machine's or a project's list **adds** to the plugin's (it never drops
`proposed` or `ready`); to silence a status, a layer writes `""` in its cells. A trigger fires **once per entry into a
director status**: an entry is the issue, the status and the number of runs the issue has had, so the same status set
again after a run fires again, and the monitor polling twice fires once. Whoever sets a director status (the director,
or `publish_as = "ready"`) fires it; an internal status never fires.

```toml
# <project>/.runwright/config.toml
[queue]
director = ["to-spike"]     # added to the plugin's proposed, ready

[triggers]
"to-spike.*" = "spike"     # the project's own workflow, .runwright/workflows/spike.yaml
```

## Criteria

**C1: a trigger on an internal status is refused.**
Given a project cell `"qualified.Opportunity" = "shape"`, when any `runwright` command loads that config, then it
refuses with `[triggers] "qualified.Opportunity" (project): 'qualified' is an internal status, set by the runs; only
director statuses trigger (proposed, ready)`. The same for `running`, `to-approve`, `approved`, `blocked`.

**C2: a project's own director status starts its own workflow.**
Given the project config above and a `spike` workflow in the project, when the director sets issue #70 to `to-spike`,
then a `spike` run starts on #70, and `effective` prints `workflow  spike  (triggers to-spike.*, project)`. Given a
status listed in `[queue] director` that the GitHub `Runwright Status` field lacks, then `runwright doctor` says
`status 'to-spike' is in [queue] director but not an option of the field 'Runwright Status': add it in the field's
settings`.

**C3: each entry into a director status fires once.**
Given an Opportunity #80 qualified once (now `qualified`), when the director sets it back to `proposed`, then
`qualify` starts again on #80. Given an issue `ready` whose run is still live, when the monitor polls again, then no
second run starts. Given a run that sets its issue `blocked`, then nothing starts. Given a project list
`director = ["to-spike"]`, then an issue of that project set `ready` still starts its workflow.

## Glossary

- **director status** (`[queue] director`, UI « director status »): a status the director sets, the only kind that
  triggers a workflow.
- **internal status** (UI « internal status »): a status a run sets; never a trigger.

## Out of scope

- `rework`: its own feature adds it to the director statuses.
- Creating a project's own status on GitHub: the director adds the option (GitHub's API cannot add one without erasing
  the values set); `init-project` keeps creating the plugin's list.
