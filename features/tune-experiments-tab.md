# Tune: the Experiments tab on a run's page

Source: the director, interactive shaping of 2026-12-09 (`shape-req-9747`), reshaping #94.

## Problem

A tune run's tries are in its journal and its PR, but the dashboard shows them as any other run's nodes. The director
cannot see at a glance what was tried, what was kept and what it gained. The landing page also needs that view: it is
the screenshot that shows `tune` to a stranger.

## Proposal

A run whose bench reported a score gets an **Experiments** tab on its page: the baseline, the best, the gain, the kept
and reverted counts, and one row per try. Its screens are agreed on a preview first (rule `ux`), on desktop and on
phone, built from the dashboard's own components and fake data.

## Criteria

**C1: the summary.**
Given a tune run with baseline 84.7 s ± 1.2 s and a best kept score of 52.3 s after 9 tries (4 kept, 5 reverted), then
the Experiments tab shows "Baseline 84.7 s ± 1.2", "Best 52.3 s", "−38.3 %", "4 kept · 5 reverted".

**C2: one row per try, even on a long run.**
Each try is one row: its number, its hypothesis, its score, kept or reverted and why (noise, proof red, guard
`coverage` red), and its commit when kept. A try that removed tests shows "−12 tests". Given a run of 40 tries, all 40
rows are shown, even when the run's journal on the page is truncated.

**C3: hidden when there is nothing to show.**
Given a run with no bench score (any build, heal or shape run), then the page has no Experiments tab. Given a tune run
before its baseline, the tab shows "Measuring the baseline…".

## Out of scope

- Charts of the score over time across runs.
- Comparing two tune runs.
