# Waiting runs table: the ready issues that wait to start, under the live runs

Source: the director, interactive shaping of 2026-12-09 (`shape-req-9cfc`); architect's advice taken the same day.

## Problem

The overview lists the live runs. The issues that are ready but have not started (the lanes are limited) are
invisible: the director cannot tell if a ready issue is queued, forgotten or blocked.

## Proposal

Under the "Live runs" table, a second table with the same look: **"Ready, waiting to start"**, one row per issue that is
`ready` and has no live run yet (blocked ones included since #364, `specs/features/fleet-blocked-issues.md`). The same
on each project's page, with only that project's issues. Columns: project, issue (a link to the issue on GitHub), title, the workflow it will launch with.

Order: projects in the registry's order, then the order of the queue within a project. The dashboard never calls GitHub:
the monitor writes the list as a snapshot the dashboard reads (an ADR fixes its shape). Until the first snapshot
exists the queue is **unknown**, which is not the same as empty.

## Criteria

**C1: the overview.**
Given 2 live runs and 3 ready issues waiting (two on `bakery`, one on `tether`), then under the live runs table a
"Ready, waiting to start" table lists the 3 issues in the order above, each with its project, `#number`, title and workflow.

**C2: a project.**
Given the same state, then the page of `bakery` shows its live runs and under them a "Ready, waiting to start"
table with its two issues only.

**C3: nothing waits, or unknown.**
Given a snapshot with no waiting issue, then the table is replaced by one line "Nothing is waiting to start". Given no
snapshot yet, then the line reads "Queue not read yet" and never "Nothing is waiting". Given an issue starts, on the next
refresh its row is gone from this table and its run is in the live runs table, even if the snapshot is older than the run.

**C4: a link.**
Given a row, then a click on the issue number opens the issue on GitHub (its URL).

## Out of scope

- Changing the order in which ready issues start, or launching, parking or reprioritising from the table.
- Proposed issues. (Blocked ones were out of scope too: `specs/features/fleet-blocked-issues.md`, #364, lists them.)
- How long an issue has been ready (no data for it today).
- The boats of the dock band (`specs/features/dock-fleet.md`).

## Glossary

- **ready, waiting to start** (UI): an issue in status ready with no live run yet, blocked or not (since #364);
  code name `waiting`.
