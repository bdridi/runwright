# Run statuses the director understands: Running, Needs a decision, Parked, Done, Failed

Source: the director, interactive shaping of 2026-12-07 (`shape-req-1bd5`), agreed on a preview.

## Problem

The dashboard shows the engine's statuses as they are: `running`, `waiting`, `escalated`. The director cannot tell
`waiting` (an agent is at work, e.g. the reviewer is reading) from a run that waits on them. The band has a separate
« waiting » tile that looks like a problem and is not, and « escalated » says nothing of who holds the decision (the
first-mate, the captain, or the director). A run's row never says who is at work.

## Proposal

Five statuses, used everywhere (Workflows live band, filter chips, pills, a run's page, the mission's steps,
Overview):

- **Running**: the engine's `running` and `waiting` together. The run says who is at work: "developer at work",
  "reviewer at work", "architect at work", or, for an action node, "script · wait_ci".
- **Needs a decision**: the engine's `escalated`. A gate whose policy is `ask` already escalates (cause `gate.<name>`),
  so a run waiting on a gate is in this status. It says who holds it: "with the first-mate", "with the captain",
  "with you" (the director).
- **Parked**, **Done**, **Failed**: the engine's `parked`, `done`, `failed`.

The live band has two tiles, **Running** and **Needs a decision** (orange), and no separate waiting tile. The engine is
untouched: the dashboard groups statuses and derives who is at work, it records nothing (ADR 0003, decisions 3 and 4).
`/api/runs` filters by `running` and `needs`, and still accepts the old `active` key (their union) so old links work.

## Criteria

**C1: Running covers running and waiting, and says who is at work.**
Given the busy-machine state with `build-73-3ae2` at node `review` (status `running`), `heal-21-9c0d` at `wait_ci`
(status `waiting`) and `build-112-7a1e` at `plan`, then the band shows "5 Running" for the 5 live runs that are not on a
decision (no "waiting" tile), and the rows read "reviewer at work", "script · wait_ci" and "architect at work".
Given a `waiting` run whose engine state holds a consult of the `architect`, then it reads "architect at work".

**C2: Needs a decision says who holds it.**
Given `strict-quick-136-fc2f` escalated on `wait_ci.no_checks` and held by the director, then its pill reads "Needs a
decision" and underneath "with you". Given `build-44-b7f3` escalated on `gate.plan` (a gate in `ask`), then it reads
"Needs a decision · plan gate". Given an escalation the first-mate is to answer, it reads "with the first-mate"; one
a captain owns, "with the captain".

**C3: the same words everywhere, and the filter.**
Given the Workflows page, then the status chips read "All, Running, Needs a decision, Parked, Done, Failed" with a
count each; a run's page header pill, a mission's step list and the Overview's run cards use the same words and
colours (Needs a decision orange, Running teal-yellow dot as today). Clicking "Needs a decision" in the band lists the
escalated runs.

**C4: old links keep working.**
Given the old address `/api/runs?status=active` (or `#/wf/build?status=active`), when it is opened, then it returns and
shows the running and the needing-a-decision runs together, as before. `status=running` returns only the running and
waiting runs, `status=needs` only the escalated ones.

## Out of scope

- Any change to the engine: statuses, events, budget and gates are unchanged (`tests/test_engine_budget.py` untouched).
- Recording who is at work: it is derived from the run's state and its drawn workflow, never stored.
- A way to answer a decision from the dashboard: the dashboard still only shows.
- Renaming `parked`, `done`, `failed` beyond capitalising them.

## Glossary

- **needs a decision** (`needs`, UI « Needs a decision »): a run the engine has `escalated`; it waits on a decision.
- **at work** (`worker`, UI "<role> at work" / "script · <node>" / "with you"): who holds a live run, derived by the
  dashboard.

## Preview

Agreed with the director on 2026-12-07 (`specs/features/director-run-statuses/`): `desktop-workflows-busy.png`,
`desktop-overview-busy.png`, `desktop-mission-underway.png`. States: `busy-machine`, `mission-underway`.

Preview code and fake-data states (shared by the ten features of the mission): `specs/features/dashboard-voyage/preview-reference.diff`, `specs/features/dashboard-voyage/states.js`.
