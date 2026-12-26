# The dashboard says which runs hold choices to read

Source: bdridi/runwright#291, interactive shaping with the director of 2026-12-26 (`shape-req-a516`).
Answers: #291

## Problem

With `product-decides-by-trust`, a finished run may hold choices product made alone, listed in a comment on the issue.
Nothing on the dashboard says so: a finished run reads "Done". The director has to open every issue, or be told by the
first-mate.

## Proposal

A run that holds choices carries a mark: how many, by whom, and a link that opens the comment on GitHub. The mark is on
the run's line in the Workflows list and on the run's page. A filter keeps only the runs with choices, the most recent
first. The dashboard points, the text of the choices stays on GitHub.

## Criteria

**C1: a finished run says it holds choices.** `@choices-on-finished-runs-C1`
Given a done run on #41 "Wishlist page" where product made 3 choices, then its line reads "3 choices by product", and so
does its page. Given one choice, it reads "1 choice by product". Given 2 by product and 1 by the director, it reads
"3 choices, 2 by product".

**C2: the mark opens the comment.** `@choices-on-finished-runs-C2`
Given that mark, when the director clicks it, then the comment listing the choices opens on GitHub, at the comment and
not at the top of the issue.

**C3: nothing to read shows nothing.** `@choices-on-finished-runs-C3`
Given a done run with no choice, or one finished before this feature, then its line and its page are as today, with no
"0 choices".

**C4: a filter keeps the runs with choices.** `@choices-on-finished-runs-C4`
Given 12 done runs, 2 of them with choices, when the director clicks "With choices", then only these 2 are listed, the
most recent first, and the chip shows 2. Given none, the list says "No run holds choices to read".

## Out of scope

- Knowing what the director has read: the mark stays. To revisit if they want a list to empty.
- The text of the choices on the dashboard, a register across runs, correcting a choice from the dashboard.

## Glossary

- **with choices** (`choices`, UI « With choices »): a run with at least one listed choice (`product-decides-by-trust`).
