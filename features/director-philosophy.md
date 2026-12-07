# The director's philosophy: values, rules and meditations every agent applies

Source: bdridi/runwright#112 (capability « philosophy of the director », slice b1), interactive shaping with the
director of 2026-12-07 (`shape-req-1b42`).

## Problem

The director's values (how software is built here, how agents work with them) have no place every agent reads. They are
copied into role files and drift; `/runwright:shape` and its architect subagent read none of them. Loading everything
into every prompt is not an answer either: context is the scarce resource (#45).

## Proposal

The **philosophy** is the director's fingerprint on the factory, written as markdown, in layers: plugin (the default
philosophy) < machine (`~/.runwright/philosophy/`) < project (`.runwright/philosophy/`). Three kinds of text, each
injected its own way:

- **values** (`values.md`): what matters and in which order. Always read, in full.
- **rules** (`rules/<id>.md`, e.g. `R-red-test`): concrete, checkable practices. Front matter `roles` (absent: every
  agent; it may name `first-mate` and `captain`) and `off: true` (a stronger layer removes a weaker layer's rule of the
  same id). A role reads only its rules. A stronger layer's rule replaces a weaker one with the same id.
- **meditations** (`meditations/<id>.md`): an aphorism and its reason, in the spirit of Marcus Aurelius' *Meditations*,
  adapted to agent work. Front matter `line` (one line) and `when` (the moments it serves: `start`, `scope`, `ask`,
  `blocked`, `red`, `report`). The prompt lists them grouped by moment, path and line only; the role's core tells the
  agent to open a moment's meditations when it reaches that moment.

Precedence: the core first (with the charters, gates and trust the run enforces), then the layer (project > machine >
plugin; the project's `AGENTS.md` counts at the project layer), then, inside a layer, the kind (role file > rule >
value > meditation). A project that does not do TDD is never made to by a machine rule.

This feature ships the mechanism and, in the plugin layer, the seed meditations: `dichotomy-of-control` (ask, scope),
`amor-fati` (red), `premeditatio-malorum` (start), `obstacle-is-the-way` (blocked), `view-from-above` (scope),
`tidy-first` (start, scope), `not-true-not-said` (report), `memento-mori` (report), `evening-review` (report). The
default values and rules, extracted from today's skills, are feature `default-philosophy`.

## Criteria

**C1: each kind is injected its own way.**
Given an effective philosophy with one value, a rule `R-review-batch` with `roles: [reviewer]`, a rule `R-red-test`
with no `roles`, and a meditation `amor-fati` with `when: [red]`, when a developer turn starts, then its prompt contains
the value and `R-red-test` (with its id), does not contain `R-review-batch`, and lists `amor-fati` under `red` as its
path and its line only. Given every layer empty, the plugin's included, the prompt has no philosophy section.

**C2: layers merge by id.**
Given a machine rule `R-red-test` and a project rule `R-red-test`, then a role of that project reads the project's.
Given a project `rules/R-red-test.md` with `off: true`, then no role reads `R-red-test` on that project, and the other
projects still do.

**C3: every agent reads the same philosophy.**
Given a machine philosophy, then `runwright instructions --role <agent> --project P` prints the same philosophy section
as a role turn of P would get, for any role and for `first-mate` and `captain`. The first-mate and the captain read it
on every wake through that command, and `/runwright:shape` reads it in the director's session and points its architect
subagent to it, together with the architect's role files (the reviewer checks the skill text).

**C4: doctor checks the philosophy's structure.**
Given a rule with no id in its file name, a meditation with an unknown `when` (`later`), a meditation with no `line`,
or more meditations than the cap, then `runwright doctor` warns about each, naming the file.

The philosophy's files count in the instructions fingerprint (feature `instructions-fingerprint`).

## Glossary

- **philosophy** (`philosophy/`, UI « the director's philosophy »): the director's values, rules and meditations, in
  layers plugin < machine < project, that every agent applies.
- **value** (`values.md`, UI « value »): what matters and in which order; always read.
- **rule** (`rules/<id>.md`, UI « rule »): an identified, checkable practice of the philosophy, filtered by role.
- **meditation** (`meditations/<id>.md`, UI « meditation »): an aphorism and its reason, listed by moment, opened when
  the agent reaches that moment.
- **moment** (`when`, UI « moment »): a point of a role's work where a meditation applies: `start`, `scope`, `ask`,
  `blocked`, `red`, `report`.

## Out of scope

- The mission layer: the layers stop at the project.
- The default values and rules, and the reviewer's `rules_broken`: feature `default-philosophy`.
- The examen loop (end-of-run retro, the first-mate proposing a rule from repeated corrections): its own opportunity,
  filed once the philosophy and `instructions-fingerprint` are live.
- Evaluating a philosophy's effect (metrics per fingerprint, per rule): its own opportunity.
- A UI to edit the philosophy.
