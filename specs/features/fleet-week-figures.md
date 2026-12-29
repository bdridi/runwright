# Fleet week figures: one line says how the factory did over the last 7 days

Source: the director, interactive shaping of 2026-12-29 (`shape-req-05c7`), agreed on a preview.

## Problem

The Fleet says what happens now: the decisions asked, the lanes, what waits. Nothing says whether the factory runs
well: how much it delivered, how often it needed the director, how long a build takes, what it cost.

## Proposal

Between the "Factory" title and the rest of the Fleet, one panel titled "The last 7 days · all products" (or the
selected product's name) with four figures, and nothing else: no curve, no comparison, no detail per workflow.

| Figure | Words under it | What it counts |
|---|---|---|
| 42 | runs finished | the runs that ended done or failed in the last 7 days |
| 81 % | arrived without you · 34 of 42 | among them, the done runs during which no decision was asked of the director |
| 23 min | median time of a build | the median duration of the done runs of the building family, among them |
| $96.40 | spent · open the Costs | what the Costs page gives for the same 7 days and the same scope |

A click on the cost opens Platform · Costs.

## Criteria

**C1: four figures for the whole factory.** `@fleet-week-figures-C1`
Given no product selected and, over the last 7 days, 42 runs ended (40 done, 2 failed), 34 of the done ones without
any decision asked of the director, a median of 23 minutes for the done building runs and $96.40 spent, then the Fleet
shows under "Factory" a panel "The last 7 days · all products" reading "42 runs finished", "81 % arrived without you ·
34 of 42", "23 min median time of a build" and "$96.40 spent". A run that ended 8 days ago counts in none of them.

**C2: one product.** `@fleet-week-figures-C2`
Given bakery selected, with 31 runs ended, 26 of them done without the director, a median build of 19 minutes and
$61.75 spent, then the panel is titled "The last 7 days · bakery" and reads 31, "84 % … 26 of 31", "19 min" and
"$61.75".

**C3: nothing finished.** `@fleet-week-figures-C3`
Given no run ended in the last 7 days, then the panel reads "0 runs finished", "—" for the share and for the median,
and the amount spent, "$0.00" when nothing was spent. Given runs ended but none of the building family, the median
reads "—".

**C4: the cost leads to the Costs, and a phone.** `@fleet-week-figures-C4`
When the director clicks the amount, then Platform · Costs opens. Given a 390 px screen, then the four figures stand
two by two, the title above them.

## Out of scope

- Any other period, a curve, a trend against the week before, a split per workflow or per role.
- The Portfolio's cards and the Costs page.
- The top menu of the studio.

## Glossary

- **arrived without you** (UI: "arrived without you"): a done run during which no decision was asked of the director;
  code name `unattended`.
