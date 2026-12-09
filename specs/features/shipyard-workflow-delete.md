# Shipyard: delete a machine or project workflow, never one a live run uses

Source: the director, interactive shaping of 2026-12-09 (`shape-req-eca2`), the Shipyard capability.

## Problem

A run does not freeze its workflow: it reloads the YAML each time it starts or resumes. A workflow deleted while a run
uses it makes that run crash at its next resume (« workflow is not found any more »). Removing a workflow by hand
gives no warning of it, and nothing says what the deletion uncovers (the lower layer's workflow of the same name).

## Proposal

**Delete** on machine and project workflows in **Shipyard › Workflows**, never on the plugin's. The dashboard removes
the file and nothing else (no commit). Refused while a live run uses the workflow: a run running, waiting, escalated or parked, whose project resolves that
name to that very file (the same set as the editor's warning).

## Criteria

**C1: delete, confirmed.**
Given the machine workflow `review-only` and no live run using it, when the director clicks **Delete**, then the page
asks « Delete review-only from the machine? `~/.runwright/workflows/review-only.yaml` is removed. »; on confirm, the
file is gone and the workflow leaves the list. A plugin workflow has no **Delete**.

**C2: what it uncovers.**
Given a project `build` that overrides the plugin's, then the confirmation adds « The plugin's build applies again in
orchard. »; deleting a machine `build` adds « The plugin's build applies again in every project that has no build of
its own. » A deleted project workflow that was committed shows in the confirmation « The deletion is not committed:
commit it to share it. »

**C3: refused while a live run uses it.**
Given 1 run of `review-only` escalated, when the director clicks **Delete**, then it is refused: « 1 live run uses
review-only: finish or abandon it first », with the run's link, and the file stays.

## Out of scope

- Deleting a plugin workflow.
- Restoring a deleted workflow (git keeps a committed project workflow; a machine one is gone).

## Preview

Agreed with the director on 2026-12-09 (`specs/features/shipyard/`): `desktop-9-delete-confirm.png`, `desktop-10-delete-refused.png`, `phone-390x664-4-delete-refused.png`. States:
`delete-confirm`, `delete-refused`.

Preview code and fake-data states (shared by the six Shipyard features): `specs/features/shipyard/preview-reference.diff`
(the preview's change to `runwright/dashboard/index.html`: take its markup and CSS, never apply it as is: its live check
runs in JavaScript where the real one is the server's, ADR 0005) and `specs/features/shipyard/states.js` (`?state=`).
