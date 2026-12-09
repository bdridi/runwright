# Machine workflows: a workflow written once for every project of the machine

Source: the director, interactive shaping of 2026-12-09 (`shape-req-eca2`), the Shipyard capability.

## Problem

A workflow lives in two places only: the plugin's (`workflows/`) and a project's (`<project>/.runwright/workflows/`).
A director who wants the same custom workflow on all their projects has to copy its YAML into each one and keep the
copies in step. Roles and the philosophy already have a machine layer (`~/.runwright/`); workflows do not.

## Proposal

A third layer, **machine**: `~/.runwright/workflows/<name>.yaml`. Workflows resolve by name in the order
**plugin < machine < project**, as the other layers do: a machine workflow replaces the plugin's of the same name, a
project workflow replaces both. Everything that finds a workflow by name finds the machine ones: a launch, the
`[triggers]` table, a mission's allowed workflows, the run's page graph, `runwright workflows` and the doctor.

## Criteria

**C1: a machine workflow is launched like any other.**
Given `~/.runwright/workflows/review-only.yaml` (valid, `name: review-only`) and no project with that name, when the
director runs `runwright launch review-only --project flownest --issue 12`, then the run starts on that workflow. A
`[triggers]` cell `"ready.Task.small" = "review-only"` routes to it, and `runwright doctor` does not report it as an
unknown workflow.

**C2: plugin < machine < project.**
Given a `build.yaml` in `~/.runwright/workflows/` and none in the project, then a `build` launch plays the machine's
`build`. Given also a `build.yaml` in the project's `.runwright/workflows/`, then the project's wins for that project,
and the machine's still wins for the other projects.

**C3: each workflow says its layer.**
Given the three layers, when the director runs `runwright workflows`, then each line names its layer
(`build: ok (building, input: issue) [machine, overrides plugin] ...`), and an invalid machine workflow prints
`INVALID` with its file and line, and the command exits 1. `runwright doctor` checks the machine workflows once in the
machine's section, with the fix `fix ~/.runwright/workflows/<name>.yaml`.

**C4: a machine workflow uses only the plugin's and the machine's blocks.**
Given a machine workflow whose node uses the action `reindex`, declared only in `flownest`'s `[actions.reindex]`, then
`runwright doctor` reports it `failing` in the machine's section (`unknown action 'reindex' in node 'index'`, fix: move it
to the project's `.runwright/workflows/` or declare the action in `~/.runwright/config.toml`), and so does
`runwright workflows`, from any project. A workflow shared by every project never depends on one of them.

**C5: no folder, no change.**
Given no `~/.runwright/workflows/` folder, then every command behaves as today and none creates the folder.

## Out of scope

- Writing a machine workflow from the dashboard (`shipyard-workflow-editor`).
- A mission layer of workflows (orders that ship their own YAML).

## Glossary

- **layer of a workflow** (`plugin`, `machine`, `project`; UI the same words): where its YAML file lives. The higher
  layer wins on a shared name; the lower one is **overridden**.
