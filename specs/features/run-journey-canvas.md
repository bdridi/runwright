# Run journey canvas: a run reads as a workflow, one line of typed nodes

Source: the director, interactive shaping of 2026-12-29 (`shape-req-05c7`), agreed on a preview.

## Problem

On a run's page the journey is a strip of small boxes that wraps on two lines: nothing links a box to the next, and a
step played by an agent, by a script or held by a gate differs only by a grey word. It is pretty, it does not read as a
workflow.

## Proposal

The journey becomes a **canvas**, the main piece of the run's page: the steps of the workflow as large cards on **one
line**, wired one to the next, from where the run started to "merged". The line is wider than the page: it scrolls
sideways and opens on the step being played. A **mini-map** above it shows the whole workflow and which part is on
screen.

- **A card** gives the kind of the step, its name, who plays it, its state, on a run of several repos one line per repo
  with its state in words, "step 7 of 15" and the time spent.
- **Three kinds, told by the icon and the word, never by the colour alone**: an **agent** is a droid in a round tile,
  in the colour of its role, and reads "an agent in the developer role"; a **script** is chevrons in a square grey
  tile and reads "runs without an agent"; a **gate** is a door in an arch-shaped amber tile and reads "your call or
  the policy", or what the policy did ("skipped by the policy").
- **Role colours** are the former page's: architect teal, developer blue, reviewer orange, product purple, diagnoser
  pink. They colour the droid's tile and the word "agent", nothing else. The card's outline says the state: green
  played, the playing colour for the step being played (`specs/features/studio-title-and-playing-colour.md`), red played and
  not ok, dashed to come.
- **The step being played** pulses and the wire that leads to it flows. A step played off the workflow's nominal path
  keeps its "off the path" mark, where it was played, as today.
- A run that is not live opens on the step it stopped on; a done run opens on its last step.

The "Step by step" table and the "Detours" panel under the journey do not change. The returns and the questions drawn
on the canvas are `specs/features/run-journey-returns-and-questions.md`.

## Criteria

**C1: one wired line, opened on the step being played.** `@run-journey-canvas-C1`
Given a live `build` run of bakery on two repos (specs, web), started from issue #42, whose 7th step `proof` is being
played on specs, when the director opens the run, then the journey shows its 15 steps as cards on one line, in the
workflow's order, each wired to the next, between "started from issue #42" and "merged"; the card of `proof` is on
screen without scrolling, outlined in the playing colour, and reads "step 7 of 15", "specs playing", "web to come"; the
six cards before it carry the played mark and the eight after it are dashed. Given the same run done, then the line
opens on `home_cleanup`, its last step.

**C2: the kind of a step is read without the colour.** `@run-journey-canvas-C2`
Given that run, then `code` shows a droid in a blue tile, the word "agent" and "an agent in the developer role";
`plan` a droid in a teal tile and "architect"; `review` a droid in an orange tile and "reviewer"; `proof` chevrons in
a grey square tile, the word "script" and "runs without an agent"; `plan_gate` a door in an amber arch-shaped tile,
the word "gate" and "skipped by the policy"; `merge_gate`, still to come, "your call or the policy". Given a greyscale
screenshot, an agent, a script and a gate still differ by their icon and their word.

**C3: the mini-map says where one is and takes there.** `@run-journey-canvas-C3`
Given that run on a 1280 px screen, then above the line the mini-map shows one point per step (round for an agent,
square for a script, arched for a gate), filled by its state, and a frame around the points whose cards are on
screen. When the director clicks the point of `merge_gate`, then its card comes on screen and the frame moves. When
they click the "back to the step being played" button, then the card of `proof` is on screen again.

**C4: a phone, and reduced motion.** `@run-journey-canvas-C4`
Given a 390 px screen, then the same steps are one vertical chain in the same order, wired downwards, with no mini-map
and no sideways scroll; the header names the step being played and a tap on it brings its card on screen. Given the
system setting "reduce motion", then the card being played does not pulse and no wire flows, on any screen.

## Out of scope

- The top menu of the studio, the run's header, its facts and its other tabs (Timeline, Reports, Cost).
- The "Step by step" table and the "Detours" panel, which stay as they are.
- The returns and the questions on the canvas (`specs/features/run-journey-returns-and-questions.md`).
- A workflow shown in the Shipyard: only a run's journey changes.
- Dragging, zooming or rearranging the canvas.

## Glossary

- **canvas** (UI: the "Journey" panel of a run): a run's steps as wired cards on one line; code name `canvas`.
- **mini-map** (UI: no label): the whole workflow in small above the canvas; code name `minimap`.
- **kind** of a step (UI: "agent", "script", "gate"): who plays it; the workflow's own `kind` (`role`, `action`, `gate`).
