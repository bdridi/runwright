# Fleet waiting table: the issues ready to start are a table of their own, with their trust

Source: the director, interactive shaping of 2026-12-29 (`shape-req-05c7`), agreed on a preview. Architect's advice taken the same day.

## Problem

On the Fleet, the issues that are ready and wait to start are the fourth column of the lanes grid: paragraphs piled up
at the right of each product, with no line between them. One cannot tell where an issue ends, nor how many wait.

## Proposal

The lanes grid keeps three columns (product, building lanes, shaping lanes). Under it, a table over the whole width:
**"Ready, waiting to start"** with the number of issues beside the title, one row per issue, blocked ones
included, in the order of `specs/features/fleet-blocked-issues.md`. Columns: **Issue** (its number, a link to GitHub),
**Title**, **Product**, **Workflow**, **Trust**, **Why it waits**.

- **Trust** is the trust level the run is expected to start with: the issue's own, else the one its mission's orders
  give (followed by "· the mission's"), else the project's default (followed by "· the project's default"). An
  issue whose parked run will resume shows that run's own level, alone: the run keeps the level it started with. The
  cell is a dash when the level is not known: the queue read holds no trust yet (a queue read before this feature), or
  the level named does not exist (it is never replaced by the next one in the order).
- **Why it waits** reads "its lanes are taken" when the lanes of its workflow's family are all taken for its product,
  else "starts at the next round"; a blocked issue names its blockers instead (`fleet-blocked-issues`).
- With a product selected, the table holds its issues only and has no Product column.

It replaces the waiting list of the lanes grid; it is the studio's form of `specs/features/waiting-runs-table.md`,
written for the former page.

## Criteria

**C1: a table under the lanes, with its count.** `@fleet-waiting-table-C1`
Given bakery with its building lanes all taken and two issues ready and not started, #44 "The loyalty card loses its
stamps after a refund" then #45 "A pre-order placed on a closed day is confirmed without a pick-up date", both for
`heal`, then under the lanes the Fleet shows "Ready, waiting to start" followed by "2", and a table of two rows in that
order, a line between them, each with its number, title, "bakery", "heal" and "its lanes are taken"; the lanes grid
has no fourth column; the line under "Factory" still ends with "2 ready to start". When the director clicks "#44",
then the issue opens on GitHub.

**C2: the trust the run will take.** `@fleet-waiting-table-C2`
Given #44 whose trust is `full` and #45 with no trust of its own in a project whose default is `review`, then their
Trust cells read "full" and "review · the project's default". Given #46 with no trust of its own, in a mission whose
orders give `supervised`, its cell reads "supervised · the mission's". Given #47 whose run,
started in `supervised`, is parked and will resume, and whose trust was set to `full` since, its cell reads
"supervised", with nothing after it. Given #48 whose trust names a level the project does not have, its cell reads
"—", not the project's default. Given a queue read that holds no trust, the cells read "—".

**C3: nothing waits, or the queue is unknown.** `@fleet-waiting-table-C3`
Given no issue waits, then the title is followed by "0" and the table is replaced by the line "Nothing is waiting to
start." Given the queue has not been read yet, then no count is shown and the line reads "Queue not read yet.", never
"Nothing is waiting". Given a product with a free lane and one ready issue, its row reads "starts at the next round".

**C4: one product, and a phone.** `@fleet-waiting-table-C4`
Given bakery selected in the top bar, then the table lists bakery's issues only, the count is theirs and there is no
Product column. Given a 390 px screen, then each issue is a card: its number and why it waits on the first line, its
title under them, then its product, workflow and trust; the number is a touch target at least 44 px high.

## Out of scope

- The lanes themselves, the machine gauges and the "Needs a decision" panel.
- Changing the order in which ready issues start, or starting, parking or reprioritising from the table.
- Proposed issues. (Issues blocked by an open one were out of scope too, until `fleet-blocked-issues`, #364.)
- The machine's own lanes in "Why it waits": only the product's lanes are read, as today.
- A level a launcher tightens at the start, which nobody knows ahead.
- Saying in "Why it waits" that a start will be refused (a level that does not exist, for instance): the refusal itself
  says why.
- The top menu of the studio.

## Glossary

No new word: **ready, waiting to start** (code name `waiting`) is `specs/features/waiting-runs-table.md`'s.
