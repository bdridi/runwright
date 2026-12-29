# Runs, live bars and status filters: a bar per family, a colour per status

Source: the director, interactive shaping of 2026-12-29 (`shape-req-05c7`), agreed on a preview.

## Problem

On the Runs page, the first band is a row of loose buttons ("2 Running", "SHAPING 1", "shape 1"): it does not read as
what is running. The former page had a bar per family. Under it, the quick filters are all the same grey: the status
they filter has a colour everywhere else.

## Proposal

**The live band** holds, left to right:

- **"Needs a decision"** with its count, orange as soon as one run waits; a click lists these runs.
- **One bar per family, Building then Shaping**: its title, "3 / 10 lanes on the machine", and one cell per lane. A
  taken cell is in the family's colour (teal for Building, purple for Shaping), in one shade per workflow; a free cell
  is empty. Under the bar, the key: each workflow with a live run, its shade and its count ("build 1", "heal 2"), then
  "7 free". A click on a workflow's key filters the list on that workflow; a click on the family's title filters on the
  family. With a product selected, the bars are that product's lanes ("lanes of bakery").

**The quick filters** each carry a dot in the colour of their status: the playing colour for Running
(`specs/features/playing-in-brand-colour.md`), orange for Needs a decision, grey for Parked, green for Done, red for
Failed; All has none. The chosen filter is filled with its colour; the others stay plain with their dot. "With
choices" is set apart, dashed: it is not a status.

The Family and Workflow lists, the search and the list of runs do not change.

## Criteria

**C1: a bar per family.** `@runs-live-bars-and-status-filters-C1`
Given a machine of 10 building lanes and 10 shaping lanes, three live building runs (one `build`, two `heal`), one
live `shape` and one run waiting on the director, then the band reads "1 Needs a decision" in orange, "Building 3 /
10" over ten cells of which three are teal (one in a shade, two in another) with the key "build 1", "heal 2", "7
free", and "Shaping 1 / 10" over ten cells of which one is purple with "shape 1", "9 free". Given no live run, both
bars are empty, their keys read "10 free" and "Needs a decision" is plain with "0".

**C2: the band filters the list.** `@runs-live-bars-and-status-filters-C2`
Given that state, when the director clicks "heal 2", then the list holds the runs of `heal` only and the Workflow
list reads "heal"; when they click "Building", then the list holds the building runs and the Family list reads
"building"; when they click "Needs a decision", then the list holds the one run that waits and that quick filter is
the chosen one.

**C3: a colour per status.** `@runs-live-bars-and-status-filters-C3`
Given the Runs page, then the quick filters read All, Running, Needs a decision, Parked, Done, Failed, each with its
count, and all but All start with a dot: the playing colour, orange, grey, green, red. When the director chooses
"Failed", then that filter is filled in red and the others are plain. Given a greyscale screenshot, the chosen filter
still differs from the others and every filter keeps its words and its count.

**C4: one product, and a phone.** `@runs-live-bars-and-status-filters-C4`
Given bakery selected, with 1 building lane and 2 shaping lanes, then the bars read "Building 1 / 1 lanes of bakery"
and "Shaping 0 / 2 lanes of bakery". Given a 390 px screen, then "Needs a decision" and the two bars are stacked, the
quick filters stay on one row that scrolls sideways, and every filter and every key is a touch target at least 44 px
high.

## Out of scope

- The Fleet's own gauges and lanes.
- New filters, saved filters, sorting the list.
- The Issue column of the list (`specs/features/runs-issue-column.md`).
- The top menu of the studio.

## Glossary

No new word.
