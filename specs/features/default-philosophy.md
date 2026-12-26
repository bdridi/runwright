# The default philosophy is extracted from today's skills, and the reviewer names the rules a branch broke

> **Replaced on 2026-12-26 by `named-rules-and-skills.md` (bdridi/runwright#281).** Runwright ships bare: the plugin holds no values file, rule, meditation or set any more, `philosophy/` folders and `[philosophy] sets` are no longer read (`runwright doctor` says so), and a role reads the rules and skills its config names. The five values are in each role's core. What follows is kept as the history of the feature.

Source: bdridi/runwright#112 (capability « philosophy of the director », slice b2), interactive shaping with the
director of 2026-12-07 (`shape-req-1b42`).

## Problem

Once the philosophy exists (feature `director-philosophy`), the plugin's layer holds only meditations. The practices
the director already wrote live in whole skills (`tdd`, `bdd`, `ddd`, `clean-code`, `ux`) and in the role methods: an
agent loads a skill or not, and nobody can name the one practice a branch broke. A project picks its common rules in
`AGENTS.md` prose, which no code can read, so turning them into rules could silently drop a project's TDD.

## Proposal

The plugin's default philosophy is **extracted** from today's skills, not written anew: their checkable practices become
identified rules, **moved, never copied** (the method keeps the role's steps, the rule holds the practice). A rule taken
from a common rule belongs to its **set** (front matter `set: tdd`) and applies only to a project whose config lists the
set: `[philosophy] sets = ["tdd", "clean-code"]`, written by `/runwright:init-project`. `tdd`, `bdd` and `clean-code`
are fully replaced by their sets; `ddd` and `ux` keep their design guidance as skills and lose only their checkable
practices. The reviewer always gets the `clean-code` set, as today. The director edits the content later, in a separate
task.

With identified rules, a rejecting reviewer names the rules it finds broken, as data: the first measure of what the
philosophy changes.

## Criteria

**C1: the practices move into rules.**
Given a project whose config lists `tdd`, when a developer turn starts, then it reads `R-red-test`, and the text of that
practice is gone from both the `tdd` skill and the developer method. The `tdd`, `bdd` and `clean-code` skills are
gone, replaced by their sets; `ddd` and `ux` remain as skills, without the practices now held by rules.

**C2: a project uses the sets its config lists.**
Given a project with `[philosophy] sets = ["clean-code"]`, then its developer reads no rule of the set `tdd`, and its
reviewer reads the `clean-code` rules. Given a project whose `AGENTS.md` names `tdd` and whose `[philosophy] sets`
lacks it, then `runwright doctor` warns to add `tdd` to `[philosophy] sets`. Given a new project, then
`/runwright:init-project` writes `[philosophy] sets` from the rules the director chooses.

**C3: the reviewer names the rules a branch broke.**
Given a branch whose developer silenced a red test, when the reviewer rejects it, then its report carries
`rules_broken: ["R-red-test"]` as data and names the rule in its text, and the `worker_report` event of that review
round keeps `rules_broken`. A review that breaks no rule has no `rules_broken`.

The extracted rules count in the instructions fingerprint (feature `instructions-fingerprint`).

## Glossary

- **set** (`set` in a rule's front matter, `[philosophy] sets` in config, UI « rule set »): the rules taken from one
  common rule (`tdd`, `bdd`, `ddd`, `clean-code`, `ux`); a project uses the sets its config lists.
- **rules broken** (`rules_broken` in a review's data, UI « rules broken »): the ids of the rules a rejecting review
  finds broken.

## Out of scope

- Rewriting the extracted content: the director edits it in a separate task.
- Upgrading existing projects' configs automatically: `doctor` says what to add.
- Metrics per rule: the evaluation opportunity.
