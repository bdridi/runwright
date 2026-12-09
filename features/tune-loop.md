# Tune: measured experiments, keep or revert, one PR

Source: the director, interactive shaping of 2026-12-09 (`shape-req-9747`), reshaping #94 after its `not yet` verdict.

## Problem

A target that a command scores in minutes (a test suite's duration, p95 latency, bundle size, an eval score) is
improved by hand: change, measure, compare, revert, repeat. The loop is mechanical; only the hypothesis needs
judgement. Runwright already splits work that way (an agent proposes, Python measures and decides), but offers no
workflow for it.

Why now: Runwright goes public (landing page, open repo). A stranger needs to see an agent factory that does more than
build issues, and to be able to run it on their own project. #94's verdict asked for one real kept gain first: that
proof is #tune-runwright-proof, and the launch waits for it.

## Proposal

A built-in workflow **`tune`**, shipped in the plugin and documented for any project. It comes with a built-in role
**`experimenter`**. The project declares its **bench** (a command that prints the score) and, optionally, its
**guards** (checks that must not regress, such as test count or coverage).

1. The run takes the **baseline** first: the bench on the base, before any change.
2. Each **try**: the experimenter proposes one hypothesis and applies it as one commit. The run then runs the proof,
   the guards and the bench, and **keeps** or **reverts** it.
3. The run ends when the experimenter says **converged**, and publishes one PR holding only the kept commits, one per
   hypothesis, with the experiment table in its body.

Words (code name / UI wording): `tune` / "Tune" (the workflow); `experimenter` / "Experimenter" (the role);
`try` / "Try" (one hypothesis measured); `baseline` / "Baseline"; `kept` / "Kept", `reverted` / "Reverted";
`bench` / "Bench"; `guard` / "Guard"; `converged` / "Converged".

## Criteria

**C1: baseline first, then one hypothesis per try, never the same one twice.**
Given a project whose config declares a bench, when the director runs `runwright launch tune #N`, then the run's
journal first shows the baseline (the bench's score on the base, with its spread), before any change. Then come the
tries, each with its hypothesis in one line. The experimenter reads the log of past tries (hypothesis, score, kept or
reverted, why), so a reverted hypothesis is never proposed again in the same run.

**C2: a try is kept only if it is green, guarded and better than noise.**
A try is kept only when its proof is green, every guard holds against the base, and its score beats the best kept
score by more than the bench's measured spread. Any other try is reverted: it leaves no commit, and the next try starts
from the best kept state, not from the reverted one. Example: baseline 84.7 s ± 1.2 s; a try at 83.9 s is reverted
(within the noise); a try at 71.0 s with one guard red is reverted (guard); a try at 71.0 s, green, all guards
holding, is kept.

**C3: the end: converged, capped, or nothing gained.**
When the experimenter returns `converged`, the run publishes one PR: one commit per kept hypothesis, and in its body the
table (baseline, every try with its hypothesis, score, kept or reverted and why, the final gain in %). A try that
removes tests is its own hypothesis, removes nothing else, and names for each removed test the test that covers the
same behaviour; the table flags it ("−12 tests"). Past the cap on tries, the run escalates to the director instead of
publishing. A run with no kept try publishes no PR and reports "no gain above noise" with the table.

**C4: a stranger can run it.**
Given a project with no bench declared, when the director runs `runwright launch tune #N`, then the launch is refused
with a message that names what to declare and points to the docs. The plugin's docs (getting started) describe `tune`:
the bench, the guards, the cap, "one tune run at a time per machine" (another run's load skews the bench), and an
example on a test suite's duration.

## Out of scope

- The dashboard's Experiments tab (#tune-experiments-tab).
- Tuning Runwright itself (#tune-runwright-proof).
- A lane or an exclusive mode for benches: the docs say one tune run at a time per machine.
- Targets that need real users (pricing, conversion).
- Mutation testing as a guard.
