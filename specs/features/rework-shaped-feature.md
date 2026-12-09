# Rework a Feature published by shape

Source: bdridi/runwright#54, interactive shaping with the director of 2026-12-06 (`shape-req-0596`), set aside to keep
`rework` simple.

## Problem

`rework` replays the workflow that last ran on an issue. A Feature published by `shape` has none: the `shape` run
played a request and is not attached to the issue it published. So `rework` on a shaped Feature says « no previous run
to rework », and the director cannot ask for that feature to be reshaped with their comments.

## Proposal

A `shape` run is attached to the issues it publishes. `rework` on such a Feature replays `shape` from the issue, with
the director's comments, rewrites the same spec file and puts the issue back in its published status.

## Criteria

**C1: rework reshapes a shaped Feature.**
Given Feature #82 published `proposed` by `shape` with spec `specs/features/offline-notes.md`, when the director comments
« split the sync from the conflict rule » and sets #82 to `rework`, then `shape` starts on #82 with that comment, its
pull request changes `specs/features/offline-notes.md` (no second file), and #82 is `proposed` again once published.

**C2: a Feature no run published still says so.**
Given Feature #86 filed by hand, when the director sets it to `rework`, then nothing starts and the owner is told
`rework on #86: no previous run to rework`.

## Out of scope

- Reworking a Capability's `frame`: same mechanism, a later feature if needed.
