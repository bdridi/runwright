# A role's method can be overridden or extended without touching its core

> **Changed on 2026-12-26 (bdridi/runwright#281, `named-rules-and-skills.md`).** The core, the method, the overrides and the extends are unchanged. A core no longer lists meditations by moment: it holds the five values, and a role reads the rules and skills its config names, after its role files.

Source: bdridi/runwright#112 (capability « philosophy of the director », slice a), interactive shaping with the
director of 2026-12-07 (`shape-req-1b42`).

## Problem

A role's behaviour is one block of text. Runwright's mechanics (perimeter, git rights, `ask` / `report`, finish, the
`[Cn]` commit format the reviewer reads) sit in the same skill as the director's way of working (the developer's TDD
loop, how a review is handled). The only customisation today, `<role>.md` on the machine then the project, can only add
text: nobody can replace a role's method, and a custom file that contradicts a mechanic is ambiguous, since the prompt
only says the files « add to your skill ».

## Proposal

Every role has two parts:

- **core**: fixed by Runwright, never overridden. Anything another node or the engine consumes is core: perimeter, git
  rights, `ask` / `report`, finish, gates, charters, trust, the formats another role reads (the `[Cn]` commit).
- **method**: the built-in way of working, shipped by the plugin, that a layer may replace or extend.

Each layer (machine `~/.runwright/roles/`, project `.runwright/roles/`) may hold `<role>.override.md` (replaces the
method) and `<role>.extend.md` (adds to it). The effective method is the override of the strongest layer that has one,
otherwise the plugin's method; then the extends, from the weakest layer to the strongest. Today's `<role>.md` is read
as an extend, so nothing breaks. The prompt states once the order of precedence: the core, and the charters, gates and
trust the run enforces, always win; then the project, then the machine, then the plugin.

Roles concerned: product, architect, developer, diagnoser, reviewer, and the first-mate and captain agents (which read
the same files on every wake).

## Criteria

**C1: with no custom file, the split only moves text.**
Given no file in `~/.runwright/roles/` nor in the project's `.runwright/roles/`, when a developer turn starts, then it
reads the developer core and the plugin's developer method. Apart from one line of the core naming its method, every
sentence of today's developer skill sits, unchanged, in exactly one of the two, and they share no heading (the reviewer
checks it on the diff, `git diff --color-moved`). The prompt names the method's file and states no precedence. The same
holds for every role and for the first-mate and the captain.

**C2: an override replaces the method, extends add to it, layer by layer; `<role>.md` is an extend.**
Given a project `.runwright/roles/developer.override.md` and a machine `~/.runwright/roles/developer.extend.md`, when a
developer turn starts, then its prompt gives the developer core, then the project override in place of the plugin's
method, then the machine extend, and states the order of precedence. Given a machine and a project
`developer.override.md`, then only the project's is read. Given only `~/.runwright/roles/developer.md` (written before
this feature), then it is read after the plugin's method, as an extend.

**C3: the first-mate and the captain read the same resolution.**
Given a machine `~/.runwright/roles/captain.extend.md`, then `runwright instructions --role captain --project P` prints
the captain's core, the plugin's captain method, then that file, with the order of precedence. The first-mate and the
captain run this command on every wake instead of naming paths; the first-mate gets the project layer of the project
of the message it is handling.

**C4: doctor checks the structure, never the prose.**
Given a project `.runwright/roles/reviewer.override.md` with a heading `## Finish` (a heading of the reviewer's core),
then `runwright doctor` warns that an override cannot redefine the core section `Finish`. Given a file
`.runwright/roles/developer.replace.md`, then `doctor` warns of an unknown suffix (`.override.md`, `.extend.md` or
`.md`). Given both `developer.md` and `developer.extend.md` in one layer, then `doctor` warns to merge them. A file
whose sentences contradict the core is not flagged.

The files a role reads (methods, overrides, extends) count in the instructions fingerprint (feature
`instructions-fingerprint`).

## Glossary

- **core** (role core, UI « core »): the part of a role fixed by Runwright, never overridden; whatever another node or
  the engine consumes.
- **method** (UI « method »): a role's built-in way of working, shipped by the plugin, that a layer may override or
  extend.
- **override** (`<role>.override.md`, UI « override »): a layer's file that replaces a role's method.
- **extend** (`<role>.extend.md`, UI « extend »): a layer's file added to a role's method; `<role>.md` is read as one.
- `runwright instructions --role <role> [--project P]`: prints what a turn of that role reads, resolved layer by layer
  (used by the first-mate, the captain and `/runwright:shape`).

## Out of scope

- The mission layer: the layers stop at the project.
- Judging whether an override's prose contradicts the core: `doctor` checks headings and file names only.
- The director's philosophy: features `director-philosophy` and `default-philosophy`.
- Rewriting the methods themselves: the split moves today's text, it does not edit it.
