# Studio title and playing colour: the page is named "Runwright studio", and blue means the developer

Source: the director, interactive shaping of 2026-12-29 (`shape-req-05c7`). Architect's advice taken the same day.

## Problem

The page is the studio, the release notes and the vision call it so, and its top bar still reads "Runwright".

The run's journey colours an agent by its role, and the developer is blue. "Running" is blue too: on the card of
`code` being played, a blue droid stands in a blue outline and nothing tells the role from the state.

## Proposal

**The title.** Beside the logo the name reads **"Runwright studio"**, "studio" in a lighter weight; the browser tab is titled
"Runwright studio" too. Nothing else of the top bar changes: the product picker, Portfolio, the four areas with their
icons, the dock, the settings and the theme stay where and as they are.

**The playing colour.** The role colours stay (architect teal, developer blue, reviewer orange, product purple, diagnoser pink). The state
**running** (a run) and **playing** (a step) takes the **brand colour**, the logo's raspberry, everywhere the studio
shows it: the "Running" mark of a run, the running counts, the step being played in a run's progress bars and on its
journey, the "worked on now" mark, and the dock's "Sailing" mark, which shares that colour today. Blue is then only
the developer's.

Red stays what went wrong (failed, played and not ok): the brand colour and the red must stay told apart, and never
by the colour alone: every mark keeps its word or its shape.

## Criteria

**C1: the name.** `@studio-title-and-playing-colour-C1`
Given any page of the studio on a 1280 px screen, then the top bar starts with the logo followed by "Runwright
studio", and the browser tab reads "Runwright studio". When the director clicks it, then the Portfolio opens, as
today.

**C2: the rest of the top bar is untouched.** `@studio-title-and-playing-colour-C2`
Given the same screen, then the product picker, Portfolio, Radar, Compass, Factory and Pulse with their icons and
their "soon" marks, the dock chip, the settings and the theme button are in the same order as before. Given a width
where the name is hidden today (a phone, a narrow window), it is hidden the same way and the logo alone remains.

**C3: running is in the brand colour.** `@studio-title-and-playing-colour-C3`
Given a live run in the list of runs, on the Fleet and on its page, then its "Running" mark, the segment of the step
being played in its progress bar and that step on its journey are in the brand colour, in the light and in the dark
theme, and none of them is blue. Given the machine sailing, the dock's "Sailing" mark is in the brand colour.

**C4: red and the brand colour are told apart.** `@studio-title-and-playing-colour-C4`
Given a list holding a running run and a failed run, then their marks read "Running" and "Failed" and differ in
colour. Given a greyscale screenshot, the two still differ by their words, and on a journey a step being played and a
step played and not ok differ by their marks.

## Out of scope

- The menu, its entries, its icons and its order.
- The site's name and the plugin's name.
- The role colours and the other state colours (orange needs a decision, green done, grey parked, red failed).
- The family colours of the Runs bars.

## Glossary

- **studio** (UI: "Runwright studio"): the control tower's page, served by `runwright dashboard`; code name `studio`.
- **playing colour** (UI: no label): the colour of what is running or being played, the brand's; it is the studio's
  existing state colour `run`, no new word.
