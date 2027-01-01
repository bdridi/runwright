# Fleet blocked issues: every ready issue is listed, a blocked one under what blocks it

Source: the director, 2027-01-01 (#364): "il faut voir tous les ready et si y'a un blocage on le voit tout de suite.
l'ordre est fait par blocage". The points the issue left open were settled by product during its building run.

## Problem

"Ready, waiting to start" leaves out a `ready` issue that an open issue blocks. A chain the director has set `ready` is
invisible until its turn comes: the table says "Nothing is waiting to start" although work will start by itself.

## Proposal

The table of `specs/features/fleet-waiting-table.md` lists every `ready` issue without a live run, blocked or not.

- **Why it waits**, for a blocked issue, holds one chip per open blocker and nothing else: "blocked by #345" and the
  blocker's title, a link to it on GitHub.
- **Not ready.** A blocker that only the director can move (no live run, and a status that neither starts nor follows
  a run: `proposed`, `qualified`, none) ends its chip with " · not ready", in the needs-you colour. Any other blocker
  (ready, sent back to rework, or held by a run, one waiting for a decision included) has a neutral chip. Only the
  issue's own blockers are judged, not theirs.
- **Order**, within each product, the products staying in their order: first the issues that can start, in the queue's
  order, each followed at once by what it blocks, down the chain; then the chains held by an issue that is not in the
  table, in the queue's order. An issue with several blockers comes after all those listed. Issues that block each
  other in a circle come last, in the queue's order: none is ever left out.
- **Counts.** "Ready to start" counts only the issues no open issue blocks. The count beside the table's title is the
  number of rows.

## Criteria

**C1: a blocked issue says so at first sight.** `@fleet-blocked-issues-C1`
Given bakery where #345 "Pay a pre-order online" is being built and #346 "Refund a cancelled pre-order" is ready and
blocked by it, then the table lists #346 and its "Why it waits" reads "blocked by #345 Pay a pre-order online" in a
neutral chip, even when bakery's lanes are all taken; a click on it opens #345 on GitHub. Given #346 is also blocked by
the open #350, then both are named. Given #345 is closed and the queue is read again, its chip is gone.

**C2: a blocker that waits for the director.** `@fleet-blocked-issues-C2`
Given #344 still proposed, #345 ready and blocked by #344, and #346 ready and blocked by #345, then the chip of #345
ends with " · not ready" in the needs-you colour, and the chip of #346 is neutral, without these words.

**C3: the order follows the blocking.** `@fleet-blocked-issues-C3`
Given bakery's queue holds, in this order, #50 blocked by #49 (being built), #52 blocked by #51, #51 and #53, the last
two free to start, then the rows read #51, #52, #53, #50. Given #54 blocked by both #51 and #53, it comes after #53.
The line beside the table's title reads "what can start first, each blocked issue after its blocker".

**C4: the counts, and a phone.** `@fleet-blocked-issues-C4`
Given one issue free to start and two blocked, then the line under "Factory" ends with "1 ready to start, 2 blocked",
the table's title is followed by "3", and the Portfolio's "ready to start" reads 1. Given none is blocked, the line ends
with "1 ready to start"; given all are, with "0 ready to start, 2 blocked". Given a 390 px screen, the chips wrap inside
the card with no sideways scroll, the blocker's number and "not ready" are always readable, and each chip is a touch
target at least 44 px high.

## Out of scope

- What starts, and when: `runwright next` does not change.
- A figure of blocked issues on the Portfolio.
- Setting a blocker ready, or removing a link, from the table.
- A ready issue no workflow would start: it stays out of the table, as today.

## Glossary

- **blocked** (UI): a ready issue that at least one open issue blocks. **Not ready** (UI): a blocker that waits for the
  director. **Ready, waiting to start** (`waiting`) now includes the blocked ones.
