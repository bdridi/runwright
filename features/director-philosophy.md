# The director's philosophy: values, rules and meditations every agent applies

Source: bdridi/runwright#112 (capability « philosophy of the director », slice b), interactive shaping with the
director of 2026-12-07 (`shape-req-1b42`).

## Problem

The director's values (how software is built here, how agents work with them) have no place every agent reads. They are
copied into role files and drift; `/runwright:shape` and its architect subagent read none of them; the common rules
(`tdd`, `bdd`, `ddd`, `clean-code`) are whole skills an agent loads or not, with no way to name one practice it broke.
Loading everything into every prompt is not an answer either: context is the scarce resource (#45).

## Proposal

The **philosophy** is the director's fingerprint on the factory, written as markdown, in layers: plugin (the default
philosophy) < machine (`~/.runwright/philosophy/`) < project (`.runwright/philosophy/`). Three kinds of text, each
injected its own way:

- **values** (`values.md`): what matters and in which order. Always read, in full.
- **rules** (`rules/<id>.md`, e.g. `R-red-test`): concrete, checkable practices. Front matter `roles: [...]` (absent:
  every role) and `off: true` (a stronger layer removes a weaker layer's rule of the same id). A role reads only its
  rules. A stronger layer's rule replaces a weaker one with the same id.
- **meditations** (`meditations/<id>.md`): an aphorism and its reason, in the spirit of Marcus Aurelius' *Meditations*,
  adapted to agent work. Front matter `line` (one line) and `when` (the moments it serves: `start`, `scope`, `ask`,
  `blocked`, `red`, `report`). The prompt lists them grouped by moment, path and line only; the role's core tells the
  agent to open a moment's meditations when it reaches that moment.

Precedence: the core first (with the charters, gates and trust the run enforces), then the layer (project > machine >
plugin; the project's `AGENTS.md` counts at the project layer), then, inside a layer, the kind (role file > rule >
value > meditation). A project that does not do TDD is never made to by a machine rule.

**The default philosophy is extracted from today's skills**, not written anew: the checkable practices of `tdd`, `bdd`,
`ddd`, `clean-code` and of the role methods become identified rules (moved, never copied: the method keeps the role's
steps, the rule holds the practice), and the plugin ships a seed of meditations. A plugin rule taken from a common rule
belongs to that rule's set (`set: tdd`) and applies only to a project that lists the set, as today. The director edits
the content later, in a separate task.

Seed meditations: `dichotomy-of-control` (ask, scope), `amor-fati` (red), `premeditatio-malorum` (start),
`obstacle-is-the-way` (blocked), `view-from-above` (scope), `tidy-first` (start, scope), `not-true-not-said`
(report), `memento-mori` (report), `evening-review` (report).

## Criteria

**C1: each kind is injected its own way.**
Given an effective philosophy with one value, a rule `R-review-batch` with `roles: [reviewer]`, a rule `R-red-test`
with no `roles`, and a meditation `amor-fati` with `when: [red]`, when a developer turn starts, then its prompt contains
the value and `R-red-test` (with its id), does not contain `R-review-batch`, and lists `amor-fati` under `red` as its
path and its line only. Given no philosophy at any layer, the prompt has no philosophy section.

**C2: layers merge by id.**
Given a machine rule `R-red-test` and a project rule `R-red-test`, then a role reads the project's. Given a project
`rules/R-red-test.md` with `off: true`, then no role reads `R-red-test` on that project, and the other projects still
do. Given a plugin rule of the set `tdd` and a project whose `AGENTS.md` does not list `tdd`, then no role of that
project reads it.

**C3: every agent reads the same philosophy.**
Given a machine philosophy, then the first-mate and a captain read the effective philosophy on every wake, and
`/runwright:shape` reads it in the director's session and points its architect subagent to it, together with the
architect's role files. What they read is what a role turn of the same project reads.

**C4: the reviewer names the rules it finds broken.**
Given a branch whose developer silenced a red test, when the reviewer rejects it, then its review lists the rule's id
as data (`rules_broken: ["R-red-test"]`) as well as in its text, and the journal keeps it. A review that breaks no rule
has no `rules_broken`.

The philosophy's files count in the instructions fingerprint (feature `instructions-fingerprint`). `runwright doctor`
warns about a rule with no id, an unknown `when`, a meditation with no `line`, and a meditation list longer than its cap.

## Glossary

- **philosophy** (`philosophy/`, UI « the director's philosophy »): the director's values, rules and meditations, in
  layers plugin < machine < project, that every agent applies.
- **value** (`values.md`, UI « value »): what matters and in which order; always read.
- **rule** (`rules/<id>.md`, UI « rule »): an identified, checkable practice of the philosophy, filtered by role. The
  common rules (`tdd`, `bdd`, `ddd`, `clean-code`) become sets of rules.
- **meditation** (`meditations/<id>.md`, UI « meditation »): an aphorism and its reason, listed by moment, opened when
  the agent reaches that moment.
- **moment** (`when`, UI « moment »): a point of a role's work where a meditation applies: `start`, `scope`, `ask`,
  `blocked`, `red`, `report`.

## Out of scope

- The mission layer: the layers stop at the project.
- Writing the philosophy's content: the default is extracted from today's skills, plus the seed meditations; the
  director edits it in a separate task.
- The examen loop (end-of-run retro, the first-mate proposing a rule from repeated corrections): its own opportunity,
  filed once this feature and `instructions-fingerprint` are live.
- Evaluating a philosophy's effect (metrics per fingerprint, per rule): its own opportunity.
- A UI to edit the philosophy.
