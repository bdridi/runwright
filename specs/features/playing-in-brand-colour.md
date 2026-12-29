# Playing in the brand colour: blue means the developer, no longer "running"

Source: the director, interactive shaping of 2026-12-29 (`shape-req-05c7`), agreed on a preview.

## Problem

The run's journey colours an agent by its role, and the developer is blue. "Running" is blue too: on the card of
`code` being played, a blue droid stands in a blue outline and nothing tells the role from the state.

## Proposal

The role colours stay (architect teal, developer blue, reviewer orange, product purple, diagnoser pink). The state
**running** (a run) and **playing** (a step) takes the **brand colour**, the logo's raspberry, everywhere the studio
shows it: the "Running" mark of a run, the running counts, the step being played in a run's progress bars and on its
journey, the "worked on now" mark, and the dock's "Sailing" mark, which shares that colour today. Blue is then only
the developer's.

Red stays what went wrong (failed, played and not ok): the brand colour and the red must stay told apart, and never
by the colour alone: every mark keeps its word or its shape.

## Criteria

**C1: running is in the brand colour.** `@playing-in-brand-colour-C1`
Given a live run in the list of runs, on the Fleet and on its page, then its "Running" mark, the segment of the step
being played in its progress bar and that step on its journey are in the brand colour, in the light and in the dark
theme, and none of them is blue. Given the machine sailing, the dock's "Sailing" mark is in the brand colour.

**C2: red and the brand colour are told apart.** `@playing-in-brand-colour-C2`
Given a list holding a running run and a failed run, then their marks read "Running" and "Failed" and differ in
colour. Given a greyscale screenshot, the two still differ by their words, and on a journey a step being played and a
step played and not ok differ by their marks.

## Out of scope

- The role colours and the other state colours (orange needs a decision, green done, grey parked, red failed).
- The family colours of the Runs bars.
- The top menu of the studio.

## Glossary

- **playing colour** (UI: no label): the colour of what is running or being played, the brand's; code name `run`
  (the studio's existing state colour).
