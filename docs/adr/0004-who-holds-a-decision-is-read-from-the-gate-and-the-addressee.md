# ADR 0004: who holds a decision is read from the gate and the escalation's addressee

Status: accepted (building, bdridi/runwright#140, 2026-12-07).
Amends: ADR 0003, decision 4 (an `escalated` run gave `{kind: director}` for every escalation).
Features: `director-run-statuses`.

## Context

The dashboard now says who holds a run that needs a decision: "with the first-mate", "with the captain" or "with
you" (the director). ADR 0003 decision 4 gave every `escalated` run `{kind: director}`, which says nothing of who must
answer. Nothing records who holds a decision, and ADR 0003 forbids recording it: the dashboard derives it from data
that already exists. Two facts already say who must answer. A gate whose policy is `ask` waits for the director: the
queue sets it `to-approve`, `dock --park-gated` parks it as waiting on the director, and the skills tell the first-mate
and the captain never to approve one for them. Every other escalation goes to the run's owner, and the `escalation`
event keeps where it was sent (`to`, from `routing.owner_of`).

## Decision

For an `escalated` run, the dashboard gives `worker = {kind: "decision", holder, cause}`, with `holder` taken from the
first rule that matches:

1. the cause is `gate.<name>`: `director`;
2. the addressee of the run's last `escalation` event (`to`), else the run's `owner` column (an escalation sent before
   its owner could be read has no `to`): `captain:<…>` gives `captain`, `director` gives `director`, and anything else,
   `first-mate` included, gives `first-mate` (the default of `routing.owner_of`).

A live run that is not escalated keeps ADR 0003 decision 4: a consult gives `{kind: agent, role}` with the consulted
role, a role node `{kind: agent, role}`, an action node `{kind: script, node}`. A gate or parallel node, or a workflow
that no longer loads, gives `null`, and the page shows the status alone. One module, `runwright/dashboard/at_work.py`,
derives it for every row that shows a run: the run list, the overview's live runs and escalations, a run's page, a
mission's programme.

## Consequences

- The engine, its events and its budget do not change, and nothing new is recorded.
- When the first-mate or a captain passes a decision on to the director outside the run (a forbidden act, an
  `integrity` cause), the dashboard still says "with the first-mate" or "with the captain": the hand-off is not in the
  database. Showing it would take a new event, and so a new decision.
- A gate in `ask` reads "with you" even when the run belongs to a captain's mission. This matches the `to-approve`
  status, which has always meant the director.
