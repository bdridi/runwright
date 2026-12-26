# ADR 0002: an agent's instructions are resolved once, in layers, and fingerprinted by content

Status: proposed (shaping `shape-req-1b42`, bdridi/runwright#112, 2026-12-07); accepted when its specs merge.
Features: `instructions-fingerprint`, `role-core-and-method`, `director-philosophy`.

## Context

What an agent reads besides its prompt is found in three places that do not agree: `roles.instruction_files` (machine
then project `<role>.md`, for run roles only), the first-mate and captain skills (which name the same paths in prose),
and `/runwright:shape` (which reads none). The three features add methods, overrides, extends and a layered philosophy,
and a fingerprint of all of it. Built by three runs, they need one contract, or each re-invents the list. The run is at
497 lines of its 500-line ceiling.

## Decisions

1. **One resolver.** A new module `runwright/instructions.py` (not imported by `engine.py`; `roles.py` reads it) gives,
   for a project and a role or agent, the ordered list of effective instruction files, weakest first ("the later one
   wins"), each tagged with its layer and kind. It is the only source for `roles.prompt`, the fingerprint, `doctor`
   and a CLI command `runwright instructions --role <role|first-mate|captain> [--project <alias>]`, which prints what
   a role turn's prompt would say. The first-mate, captain and `/runwright:shape` run that command instead of naming
   paths in their skills.
2. **Layers stop at the project.** plugin < machine (`runwright_home()`) < project (`<project>/.runwright/`). The
   first-mate is a machine agent: its project layer is the project of the message it is acting on (`--project`),
   none otherwise. A captain and a run role: always their project.
3. **Where the plugin's text lives.** A role's core stays `skills/<skill>/SKILL.md` (a skill loads whole); its method
   is `skills/<skill>/method.md`, named by absolute path in the prompt. The path is resolved from the plugin copy the
   CLI runs from, which is the copy whose skills Claude Code loads (the launcher picks it). The plugin's default
   philosophy lives in `philosophy/` at the plugin root, outside `skills/`, so Claude Code never loads it as a skill.
   A role whose `skill` names no plugin `method.md` has no plugin method.
4. **The fingerprint names files by layer, not by place.** `run_started` carries `instructions = {hash, files: [{path,
   hash}]}`, with `path` as `<layer>:<path inside the layer>` (`plugin:skills/developer/SKILL.md`,
   `machine:roles/developer.md`, `project:AGENTS.md`) and `hash` the sha256 of the content. The set's hash is over the
   sorted (path, hash) pairs. A plugin upgrade that leaves a file unchanged leaves its hash unchanged, since the
   plugin's install folder (which carries the version) is never hashed. It is computed where `run_started` is
   written outside the engine: `launch._start` and `workspace._record`.
5. **Texts are kept by content in the event store.** A new table (`instruction_texts(hash TEXT PRIMARY KEY, content
   TEXT)`, one migration) with two port methods, one that keeps a text (a no-op when its hash is known) and one that
   reads it back. The SQLite fake on `:memory:` serves the tests; the journal and its texts live and travel together
   in `runwright.db`.
6. **The engine does not grow.** Only `worker_report` changes: it journals the report's `data` as it is (for every
   role, not for the reviewer alone), in the line that already logs it; `rules_broken` reaches the journal that way.

## Consequences

- `tests/test_engine_budget.py` stays at its current count; `instructions.py` is not a satellite (the engine never
  imports it).
- `docs/architecture.md` §5 (roles), §7 (the table) and §8 (the command) are rewritten by the features that change
  them, in that order: fingerprint, role core and method, philosophy.
- Out of this ADR: the front matter's syntax, the config key that lists a project's common-rule sets, and the cap on
  the meditation list; each is decided in its feature's plan.

## Amendments

- 2026-12-26, shaping of #281 (`named-rules-and-skills`): the config names, per role, rules and skills that live
  outside the three layers (`[roles.<role>] rules` and `skills`, `[skills] paths`).
  - **Still one resolver.** A new module, `runwright/named.py`, turns what the config names into files (the skills, the
    rules, and what could not be read), importing neither `instructions.py` nor `philosophy.py`. `roles.prompt`,
    `instructions.describe`, the fingerprint, `doctor` and the launch all read it; none walks a folder itself. The
    engine does not import it.
  - **Decision 4, extended.** Such a file has no layer, and its place on the disk is never written. Its fingerprint
    path is `named:<role>/rules/<id>.md` or `named:<role>/skills/<name>/SKILL.md`. The role is part of the path because
    two roles may name different files with one id, and because who reads a rule is now said by the config alone: moving
    a rule from one role to another must change the fingerprint. A file two roles name is therefore listed twice, with
    one hash, and its text is kept once. Of a skill, only its `SKILL.md` is hashed.
  - **What a launch could not read is journaled**: `run_started` carries `unread`, one line per entry, beside
    `instructions` and only when there is one. `runwright launch` and `runwright next` print it from there, so a run
    the first-mate starts on a trigger says it as well as one the director launches.
- 2026-12-26, building of #281 as a whole (director's word, one pull request):
  - **The agents are named rules and skills too**, in `[agents.first-mate]` and `[agents.captain]`, resolved by the same
    `named.py` and read through `runwright instructions`. Decision 2 holds for the role files; for what the config
    names, the first-mate stops at the machine: `named.py` reads the machine's config alone for it, whatever the
    project of the message it handles, since it serves every project. What an agent reads is not in a run's
    fingerprint.
  - **The philosophy is gone** (it replaces decision 3's last sentence and the feature `director-philosophy`): no
    `philosophy/` layer, no `runwright/philosophy.py`, no `[philosophy] sets`, no guide skill counted in the fingerprint.
    The plugin ships bare; the five values, the numbering of criteria and the preview's mechanics are in the roles'
    cores, which are fingerprinted as before. `runwright doctor` reports a `philosophy/` folder or a `[philosophy]`
    table left in a layer; nothing rewrites a director's files.
  - **The example harness is data, not code**: `config/example.toml` holds the rules and skills of a public harness per
    role, and `config_file.py` writes those values, commented, where it would write an empty default. Runwright reads
    nothing from it at run time.
  - **Not carried out**: the note of the first amendment, « a named rule takes the place of a philosophy rule of the
    same id », had no object once both landed together.
