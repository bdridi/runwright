# A Capability set ready is framed

Source: bdridi/runwright#54 and #53, interactive shaping with the director of 2026-12-06 (`shape-req-0596`).

## Problem

Since #53, a Capability is an issue type: « I want it, big, not now ». It sleeps in `proposed`; when the director sets
it `ready`, it should be framed into features. But `frame` plays a request, not an issue: launched on an issue it
refuses (« pass --request »), and no trigger names it. Today a `ready` Capability goes to `build`, which writes a plan
for something nobody has framed.

## Proposal

The default table gets `"ready.Capability" = "frame"`, and `frame` starts from the Capability issue: its title and
body are the request. The features it publishes are linked to the Capability, which closes naming them, like an
Opportunity shaped into features.

## Criteria

**C1: a ready Capability starts frame, from its issue.**
Given Capability #95 « Offline mode » `ready`, when the monitor polls, then a `frame` run starts on #95, its request
is #95's title and body, and `effective` prints `workflow  frame  (triggers ready.Capability, plugin)`.

**C2: the Capability closes on its features.**
Given that `frame` run publishes Features #96, #97 and #98, then #95 gets the comment `Framed into #96, #97, #98` (like
`Shaped into #…` for an Opportunity) and is closed, once. A mission whose orders do not allow `frame` leaves #95
waiting, as for any workflow it does not allow.

**C3: frame on a request is unchanged.**
When the director runs `runwright launch frame --project runwright --request "..."`, then `frame` runs as today, on
the request, with no issue.

## Out of scope

- A Feature with no spec set `ready` starting `shape`: a project cell can say it (`"ready.Feature" = "shape"`) once
  `shape` starts from an issue the same way; not in the default table.
- A Capability of any size goes to `frame`; size does not change it.
