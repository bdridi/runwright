# Shipyard: see every workflow, its YAML, its graph and whether it is valid

Source: the director, interactive shaping of 2026-12-09 (`shape-req-eca2`), the Shipyard capability.

## Problem

The director sees a workflow only as a YAML file in a folder, or once a run plays it (the run's page graph). Nothing
says which workflows a project can launch, where each one comes from, which one overrides which, or that a project's
workflow no longer loads: they learn it when a launch is refused or from `runwright workflows` in a terminal.

## Proposal

A new dashboard section, **Shipyard** (menu between Missions and Costs), the place where workflows are seen and built.
This feature brings the section and its first tab, **Workflows**; the other tabs come with their features
(Building blocks, Commands, Capacity).

**Workflows** lists the workflows of the scope chosen in the sidebar, grouped by layer (plugin, machine, project),
each with its family pill (shaping violet, building teal), its input, its description and its validity. A click opens
the workflow: its graph, full width, above its YAML (read-only here); the graph is drawn as the run's page draws it, with no run: every node
idle, forward transitions plain, **back transitions (a `rejected` or `red` that returns to `code`, a `revise`) dashed**
with their `max` (`back ≤2`).

The dashboard only reads the files: it never runs a workflow, never calls GitHub (ADR 0003).

## Criteria

**C1: the list, by layer, for the chosen project.**
Given `acme/orchard` chosen in the sidebar, the 7 plugin workflows, a machine `review-only` and a project `build`,
when the director opens **Shipyard**, then the Workflows tab shows the sections Plugin (7), Machine (1), Project
`orchard` (1); each row shows the name, the family pill, the input (`issue`, `request`, `issue or request`) and the
description. The plugin's `build` reads « overridden by project » (greyed), the project's `build` reads « overrides
plugin ». Given *All projects*, then Plugin and Machine only, and « Choose a project to see its own workflows ».

**C2: validity, with the reason.**
Given a project workflow whose node `review` sends `approved` to an unknown node `ship`, then its row shows an
« invalid » badge (icon and word, never colour alone) and the validator's message with its line
(`line 41: node 'review': unknown target node 'ship'`); every valid row shows « valid ». The verdict is the one `runwright workflows` gives,
with the project's roles and actions (under *All projects*, the machine workflows with the machine's). A message
with no line marks no line.

**C3: the YAML and the graph.**
When the director opens `build`, then they see its YAML as written in the file (comments kept) and its graph: the
nominal path left to right from `home_worktree` to `done`, `review → code` (rejected, max 2) and `proof → code`
(red, max 2) as dashed arches labelled `back ≤2`, end nodes `done`, `escalate`, `park` as on the run's page. An
invalid workflow shows its YAML with the faulty line marked, and « No graph: the workflow does not load » instead of
the graph. The address `#/shipyard/workflows/<layer>/<name>` reopens the same workflow.

**C4: empty states and phone.**
Given a project with no `.runwright/workflows/`, then its section reads « No project workflow: the plugin's and the
machine's apply ». At 390 × 664 the list is one column and the open workflow shows the graph first (scrolls
sideways), the YAML below.

## Out of scope

- Creating, editing, duplicating, deleting (`shipyard-workflow-editor`, `shipyard-workflow-delete`).
- Running or launching a workflow from the Shipyard.
- Showing which runs used a workflow (the Workflows section, the list of runs, does it).

## Glossary

- **Shipyard** (`shipyard`, UI « Shipyard »): the dashboard section where workflows, their building blocks, the
  director's commands and the capacity are seen, and workflows are built. Its tab **Workflows** is about definitions;
  the menu section **Workflows** stays the list of runs.
- **back transition** (UI « back »): a transition to a node earlier on the nominal path (a loop), drawn dashed in the
  Shipyard.

## Preview

Agreed with the director on 2026-12-09 (`specs/features/shipyard/`): `desktop-1-workflows-orchard.png`, `desktop-2-workflows-all-projects.png`, `desktop-3-workflow-open-build.png`,
`wide-build-graph.png`, `desktop-4-workflow-invalid.png`, `desktop-15-workflow-open-dark.png`,
`phone-390x664-1-workflows.png`, `phone-390x664-2-workflow-open.png`. States: `orchard`, `all-projects`,
`workflow-open`, `workflow-invalid`.

Layout agreed: the graph full width above the YAML (a long workflow does not fit half the width), the links to
`escalate` and `park` drawn faint and thin, a tall graph on a phone accepted (a workflow is read and written on a
desktop).

Preview code and fake-data states (shared by the six Shipyard features): `specs/features/shipyard/preview-reference.diff`
(the preview's change to `runwright/dashboard/index.html`: take its markup and CSS, never apply it as is: its live check
runs in JavaScript where the real one is the server's, ADR 0005) and `specs/features/shipyard/states.js` (`?state=`).
