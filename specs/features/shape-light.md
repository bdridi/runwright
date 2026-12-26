# Shape light: Runwright's shaping in a Claude cloud session, on any project

> **Changed on 2026-12-26 (bdridi/runwright#281, `named-rules-and-skills.md`).** The second plugin no longer links `philosophy` nor the skills `ux` and `ddd`: it carries the product and architect skills, and the screens follow the product's core, *The preview*. Where a cloud session gets rules and skills of its own is still to shape.

Source: interactive shaping with the director of 2026-12-09 (`shape-req-9dda`), capability « shape light » (slice a).

## Problem

The director shapes more and more in Claude Code cloud sessions (claude.ai/code). There, `/runwright:shape` cannot
work: it needs the `runwright` CLI (`workspace`, `instructions`, `publish`), the machine's `~/.runwright/` and Orca,
which only exist on the director's machine. Installing the whole plugin for a framing session is heavy and still would
not run. Yet the director wants the same shaping everywhere: on Runwright's own repo, on Orchard, on any project, with
or without Runwright.

## Proposal

A light shaping skill, **shape light**, installable alone in a Claude cloud session, without the rest of the plugin,
the CLI, `~/.runwright/` or Orca. It keeps the logic of `/runwright:shape` (same roles, same method): frame with the
director in direct through the product role, take the architect's advice through a subagent, agree the previews (rule
`ux`), then publish. Only the mechanics change: what `runwright workspace` and `runwright instructions` do, the
session does itself with what a cloud session has (its own branch, git, GitHub).

It reads the project's layers exactly as Runwright resolves them (ADR 0002): for each role, its core, then one method
(the project's `.runwright/roles/<role>.override.md` if any, else the plugin's), then the project's `<role>.md` and
`<role>.extend.md`; the project's philosophy (`.runwright/philosophy/`, `[philosophy] sets`) and its `AGENTS.md`. As
locally, the project layer exists only when `.runwright/config.toml` does: a project without it gets the plugin's
defaults. The machine layer (`~/.runwright/`) does not exist in a cloud
session and is not read: what must hold in the cloud lives in the project.

Shape light is **one skill**, the only one the director installs and starts: it frames, agrees the previews and
publishes. The three features are three steps of building that one skill, not three skills: this one covers the
framing (product and architect), feature `shape-light-publish` the publishing, feature `shape-light-preview` the
previews. The roles it plays (product, architect, and the rule `ux`) are read from the plugin's files, never copied.

## Criteria

**C1: enabled once on the account, shape light starts with one command in any cloud session.**
Given the plugin `runwright-shape` enabled once on the director's claude.ai account (from the public Runwright
marketplace), and a Claude cloud session on any repo where the full Runwright plugin is not installed and no
`runwright` command exists, when the director types `/runwright-shape:shape-light "<request>"`, then the session frames it with the product role, one question at
a time, and writes each feature in `specs/features/<slug>.md` on the session's branch, one commit per feature, without
calling `runwright` and without failing for lack of it.

**C2: the project's layers are read as Runwright reads them.**
Given a project with `.runwright/roles/product.override.md` and `.runwright/roles/architect.extend.md`, when shape
light frames, then the product follows the project's override in place of the plugin's method, and the architect reads
its plugin method then the project's extend, with the order of precedence of ADR 0002. Given a project without
`.runwright/config.toml`, then the plugin's methods and philosophy are read, and nothing is reported missing.

**C3: the architect's advice comes from a subagent that reads the code and the project's architecture.**
Given a framed feature, when the director asks for the technical advice (or the session reaches that step), then a
subagent with the architect role reads the specs, the code, the project's architecture documents and ADRs, and returns
its advice point by point (size `small` or `medium`, slices, *Blocked by*, repos, strategic ADRs); the session shows it
to the director as is, and an ADR it writes is committed on the session's branch.

**C4: the machine layer is never assumed.**
Given a director who has `~/.runwright/roles/product.extend.md` on their machine, when shape light frames in a cloud
session, then that file is not read, and shape light states once, at the start, that only the project's layers apply
in the cloud.

## Glossary

- **shape light** (UI « shape light », code `shape-light`): Runwright's interactive shaping, one skill packaged alone
  to run in a Claude cloud session on any project, without the plugin's CLI, machine or Orca.

## Out of scope

- Building from the cloud: the building still starts from a `ready` issue, through a run on the director's machine.
- A trace of a cloud shaping on the dashboard: no run is recorded.
- The machine layer in the cloud.
- How the skill reaches the cloud session (a plugin of its own, a copy in the project, a clone of the Runwright repo):
  the architect's choice.
