# Rework: the director sends an issue back to the workflow that already ran on it

Source: bdridi/runwright#54, interactive shaping with the director of 2026-12-06 (`shape-req-0596`).

## Problem

After a run, the director has two exits: accept (`ready`) or close. When they disagree with the result (a
qualification, a shaped feature, a blocked task), they cannot say « redo it, with my comments »: a gate's `revise`
exists only while the run waits at that gate, and the run is often finished. Today they relaunch by hand, naming the
workflow, and the run does not read what they wrote on the issue.

## Proposal

A third director status, **`rework`**, the same for every type. When an issue enters `rework`, the workflow that last
ran on the issue starts again, and its instruction is the director's comments posted on the issue since that run's
report. The director configures nothing: the plugin's default trigger is `"rework.*" = "last"`, which also covers the
project's own workflows; a project may name a workflow in a cell instead (`"rework.Task" = "build"`). `last` is
reserved: a project workflow named `last` is refused.

## Criteria

**C1: rework replays the workflow that last ran, with the director's comments.**
Given an Opportunity #80 `qualified` by `qualify`, when the director comments « the value is for the director, not
the captain » and sets #80 to `rework`, then `qualify` starts on #80 and its prompt carries that comment.
Given a Task #81 whose `build` run failed, when the director comments and sets `rework`, then `build` starts on #81
with the comment. Only the comments posted after that run ended are carried, and only those whose author can write to
the repository: the permission decides, never the name, since the director and Runwright may share an account.
Given #81 also received, since that run ended, a comment from an account that cannot write to the repository, when the
director sets `rework`, then `build` starts with the director's comment only, and the run's journal names the author
left out, with the link to the comment and the reason, never its text. A comment whose author's permission cannot be
read is left out the same way. The same rule holds for the comments of C3.

**C2: rework on an issue that never had a run starts nothing and says so.**
Given an issue #83 with no run, when the director sets it to `rework`, then nothing starts and the owner (first-mate
or captain) is told `rework on #83: no previous run to rework`.

**C3: rework while a run waits is the answer to what it waits on.**
Given a run on #84 waiting at its merge gate, when the director comments and sets #84 to `rework`, then the gate gets
`revise` with the comment as its instruction, and no second run starts. Given a run on #85 waiting on an escalation
(`blocked`), when the director comments and sets `rework`, then the escalation is answered with the comment, and no
second run starts.

**C4: `rework` is a status of the queue.**
Given a new project, when the director runs `/runwright:init-project`, then the `Runwright Status` field has the
option `rework`, and `[queue] director` is `proposed`, `ready`, `rework`. Given an existing project whose field lacks
it, then `runwright doctor` says to add the option `rework` in the field's settings.

## Glossary

- **rework** (`rework`, UI « rework »): the director status that sends an issue back to the workflow that last ran on
  it, with the director's comments.

## Out of scope

- Statuses a run sets after a rework: unchanged (the replayed workflow sets them as usual).
- Choosing among several past workflows: the last one only.
- A Feature published by `shape`: that run is not attached to the issue it published, so `rework` on it says « no
  previous run ». Its own feature: `rework-shaped-feature`.
