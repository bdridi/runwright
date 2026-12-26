# A run records the instructions it ran under

> **Changed on 2026-12-26 (bdridi/runwright#281, `named-rules-and-skills.md`).** The fingerprint no longer lists `<layer>:philosophy/...` files nor the guides `ddd` and `ux`; it lists what the config names for each role, as `named:<role>/rules/<id>.md` and `named:<role>/skills/<name>/SKILL.md`.

Source: bdridi/runwright#112 (capability « philosophy of the director », slice c), interactive shaping with the
director of 2026-12-07 (`shape-req-1b42`).

## Problem

An agent's behaviour comes from text: the plugin's skills, the machine's and the project's role files, the project's
`AGENTS.md` (and, with the next features, role methods and the director's philosophy). When that text changes, nothing
records it. A run that behaves differently from last week's cannot be traced to a change in its instructions, and the
coming evaluation (how much a philosophy or a role method changes rejections, reworks, interventions) has no data to
start from.

## Proposal

At launch, a run records the **instructions fingerprint**: one hash per effective instruction file (its path and the
hash of its content) and one hash of the whole set. The content of each distinct version of a file is kept once, so two
periods can later be compared file by file. Ships first and alone: a baseline before the philosophy changes anything.

The effective instruction files are: the plugin's skills of the project's `[roles]` and every common-rule skill
(`tdd`, `bdd`, `ddd`, `clean-code`, `ux`), the role files of the machine and of the project, and the `AGENTS.md` of
every repo of the project. Each path is named by its layer (`plugin:skills/developer/SKILL.md`,
`machine:roles/developer.md`, `project:AGENTS.md`), never by its place on disk, so an upgrade that changes no file keeps
the fingerprint. The features that add instruction files (role methods, overrides and extends, the philosophy) add them
to the fingerprint.

## Criteria

**C1: a run's start carries the fingerprint.**
Given the project `runwright` with `~/.runwright/roles/developer.md` and its `AGENTS.md`, when the director launches
`build` on an issue, then the run's `run_started` event carries a fingerprint (one hash) and the list of its files,
each with its path and its hash, among them `machine:roles/developer.md` and the home repo's `AGENTS.md`. Given a
plugin upgrade that changes none of these files, then the next run's fingerprint is unchanged.

**C2: no change, same fingerprint; one change, one file differs.**
Given two `build` runs launched on the project with no instruction file edited between them, then their fingerprints
are identical. Given the director edits `~/.runwright/roles/developer.md` between two runs, then their fingerprints
differ, and in their file lists only the hash of `~/.runwright/roles/developer.md` differs.

**C3: each version's content is kept once.**
Given those two runs, then both versions of `~/.runwright/roles/developer.md` can be read back from the base by their
hash. Given ten runs launched with no change, then that file's content is stored once, not ten times.

**C4: every way a run starts records it.**
Given an interactive shaping (`runwright workspace`) and a run launched by the first-mate on a trigger
(`runwright launch`), then each `run_started` carries the fingerprint as in C1.

## Glossary

- **instructions fingerprint** (`instructions` in `run_started`, UI « instructions fingerprint »): the hash of the
  effective instruction files a run starts with, and the hash of each of them.

## Out of scope

- A file edited while the run is live: the fingerprint is the one at launch.
- Reading or comparing fingerprints (a dashboard view, a report, metrics per fingerprint): the evaluation opportunity.
- The reviewer's ids of broken rules: feature `default-philosophy`.
