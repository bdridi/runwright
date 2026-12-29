# Runs issue column: the issue of a run is one click away, first on its line

Source: the director, interactive shaping of 2026-12-29 (`shape-req-05c7`), agreed on a preview.

## Problem

In the list of runs, the issue's number is only text at the start of the run's title: to open the issue one opens the
run, then its link.

## Proposal

The list of runs starts with an **Issue** column: the number of the run's issue, a link that opens it on GitHub in a
new tab. The run's title no longer repeats the number; a click on the title still opens the run. A run with no issue
(a shaping started from a request) shows a dash.

## Criteria

**C1: the issue first, as a link.** `@runs-issue-column-C1`
Given the run `build-42-36b6` of bakery on issue #42 "The shop remembers who comes back", then its line starts with
"#42" in an Issue column, followed by the title "The shop remembers who comes back" without the number, then the
columns of today in their order. When the director clicks "#42", then the issue opens on GitHub in a new tab and the
studio stays on the list. When they click the title, then the run's page opens.

**C2: a run with no issue.** `@runs-issue-column-C2`
Given the shaping `shape-req-05c7` started from a request, then its Issue cell is a dash and is not a link.

**C3: a phone.** `@runs-issue-column-C3`
Given a 390 px screen, then each run is a card whose first line holds the issue's number on the left and the status
on the right, the title under them; the number is a touch target at least 44 px high.

## Out of scope

- The other columns, the filters and the order of the list.
- The pull request's link, which stays on the run's page.
- The top menu of the studio.

## Glossary

No new word.
