# Dock fleet: the dock band shows the runs at sea and the issues waiting to start

Source: the director, interactive shaping of 2026-12-09 (`shape-req-9cfc`), agreed on a preview (first idea, a harbour with a quay, refused; this one agreed).

## Problem

The dock band shows one decorative boat, whatever the machine is doing. It says "Sailing" but not what sails: which runs
are live, how far they went, what waits to start, which project they belong to.

## Proposal

The sea of the band becomes the picture of the fleet, under the existing words and buttons:

- **A boat per live run**, escalated runs included (they wait on a decision, they are still at sea). It sails on the sea; the
  further right it is, the further along its run: distinct nodes done over the workflow's nodes (a run whose progress is
  unknown sits at the start of the sea). It moves a little at each refresh. When the run ends (done, parked, abandoned,
  failed) its boat is gone.
- **A boat per issue in "Ready, waiting to start"** (the same list as the table of `specs/features/waiting-runs-table.md`), anchored: moored one after another on the far left, each with its
  anchor dropped in the water. Past four, a "+N". The boats at sea sail after them.
- **One colour per project**, the same at sea and at anchor, taken from a fixed palette in the order of the project
  registry (no blue: the sea is); a project outside the registry gets a neutral grey. Hovering a boat shows its project, its issue and its workflow.
- The words say the numbers: "Sailing · 4 runs at sea · 3 waiting" (nothing about the waiting is said while the queue is unknown).
- On a phone the sea has no room: one coloured dot per live run and "⚓ N" for the waiting ones.

## Criteria

**C1: runs at sea.**
Given the busy-machine state (4 live runs on 3 projects, at 18 %, 35 %, 62 % and 85 % of their workflow), then four
boats sail, ordered left to right by progress, and the two runs of the same project share their colour. Given one of
them ends, on the next refresh its boat is gone.

**C2: waiting to start.**
Given 3 issues in "Ready, waiting to start", then three boats are anchored in a row on the far left, each with
its anchor, coloured by project, and the band reads "· 3 waiting". Given 9 waiting, then four are anchored followed by
"+5". Given an issue gets a lane, on the next refresh its anchored boat is gone and a boat sails for its run.

**C3: nothing carried by colour alone.**
Given a greyscale screenshot, a boat at sea and an anchored boat differ by the anchor, and the words give both counts.
Hovering a boat gives its project, issue and workflow as text.

**C4: reduced motion and phone.**
Given the system setting "reduce motion", then no boat bobs or moves between refreshes. Given a 390 px screen, the sea is
replaced by one dot per live run and "⚓ N"; the existing words and buttons keep working.

## Out of scope

- The number of lanes, how a ready issue is chosen to start.
- The dock's behaviour and its two endpoints; the docking and docked looks (they keep their drawings).
- The table of the waiting issues, which this feature depends on (`specs/features/waiting-runs-table.md`).

## Glossary

- **fleet** (UI: the boats of the band): live runs and waiting issues as boats.
- **anchored** (UI: "waiting"): an issue of "Ready, waiting to start".

## Preview

Agreed with the director on 2026-12-09 (`specs/features/dock-fleet/`): `desktop-and-phone-states.png` and its 2x version show every state at
desktop (1180 px) and phone (390 px): `busy-machine`, `one-run`, `empty-sea`, `crowded-harbour`, `docking`. The fake-data states and the
page that draws them: `specs/features/dock-fleet/preview-states-and-build.py` (throwaway; it reads the real stylesheet and the real boat drawing of the dashboard).
