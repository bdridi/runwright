# Waiting runs table: the ready issues that wait for a lane, under the live runs

Source: the director, interactive shaping of 2026-12-09 (`shape-req-9cfc`).

## Problem

The overview lists the live runs. The issues that are ready but wait for a lane (the number of lanes is limited) are
invisible: the director cannot tell if a ready issue is queued, forgotten or blocked.

## Proposal

Under the "Live runs" table, a second table with the same look: **"Waiting for a lane"**, one row per ready issue that
has no lane yet, in the order they will get one. The same on each project's page, with only that project's issues.
Columns follow the live runs table where they make sense: project, issue (a link to it), title, the workflow it will
launch with, how long it has been ready.

## Criteria

**C1: the overview.**
Given 2 live runs and 3 ready issues waiting (two on `anti-murphy`, one on `tether`), then under the live runs table a
"Waiting for a lane" table lists the 3 issues in queue order, each with its project, `#number`, title and workflow.

**C2: a project.**
Given the same state, then the page of `anti-murphy` shows its live runs and under them a "Waiting for a lane" table
with its two issues only.

**C3: nothing waits.**
Given no ready issue waits, then the table is replaced by one line "Nothing waits for a lane". Given an issue gets a
lane, on the next refresh its row is gone from the waiting table and its run is in the live runs table.

**C4: a link.**
Given a row, then a click on the issue number opens the issue on GitHub (as a live run opens its page).

## Out of scope

- Changing the order in which ready issues get a lane, or launching, parking or reprioritising from the table.
- Blocked or proposed issues (only `ready` ones that wait).
- The boats of the dock band (`features/dock-fleet.md`).

## Glossary

- **waiting for a lane** (UI): a ready issue with no live run yet.
