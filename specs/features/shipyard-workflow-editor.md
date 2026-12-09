# Shipyard editor: write a workflow, see its graph and its validity live, save it

Source: the director, interactive shaping of 2026-12-09 (`shape-req-eca2`), the Shipyard capability.

## Problem

Writing a workflow means editing YAML blind: the director learns it is wrong at `runwright workflows` or at a refused
launch, and sees its shape only once a run plays it. Adapting a plugin workflow means copying its file by hand into the
right folder.

## Proposal

In **Shipyard › Workflows**, three ways into an **editor**: **New workflow** (an empty skeleton), **Duplicate** (on any
workflow, of any layer) and **Edit** (machine and project workflows only, never the plugin's). The editor shows the
graph, full width, above the YAML, with the validity, both refreshed as the director types, with the
validator `runwright workflows` uses (the project's roles and actions).

**Save** writes the file in the layer chosen: **machine** (`~/.runwright/workflows/<name>.yaml`, for every project)
or **project** (`<project>/.runwright/workflows/<name>.yaml`, in the project's home folder). The dashboard writes the
file and nothing else: **it never commits, never pushes, never calls GitHub**. Committing a project workflow is the
director's gesture.

The name of a workflow is its file's name: what `[triggers]`, a mission's orders and past runs refer to. Editing never
renames; renaming is duplicating under the new name, then deleting the old one.

## Criteria

**C1: three ways in.**
Given `acme/orchard` chosen, when the director clicks **Duplicate** on the plugin's `build`, then the editor opens
with its YAML, the name `build-copy` (`build-copy-2` if `build-copy` exists in any layer) which they may change, and
the layer to choose (machine or project `orchard`). **New workflow** opens a valid skeleton (`start`, one role node,
`done`) named `new-workflow`. **Edit** shows on machine and project workflows only; a plugin workflow has **Duplicate**
and no **Edit**. In the editor of an existing workflow, the name is shown, not editable. A name is lowercase letters, digits and
hyphens, starts with a letter or a digit, 64 characters at most, and is not `last`; otherwise « a workflow name is
lowercase letters, digits and hyphens (e.g. review-only) » and Save stays disabled.

**C2: graph and validity, live.**
When the director changes `rejected: { next: code, max: 2 }` to `next: coder` in the editor, then within a second the
validity reads « invalid » with `node 'review': unknown target node 'coder'` and its line marked, and the graph keeps
its last valid drawing, greyed, with « Last valid graph ». When they fix it, then « valid » and the graph redraws, the
back transitions dashed as in the Shipyard's view (`shipyard-workflows`, C3).

**C3: save, and its refusals.**
**Save** is disabled while the workflow is invalid. Given a valid `build-copy` and the layer project, when the director
saves, then `orchard/.runwright/workflows/build-copy.yaml` holds exactly the editor's text, the workflow appears under
Project with « uncommitted: commit it to share it », and nothing is committed. A saved project workflow is used by this
machine's next launch at once, before any commit. Given the name `build` and the layer project, then before saving the
page says « overrides the plugin's build in orchard » and asks to confirm; with the layer machine, « overrides the
plugin's build in every project that has no build of its own »; a project save over a machine workflow, « overrides
the machine's review-only in orchard ». Given a
name that already exists in the chosen layer (outside its own Edit), then saving is refused: « a project workflow named
build-copy already exists ». The YAML's `name:` must match the name chosen, or the editor says so and Save stays
disabled.

**C4: editing a workflow that live runs use.**
Given `review-only` (machine) and 2 live runs that use it (running, waiting, escalated or parked), when the director
saves an edit, then the page first says « 2 live runs use review-only: they take the new version when they resume »,
names them with their links, and asks to confirm. Given no live run, then no warning. Leaving the editor with unsaved
changes asks « Discard your changes? ». Given the file changed on disk since the editor opened it (edited in an IDE, a
`git pull`), then saving is refused: « review-only changed on disk since you opened it: reload it », and the editor
keeps the director's text.

## Out of scope

- Committing, pushing or opening a pull request for a project workflow.
- Deleting a workflow (`shipyard-workflow-delete`).
- A visual editor (drawing nodes and arrows): the YAML stays the source; the graph is its preview.
- Two people editing the same file at once.

## Preview

Agreed with the director on 2026-12-09 (`specs/features/shipyard/`): `desktop-5-editor-invalid.png`, `desktop-6-editor-override.png`, `desktop-7-editor-live-runs.png`,
`desktop-8-editor-changed-on-disk.png`, `phone-390x664-3-editor-invalid.png`. States: `editor-invalid`,
`editor-override`, `editor-live-runs`, `editor-changed`. The graph sits full width above the YAML.

Preview code and fake-data states (shared by the six Shipyard features): `specs/features/shipyard/preview-reference.diff`
(the preview's change to `runwright/dashboard/index.html`: take its markup and CSS, never apply it as is: its live check
runs in JavaScript where the real one is the server's, ADR 0005) and `specs/features/shipyard/states.js` (`?state=`).
