# Spike: the architect checks a hypothesis with throwaway code, on its own branch, and reports on the issue

Source: the director, interactive shaping of 2026-12-09 (`shape-req-4936`), before the first public version.

## Problem

Some questions cannot be settled by reading: "can we set three issue fields in one GraphQL call?", "does Orca keep a
terminal alive across a reboot?". Today nothing answers them before shaping or building. The issue type `Spike`
exists (`runwright file-issue --type Spike`) but no workflow plays it, and the architect "writes spikes" only on
paper. So a feature gets shaped on a guess, or the guess is checked by hand, outside Runwright, with no trace.

## Proposal

A **spike** is an issue of type `Spike` that holds one hypothesis to check by writing code. Set `ready`, it starts the
plugin's new workflow **`spike`**: the **architect alone**, in a worktree, writes the least throwaway code that settles
the hypothesis and commits it on the run's branch. The run **pushes that branch, never opens a pull request and never
merges it**: the branch is the proof. No proof command, no review, no gate: the trust level changes nothing.

The architect's report is posted on the Spike, which is then closed. Its first line gives the **outcome**:
`confirmed`, `refuted` or `inconclusive`. When the spike brings out a structural choice, the architect writes it as a
**proposed ADR** on the spike's branch, never in `docs/` on the default branch: the shaping that takes the spike over
adopts it (numbers it, accepts, amends or rejects it).

The report, posted on the issue in English:

```
Outcome: confirmed | refuted | inconclusive — the reason in one line
Hypothesis    the bet, restated
Tried         what was written and run, in a few lines
Result        what was observed (numbers, errors, limits), and what it means for the shaping
Branch        the link to the pushed branch
Proposed ADR  the link to the file on the branch, with its decision in one line (only when there is one)
```

This feature is the spike played on its own, launched by hand (a Spike filed `ready` from a chat with the first-mate
or from a session on the target project). Linking it to an Opportunity is `spike-from-a-source`.

## Criteria

**C1: a ready Spike starts `spike`.**
Given Spike #95 « Can the three Runwright fields be set in one GraphQL call? » with Size `small`, when the director sets
it `ready`, then `runwright next` prints `launched spike-95-… (spike: triggers ready.Spike, plugin)` (the Spike cell
wins over `ready.*.small`), and `config --effective --issue 95` names `spike`.

**C2: the branch is pushed, never merged.**
Given that run finished, then the run's branch is on origin with the architect's commits, no pull request was opened
for it, the default branch is unchanged, and the run's worktree is removed.

**C3: the report gives the outcome and closes the Spike.**
Given that run finished, then #95 has one comment whose first line, right after the run's result, is
`Outcome: confirmed — …` (or `refuted`, `inconclusive`), with the sections Hypothesis, Tried, Result and Branch, #95
carries the label `outcome:confirmed` and no other `outcome:*` label, and #95 is closed. Given a report whose data has no outcome, or one outside the three, the run escalates with the reason
(`outcome 'x' is not one of confirmed, refuted, inconclusive`), posts no report and no label, and #95 stays open.

**C4: a structural choice becomes a proposed ADR on the branch.**
Given a spike whose result shapes the architecture, then the branch holds `docs/adr/spike-95-<slug>.md` with the status
`Proposed`, the report has a Proposed ADR section linking it, and no ADR is added to the default branch.

## Glossary

- **spike** (issue type `Spike`, workflow `spike`, UI « Spike »): a hypothesis checked by the architect with throwaway
  code on its own branch, pushed and never merged, reported on its issue.
- **outcome** (`outcome`, UI « Outcome »): a spike's conclusion, one of `confirmed`, `refuted`, `inconclusive`.
- **proposed ADR** (UI « Proposed ADR »): an ADR written by a spike on its branch, status `Proposed`, numbered and
  decided only by the shaping that takes it over.

## Out of scope

- A product hypothesis (evidence from users): no code proves it, `qualify` studies it.
- A spike over several repos: one repo per spike; two repos, two spikes.
- Reworking a Spike: it is closed when it ends; to go further, file a new Spike.
- Cleaning up spike branches: they stay, they are the proof.
- Linking the Spike to the Opportunity it serves, and the first-mate's part: `spike-from-a-source`.

## Also updated

- The architect's core: the spike perimeter (throwaway code only on the run's branch, never pushed by the architect,
  the report format, the proposed ADR), an explicit exception to « never production code ».
- The report's Branch link is written by the architect from the remote and the run's branch name; the run pushes
  before it posts the report, so the link works when it appears.
- The glossary (vision §10) and the workflows table of `docs/architecture.md`.
