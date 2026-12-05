# Workflows page: one list of runs, quick filters, a live band

Source: the director, interactive shaping of 2026-12-05 (`shape-req-2c21`), agreed on a preview.

## Problem

The dashboard's **Workflows** section shows one tab per workflow name found in the database, across every project.
The counts on the tabs count every run of every project: they ignore the project chosen in the sidebar and do not say
what is running. When the director opens a project, they cannot find the run that is playing. A row reads
`build-212-913a` and `#212`: nothing says what the item is, and the issue is not a link.

## Proposal

**Workflows** becomes one list of the runs of the scope (the project chosen in the sidebar, or every project), the
active runs first, in the spirit of Temporal's workflow list:

1. a **live band** at the top: how many runs are active right now, by status and by family, then by workflow;
2. a **filter bar**: status, family, workflow, a search box, and a reset button;
3. the **list**, paginated by the server, where each row says what the item is and links to its issue;
4. on a run's page, a header that names the item (its title, its issue, its branch).

The look is the one of the preview (`## Preview` below): the dashboard's own tokens (Geist, neutral palette, radii),
no new dependency. Family colours: **shaping violet** (`--product`), **building teal** (`--architect`); shaping always
comes before building. The green of a done run stays a status colour, never a family colour.

Words: an **active** run is `running`, `waiting` or `escalated` (UI: « Actifs »). Statuses keep their current UI words
(en cours, en attente, escaladé, terminé, échoué, en pause).

## Criteria

**C1: one list of the scope, the active runs first, paginated by the server.**
Given the busy-machine state and *Tous les projets* selected, when the director opens **Workflows** from the menu,
then they see one list « Workflows · tous les projets · 24 run(s) », no tab per workflow, the 7 active runs first, then
the finished ones, most recent first, 10 per page (« 1–10 sur 24 »).
Given a database of 5,000 runs, when the page opens or changes page, then the dashboard receives only the rows of the
page shown (10), and no request returns the whole list: the server paginates, filters and counts.
Given `bdridi/flownest` selected in the sidebar, then the list, the band and every count show only that project
(« bdridi/flownest · 12 run(s) »).

**C2: a row says what the item is.**
Given the run `build-212-913a` on issue #212 « Offline sync for notes », then its row shows `#212 ↗` and the title,
the run id small underneath, the workflow as a pill in its family's colour, the project with its avatar, the node, the
status, the duration and the cost.
When the director clicks `#212 ↗`, then the issue opens on GitHub in a new tab; when they click anywhere else on the
row, then the run's page opens. A run launched before this feature, whose title was never recorded, shows `#N ↗` and
a faint « — » in place of the title. A run with no issue (a shape or a frame on a request) shows the request's text in
place of the title, with a request icon, and no link.
The search box finds a run by `#issue`, by title or by run id.

**C3: the live band says what is running, and filters on a click.**
Given the busy-machine state, then the band shows « 5 en cours » (a pulsing yellow dot), « 1 en attente »,
« 1 escaladé » (orange background), then **SHAPING 3** (qualify 1 · frame 1 · shape 1) and **BUILDING 4**
(build 2 · heal 1 · quick 1), each family with a bar split by workflow, in its colour.
When the director clicks *BUILDING*, then the list shows the active building runs (status *Actifs*, family
*building*) and the block is tinted in teal; a click on « build 2 » shows the active build runs; a click on
« 1 escaladé » shows the escalated runs.
Given the quiet-machine state, then the three counts show 0 in grey and the band says « Rien ne tourne sur ce
périmètre. »

**C4: the filter bar.**
The status filter (Tous, Actifs, Escaladés, Terminés, Échoués, En pause) shows a count for each status and a coloured
dot. Family and Workflow are dropdown menus in the dashboard's style (not native selects): a coloured dot per family,
the number of runs of each choice, a check on the chosen one, the workflows grouped under their family (shaping
first); a chosen family tints the trigger in its colour; Escape or a click outside closes the menu. Every count follows
the other filters and the scope, and is computed over every run of the scope, not over the page shown.
Given *Actifs* and *building*, then the menu Workflow lists only the building workflows.

**C5: the default view, and reset.**
When the director arrives on **Workflows** from the menu, then the view is the default one: *Tous*, every family,
every workflow, no search. « Réinitialiser les filtres », top right, brings this view back in one click; it is greyed
when the view is already the default one. When the director opens a run and comes back, then their filters are kept.
An old link `#/wf/build` (an overview card, a run's breadcrumb) opens the list filtered on `build`.

**C6: a run's page names its item.**
Given the run `build-212-913a`, then its page shows above the title the `build` pill, `#212 ↗` (the issue, new tab) and
`build-212-913a`; the title « Offline sync for notes »; under it the branch `runwright/212-offline-sync-for-notes`;
the breadcrumb reads `Workflows › build › #212`. A run on a request shows the request as its title.

**C7: on a phone.**
At 390 × 664 and 412 × 780, the band (the three counts, then shaping and building side by side with their bar) is seen
without scrolling; the status filter scrolls sideways; Family and Workflow share one row and the search takes the next
one, every target at least 44 px high; the list keeps Élément, Workflow, Projet and Statut.

**C8: the screen is the preview's.**
On the two states of `tests/fixtures/workflows_page_states.py`, at the sizes of the screenshots, the page matches the
screenshots of `## Preview`: blocks, order, content, wording, colours, states (light and dark). A difference is a
blocking point at review.

## Out of scope

- **A `lab` family** (tune, qualify), and a Lab space next to Workflows. A family is not a label: it sets a capacity
  lane (`[capacity.<family>]`). Not yet: tune does not exist (#94 is an opportunity). Revisit with tune, which asks for
  its own lane. The page reads its families from the runs, so a third family will take its place without a redesign.
- Where the issue's title comes from (stored at launch, or read from the branch's slug): the architect's call. The
  dashboard keeps reading only its database, never GitHub.
- The overview page and the other sections, beyond their links to Workflows.
- The sidebar's project avatars, which all read « B » when every project is `bdridi/…`.

## Preview

Agreed with the director on 2026-12-05. The screenshots are the reference of C8 (`features/workflows-page/`):

| State | Desktop 1440 | Phone 390 × 664 | Phone 412 × 780 |
| --- | --- | --- | --- |
| busy-machine, default view | `desktop-1-busy-default.png` | `phone-390x664-1-busy-default.png` | `phone-412x780-1-busy-default.png` |
| busy-machine, one project | `desktop-2-busy-one-project.png` | | |
| busy-machine, band click on building | `desktop-3-busy-active-building.png` | | |
| busy-machine, a menu open | `desktop-4-busy-workflow-menu.png` | `phone-390x664-2-family-menu.png` | `phone-412x780-2-family-menu.png` |
| busy-machine, no run matches | `desktop-5-busy-no-match.png` | | |
| quiet-machine | `desktop-6-quiet-machine.png` | `phone-390x664-3-quiet-machine.png` | `phone-412x780-3-quiet-machine.png` |
| busy-machine, dark theme | `desktop-7-busy-dark.png` | | |
| a run's page (`build-212-913a`) | `desktop-8-run-header.png` | `phone-390x664-4-run-header.png` | `phone-412x780-4-run-header.png` |

- **Fake-data states**: `tests/fixtures/workflows_page_states.py` (`busy-machine`, `quiet-machine`, the issue titles
  the page must show). Its docstring says how to serve them.
- **Reference of the look**: `features/workflows-page/preview-reference.diff`, the preview's change to
  `runwright/dashboard/index.html`. Take its markup and its CSS (classes, tokens, sizes) to get the same screen; never
  apply it as is: it filters and counts in the browser and holds the titles in a constant (lines marked `PREVIEW`),
  where the real page gets both from the server (C1, C4).
