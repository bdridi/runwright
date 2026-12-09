# Issue cost by role: what an issue costs across all its runs

Source: the director, interactive shaping of 2026-12-07 (`shape-req-1bd5`), agreed on a preview.

## Problem

A run's page shows that run's cost only. An issue played by a shape, a heal and a build costs more than any of them,
and the director cannot see the total, nor which role spent it.

## Proposal

On a run's page, a block "Issue #136 · $6.40 across 3 runs": the sum over every run of that issue **in that project**
(keyed project + issue, ADR 0003 decision 5), a stacked bar and legend per role (product, architect, developer,
reviewer, diagnoser, steering = first-mate and captain) with amount and percent, and a chip per run (workflow, amount,
status) linking to it. The Cost tab keeps the per-run split. A run with no issue shows no block.

## Criteria

**C1: the block.**
Given `strict-quick-136-fc2f` (project `runwright`, issue #136) and its two siblings `shape-136-a1b2` and
`heal-136-c3d4`, then its page shows "Issue #136 · $6.40 across 3 runs", a stacked bar and a legend line per role with
its amount and share, e.g. "developer $2.45 · 38%", and "steering" for the first-mate and captain's share.

**C2: a chip per run.**
Then three chips read "shape $1.40 done", "heal $1.35 failed", "strict-quick $3.65 escalated" (workflow, amount,
status); the current run's chip is marked; clicking another opens that run's page.

**C3: keyed by project and issue.**
Given issue #136 of project `runwright` and another #136 of `tether`, then each page sums only its own project's runs.
A run with no issue (a shape on a request) shows no block.

**C4: unpriced costs.**
Given 3 runs of which 2 are priced, then the block reads "$4.80 · 2 of 3 priced" as the Overview does, and the unpriced
run's chip shows "not priced". The Cost tab still shows each run's own split.

## Out of scope

- Re-pricing, budgets or limits per issue.
- The Costs page.
- Recording new cost data: only existing `costs` rows are used.

## Glossary

No new word (role names are the engine's; "steering" groups first-mate and captain).

## Preview

Agreed with the director on 2026-12-07 (`specs/features/issue-cost-by-role/`): `desktop-run-cost-by-role.png`,
`desktop-run-cost-tab.png`, `phone-run.png`. State: `busy-machine`.

Preview code and fake-data states (shared by the ten features of the mission): `specs/features/dashboard-voyage/preview-reference.diff`, `specs/features/dashboard-voyage/states.js`.
