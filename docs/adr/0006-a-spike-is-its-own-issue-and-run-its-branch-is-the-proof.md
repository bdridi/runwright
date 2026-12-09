# ADR 0006: a spike is its own issue and run; its branch is the proof, pushed and never merged

Status: proposed (shaping `shape-req-4936`, 2026-12-09); accepted when its specs merge.
Features: `spike`, `spike-from-a-source`.

## Context

Some questions are settled only by running code (a GitHub API limit, an Orca behaviour). The issue type `Spike` exists
but no workflow plays it, and a `qualify` verdict `not yet` names a missing proof that is often technical. Two designs
were weighed:

- **A, spike on the Opportunity.** After a `not yet`, one or N spikes run on the Opportunity issue itself, entered by
  a new director status (`"<status>.Opportunity" = "spike"`), and their result re-triggers `qualify`.
- **B, spike as its own issue.** A `Spike` issue set `ready` starts the `spike` workflow; it may name its source
  issue, which gets a one-line comment when the spike ends; the director then sets the source `rework`.

A collides with three mechanisms already shipped:

1. `rework` replays the issue's last run (`rework.*` → `last`, `rework.replayed`): after a spike on the Opportunity,
   a `rework` would replay the spike, not `qualify`. Working around it with a cell `"rework.Opportunity" = "qualify"`
   would in turn forbid reworking a spike.
2. One issue has one branch (`actions._branch_name`: `runwright/<issue>-<slug>`): N spikes on the same Opportunity
   would share it, one after the other, indistinguishable.
3. A rework's instruction is the comments posted since the issue's last run ended (`rework.instruction_after_last_run`):
   after spike 2, spike 1's result is no longer in it.

A also adds a status that says nothing new: an Opportunity waiting for a proof is already `qualified` with
`verdict:not-yet`, its Proof section naming what is missing.

## Decision

1. **A spike is its own issue and its own run.** An issue of type `Spike` holds one hypothesis; set `ready`, it starts
   the plugin's `spike` workflow (`"ready.Spike" = "spike"`, which wins over `ready.*.<size>`). N spikes are N Spike
   issues, each with its run, its branch and its report, played in parallel within the lanes. No new status.
2. **Its branch is the proof: pushed, never merged.** The architect alone writes throwaway code on the run's branch,
   one repo per spike; the run pushes it, opens no pull request, merges nothing, runs no proof, review or gate, and
   removes the worktree. The branch is never deleted by Runwright: it is the evidence the report links.
3. **The report closes the spike.** Its first line is the outcome (`confirmed`, `refuted`, `inconclusive`); a missing
   or unknown outcome escalates before anything is posted. The report is commented on the Spike, which is then closed.
4. **Its decisions are proposed ADRs on the branch.** A structural choice the spike brings out is written as
   `docs/adr/spike-<issue>-<slug>.md`, status `Proposed`, on the spike's branch only, never on the default branch and
   without a number (a number taken on an unmerged branch would collide with one merged meanwhile). The shaping that
   takes the spike over adopts it: numbers it, accepts, amends or rejects it. A spike never accepts an ADR.
5. **The source is told, the director decides.** A Spike may name its source (block key `source`); when it ends, the
   source gets one line, `Spiked in #<n>: <outcome> — <branch link>`, like `Shaped into #<n>` after a shaping. Nothing
   re-qualifies by itself: the director sets the source `rework`, and since its last run is still `qualify`, `qualify`
   plays again with the « Spiked in… » lines in its instruction (ADR 0001, decision 5), unchanged.

## Consequences

- The engine and its budget do not change: one workflow file, one trigger cell, small actions in `actions.py` (check
  the outcome, comment the source, close the issue), prompt and skill changes.
- The architect's core gains an explicit exception to « never production code »: throwaway code, only on a spike
  run's branch, which the run pushes, never the architect.
- Spike branches pile up on origin. That is accepted: they are cheap and they are the proof; pruning them is a later
  decision.
- A hypothesis over several repos takes several spikes: a run's report is its last one, a multi-repo spike would lose
  the first repo's.
- Reworking the source while one of its spikes still runs re-qualifies without that result; the first-mate warns
  before setting `rework`.
