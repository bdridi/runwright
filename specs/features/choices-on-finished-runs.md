# The dashboard says which runs hold choices to read

Source: bdridi/runwright#291, interactive shaping with the director of 2026-12-26 (`shape-req-a516`).
Answers: #291

## Problem

With `product-decides-by-trust`, a finished run may hold choices product made alone, listed in a comment on the issue.
Nothing on the dashboard says so: a finished run reads "Done". The director has to open every issue, or be told by the
first-mate.

## Proposal

A run whose choices are listed carries a mark, finished or waiting at its merge gate: how many, by whom, and a link that opens the comment on GitHub. The mark is on
the run's line in the Workflows list and on the run's page. A filter keeps only the runs with choices, live runs
first, then the most recent. The dashboard points, the text of the choices stays on GitHub.

## Criteria

**C1: a run whose choices are listed says so, finished or not.** `@choices-on-finished-runs-C1`
Given a done run on #41 "Wishlist page" where product made 3 choices, then its line reads "3 choices by product", and so
does its page. Given one choice, it reads "1 choice by product". Given 2 by product and 1 by the director, it reads
"3 choices, 2 by product". Given one choice made by the director only, it reads "1 choice by director". Given a run
waiting at its merge gate with 2 choices by product, it reads "2 choices by product".
One author only is always named: 2 choices by the architect read "2 choices by architect". With several authors, the mark
gives the total, then the share of each one but the director, in this order: product, architect, first-mate, captain;
what is left is the director's. Given 2 by product and 1 by the architect, it reads "3 choices, 2 by product, 1 by
architect"; with 1 more by the director, "4 choices, 2 by product, 1 by architect". Given 1 by the architect and 1 by the
first-mate, it reads "2 choices, 1 by architect, 1 by first-mate".

**C2: the mark opens the comment.** `@choices-on-finished-runs-C2`
Given that mark, when the director clicks it, then the comment listing the choices opens on GitHub, at the comment and
not at the top of the issue.

**C3: nothing to read shows nothing.** `@choices-on-finished-runs-C3`
Given a done run with no choice, or one finished before this feature, then its line and its page are as today, with no
"0 choices".

**C4: a filter keeps the runs with choices.** `@choices-on-finished-runs-C4`
Given 12 done runs, 2 of them with choices, when the director clicks "With choices", then only these 2 are listed, the
most recent first, and the chip shows 2. Given none and no other filter, the list says "No run holds choices to read".

## Out of scope

- Knowing what the director has read: the mark stays. To revisit if they want a list to empty.
- The text of the choices on the dashboard, a register across runs, correcting a choice from the dashboard.

## Glossary

No new word: « With choices » is a label of **choice** (`product-decides-by-trust`).
