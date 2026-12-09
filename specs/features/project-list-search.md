# Project list: its own scroll, a search box, a phone drawer

Source: the director, interactive shaping of 2026-12-07 (`shape-req-1bd5`), agreed on a preview.

## Problem

With many projects the sidebar grows past the screen and pushes the machine's status out of sight. There is no way to
find a project by name. On a phone the sidebar takes the top of the page before any content.

## Proposal

- The project list **scrolls on its own**; the machine status stays pinned at the sidebar's bottom.
- A **search box** (alias or full name) appears when there are 6 or more projects, with a "No project matches" state.
- **On a phone** the sidebar is a floating drawer: a top button (avatar + the scope's alias + counters) opens a panel
  over the page (about 86% width, dimmed backdrop). It closes on a backdrop tap, Esc, choosing a project, or a route
  change.

## Criteria

**C1: its own scroll, the status pinned.**
Given 8 projects on a 1440 x 800 window, then the project list scrolls inside the sidebar, "All projects" stays above
it, and the machine's status line stays visible at the bottom without scrolling the page.

**C2: the search box.**
Given 8 projects, when the director types "harb", then only `harbor` (`acme-labs/harbor-api`) remains; typing
"bdridi" keeps every project of that owner. Given 3 projects (quiet-docked), then there is no search box. Given "zzz",
then the list says "No project matches" with a "Clear search" link.

**C3: the phone drawer opens.**
Given 390 x 664 and the scope "All projects", then the page starts with a top button showing the avatar, "All projects"
and the counters ("2 need a decision"); the list is not in the page. When the director taps it, then a panel covers
about 86% of the width over a dimmed backdrop, with the search, the cards and the status pinned in it.

**C4: the drawer closes.**
Given the drawer open, then it closes on a tap on the backdrop, on Esc, on choosing `orchard` (the top button now reads
`orchard`), and when the route changes (back button). Focus returns to the top button.

## Out of scope

- The look of a card and the lanes (`project-cards`).
- Remembering the search between visits.
- A desktop collapsed sidebar.

## Glossary

No new word.

## Preview

Agreed with the director on 2026-12-07 (`specs/features/project-list-search/`): `desktop-sidebar-search.png`,
`phone-drawer-open.png`, `phone-overview-busy.png`. States: `busy-machine` (8 projects), `quiet-docked` (3).

Preview code and fake-data states (shared by the ten features of the mission): `specs/features/dashboard-voyage/preview-reference.diff`, `specs/features/dashboard-voyage/states.js`.
