# Fleet week figures: one line says how the factory did over the last 7 days

Source: the director, interactive shaping of 2026-12-29 (`shape-req-05c7`), agreed on a preview. Architect's advice taken the same day.

## Problem

The Fleet says what happens now: the decisions asked, the lanes, what waits. Nothing says whether the factory runs
well: how much it delivered, how often it needed the director, how long a build takes, what it cost.

## Proposal

Between the "Factory" title and the rest of the Fleet, one panel titled "The last 7 days · all products" (or the
selected product's name) with four figures, and nothing else: no curve, no comparison, no detail per workflow.

| Figure | Words under it | What it counts |
|---|---|---|
| 42 | runs finished | the runs that ended done or failed in the period |
| 81 % | arrived without you · 34 of 42 | among them, the done runs with no escalation held by the director and no gate parked for them; never a live shaping |
| 23 min | median time of a build | the median, from start to end, waits included, the machine's sleep left out, of the done runs of the building family among them |
| $96.40 | spent · open the Costs | the cost of the period: for the whole factory what the Costs page gives for its week; for a product, its runs and its captain |

The period is the Costs page's week: today and the six days before. A run belongs to the day it ended.

A live shaping (`/runwright:shape`, held by the director in their own session) is a finished run, but it never arrived
without them: they were there from start to end.

A click on the cost opens Platform · Costs. The Costs card of the Platform overview, which counted the steering twice
(today, this week and this month), is corrected with it: the two screens give the same amount for the week.

What the first-mate passes on to the director by hand is recorded nowhere: "arrived without you" may flatter.

## Criteria

**C1: four figures for the whole factory.** `@fleet-week-figures-C1`
Given no product selected and, over the last 7 days, 42 runs ended (40 done, 2 failed), 34 of the done ones without
any decision asked of the director, a median of 23 minutes for the done building runs and $96.40 spent, then the Fleet
shows under "Factory" a panel "The last 7 days · all products" reading "42 runs finished", "81 % arrived without you ·
34 of 42", "23 min median time of a build" and "$96.40 spent". A run that ended 8 days ago counts in none of them. A done run that was escalated to the director
once, or whose merge gate was parked for them, is finished but did not arrive without them; one the first-mate
unblocked alone did. A live shaping that ended done is finished but did not arrive without them.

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
two by two, the title above them. Given $90.00 spent by the runs and $6.40 by the steering over the last 7 days, all of
it today, then the Fleet reads "$96.40" and the Costs card of the Platform overview reads "$96.40" for today, this week
and this month, not "$102.80".

## Out of scope

- Any other period, a curve, a trend against the week before, a split per workflow or per role.
- The Portfolio's cards and the Costs page. On the Platform overview, anything but the amounts of the Costs card.
- The top menu of the studio.

## Glossary

- **arrived without you** (UI: "arrived without you"): a done run during which no decision was asked of the director,
  a live shaping never being one; code name `unattended`.
