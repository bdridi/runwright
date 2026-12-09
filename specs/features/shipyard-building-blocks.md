# Shipyard Building blocks: the actions, roles and results a workflow can use

Source: the director, interactive shaping of 2026-12-09 (`shape-req-eca2`), the Shipyard capability.

## Problem

To write a workflow, the director must know what a node can be: which actions exist (the plugin's and the project's
`[actions.<name>]`), which roles, and which results each one returns (the keys of `on:`). Today this is spread over
`workflow.py`, `config/default.toml`, `docs/architecture.md` and the project's config.

## Proposal

A **Building blocks** tab in the Shipyard, read-only, for the scope chosen in the sidebar:

- **Actions**: the plugin's built-in actions and the project's own (`[actions.<name>] command = "..."`), each with
  what it does, the results it returns (`ok`, `red`, `conflict`, `base_modified`...) and whether it plays
  once per repo or once; a project action shows its command.
- **Roles**: each role of the effective config (`product`, `architect`, `developer`, `diagnoser`, `reviewer`, and the
  project's own), its skill, its model, and its allowed results.
- **Gates and ends**: the node kinds `gate` (results `approve`, `revise`) and `parallel`, and the end nodes `done`,
  `escalate`, `park`.

Nothing is written by hand in the page: a new action or role in the config appears without changing the dashboard.

## Criteria

**C1: the actions.**
Given `acme/orchard` with `[actions.reindex] command = "make reindex"`, when the director opens **Shipyard ›
Building blocks**, then Actions lists the 11 built-in actions (`worktree`, `proof`, `push`, `open_pull_request`,
`wait_ci`, `merge`, `publish_issues`, `comment_report`, `mark_verdict`, `mark_qualified`, `cleanup`), each with one
line on what it does and its results, then `reindex` under « Project » with `make reindex`. Given *All projects*, then
the built-in actions only.

**C2: the roles and their results.**
Then Roles lists the five roles with their skill, model and results (e.g. `reviewer · sonnet · approved, rejected,
escalate`), each value as the effective config resolves it for that project; a role the project overrides says
« project ».

**C3: gates and ends.**
Then a last block shows `gate` (`approve`, `revise`), `parallel`, and `done`, `escalate`, `park` with one line each.

## Out of scope

- Dragging a block into the editor.
- Editing a role or an action.

## Preview

Agreed with the director on 2026-12-09 (`specs/features/shipyard/`): `desktop-11-building-blocks.png`. State: `blocks`. Its texts are fake data: the real ones come from the source.

Preview code and fake-data states (shared by the six Shipyard features): `specs/features/shipyard/preview-reference.diff`
(the preview's change to `runwright/dashboard/index.html`: take its markup and CSS, never apply it as is: its live check
runs in JavaScript where the real one is the server's, ADR 0005) and `specs/features/shipyard/states.js` (`?state=`).
