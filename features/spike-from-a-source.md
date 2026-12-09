# Spike from a source: an Opportunity waiting for a proof gets its spikes, then is qualified again

Source: the director, interactive shaping of 2026-12-09 (`shape-req-4936`). Blocked by `spike`.

## Problem

A `qualify` verdict `not yet` names the missing proof, and often that proof is technical: the kind a spike gives.
Nothing links the two. The director has to write the Spike by hand, nothing tells the Opportunity what the spike
found, and the re-qualification does not know the spike exists.

## Proposal

A Spike may name its **source**, the issue it serves (`Source: #90`). When the spike ends, it posts one line on the
source: `Spiked in #95: refuted — <branch link>`. An Opportunity can have several spikes, each its own Spike issue,
run and branch, played in parallel.

No new status: an Opportunity waiting for a proof is `qualified` with `verdict:not-yet`. Once its spikes are done, the
director sets it `rework`: `qualify` plays again (it was the Opportunity's last run), its instruction holds the
« Spiked in… » lines, and it reads the spikes' reports before its new verdict.

The first-mate carries it: after a `not yet`, it offers to file a Spike for the missing proof, and files it on the
director's word. « spike #90 » or « spike: <a hypothesis> » in a chat with the first-mate files one too.

## Criteria

**C1: the spike reports on its source.**
Given Spike #95 filed with the source #90, when its run ends with the outcome `refuted`, then #90 has one new comment
`Spiked in #95: refuted — <branch link>` and #90's status and labels are unchanged. Given a Spike with no source, no
other issue is commented.

**C2: rework re-qualifies with the spikes.**
Given Opportunity #90 `qualified` with `verdict:not-yet` and Spikes #95 (`refuted`) and #96 (`confirmed`) ended on it,
when the director sets #90 `rework`, then `qualify` starts again on #90, and its new report names #95 and #96 with
their outcomes and weighs them in its Value and Proof sections; #90 ends `qualified` with its new `verdict:*` label.

**C3: the first-mate offers and files the spike.**
Given the first-mate relays #90's verdict `not yet — no proof that one GraphQL call sets three fields`, then its message
to the director offers to file a Spike for that proof. When the director answers yes, a Spike is filed `ready` with
the label `filed-by:first-mate`, the source #90 and that hypothesis in its body, and `spike` starts on it. Given
« spike: Orca keeps a terminal alive across a reboot » with no source, a Spike is filed `ready` with no source.

**C4: no rework while a spike still runs.**
Given Spike #96 on #90 still running, when the director asks the first-mate to rework #90, then the first-mate answers
`#96 is still running on #90: rework now, without its result?` and sets #90 `rework` only on the director's yes.

## Glossary

- **source** (block key `source` in the issue's ```` ```toml # runwright ```` block, UI « Source: #90 »): the issue a
  Spike serves; it receives the « Spiked in… » line. The first-mate writes it in the body it files, no new flag.

## Out of scope

- A new status (« spike needed »): `qualified` + `verdict:not-yet` already says it.
- Spiking on the Opportunity itself (its own branch, its own run): rejected, see ADR 0006.
- Automatic re-qualification when the last spike ends: the director sets `rework`.
- A source other than an Opportunity is allowed (a Feature, a Task) and gets its « Spiked in… » line, nothing more.

## Also updated

- `qualify.yaml`: on a rework whose instruction names spikes, read their reports.
- The first-mate and captain skills: the offer after `not yet`, « spike #n » and « spike: … », the warning of C4.
- The glossary (vision §10) and `docs/architecture.md` (the block key `source`).
