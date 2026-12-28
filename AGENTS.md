# Runwright — repository rules

The vision is in `docs/vision.md`, **the contract between modules in `docs/architecture.md`** (read it before
coding), what is shipped in `plugins/runwright/release.md`.

## Where things live

- `plugins/runwright/` is the plugin, exactly as a user receives it, and the only copy of its code: develop there
  (`runwright/`, `bin/`, `config/`, `skills/`, `workflows/`). Below, a path such as `runwright/engine.py` is relative
  to that folder.
- `plugins/runwright-shape/` is shape light, a plugin of its own: its manifest, its skill, and links to
  `plugins/runwright/`.
- Put in a plugin's folder only what it needs to run. Tests, specs, docs, screenshots, change fragments and release
  tools stay outside. A plugin reads no file above its folder.
- The version (`plugins/runwright/.claude-plugin/plugin.json`) and the notes (`plugins/runwright/release.md`) are
  written by the release only, never by hand.
- Never move or rename a plugin's folder without a plan: the marketplace `bdridi/agent-plugins` points at it (ADR 0012).

## Vocabulary

Everywhere: director, first-mate, captain, mission, charter, run, monitor, shaping / building, slice, gate, action,
dashboard; roles product, architect, developer, diagnoser, reviewer; trust levels (`trust`) `full`, `review`,
`supervised`.

## Shaping

While shaping, never edit production code, tests or config and never create a branch of your own: a statement of what should be done is a decision to frame, not an order to build. Building starts only from a `ready` issue, through a run.

## Code

- Python 3.15, standard library only. Tests: `python3 -m unittest discover -s tests`.
- The code of `runwright/` and `bin/runwright` stays runnable under Python 3.11, the Python of a cloud session where
  shape light runs the resolver (ADR 0005): no newer syntax nor standard library module.
- A module has a single purpose. A public function reads like a story: named steps, a single level of abstraction;
  the details go down into well-named private functions. Readability beats cleverness.
- The engine (`runwright/engine.py`) imports neither `runwright.adapters` nor GitHub nor tmux.
- **The engine's budget is a signal, not a constraint to work around.** The run is `runwright/engine.py` plus every
  module written for it (`units.py`, `escalations.py`, `finish.py`…): its size is counted over the whole
  (`tests/test_engine_budget.py`). Target ~400 lines, ceiling 500. When we get close to it, **we stop and simplify**:
  we do not move pieces out into a new module, we do not pack the code (long lines, several statements per line,
  abbreviated names). A special case (a mode, a session type, a workflow) never enters the engine: it is a node, an
  action, a config policy, a routing rule or an adapter. If a feature does not fit without growing the engine, we say
  so and revisit the design before coding.
- Everything is in English: displayed messages (errors, refusals, reports, help), release notes, the plugin's
  documentation, docstrings, comments, identifiers and test names.
- A setting of `config/default.toml` is written as one key line (or a value on several indented lines), its comment
  at the end of the line then on the indented lines that follow: the commented config file copies it as is. A setting
  that only makes sense for the whole machine is declared machine-only; it does not go into a project's file.
- Every port has a `fake` adapter; tests never touch the real GitHub; real tmux only on a throwaway
  socket, real git only in temporary folders.
- The skill of a role or an agent (`skills/<skill>/SKILL.md`) is its **core**: everything another node or the engine
  reads (scope, git rights, `ask` / `report`, end, gates, charter, trust, formats another role reads back). Its way of
  working, the **method**, is in `skills/<skill>/method.md`, which a layer can replace or complete: a mechanism never
  goes into it (ADR 0002).

## Versions

A PR writes neither `plugins/runwright/.claude-plugin/plugin.json` nor `plugins/runwright/release.md`: it adds a fragment
`changes/<fix|feat>-<issue>-<slug>.md` (its note, in English; see `changes/README.md`). On merge to `main`, the GitHub
workflow `release` cuts the version (patch, or minor if there is a `feat`), writes it at the top of
`plugins/runwright/release.md`, commits it, tags it `vX.Y.Z`, and publishes the GitHub release.
