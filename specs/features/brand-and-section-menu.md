# Brand and section menu: a logo, a clear menu, counts that mean one thing

Source: the director, interactive shaping of 2026-12-07 (`shape-req-1bd5`), agreed on a preview.

## Problem

The sidebar opens with plain text: no logo, the product has no face. The section menu entries (Overview, Workflows,
Missions, Costs, Insights) carry counts without a rule: the same orange number may mean "running" on one entry and
"escalated" on another, and nothing says it. Overview starts with the agents, while what needs the director comes
after.

## Proposal

1. **Brand.** At the top of the sidebar, the logo of the site (a route to its port inside a ring) and "Runwright"; a click goes to Overview.
2. **Section menu**, horizontal at the top as today: Overview, Workflows, Missions, Costs, Clinic (renamed by
   `clinic`), each with an icon and its label, a clear active state.
3. **Each count has one meaning.** Overview = runs that need a decision (orange); Workflows = runs running (teal);
   Missions = active missions. A tooltip says it in words. The Clinic count belongs to `clinic`.
4. **Overview starts with "Needs a decision"**, above the agents.

## Criteria

**C1: the brand.**
Given any page, then the sidebar's first line shows the logo (the one of the site: a route to its port inside a ring,
crisp on a 2x screen) and "Runwright". When the director clicks it from `#/wf`, then the dashboard opens Overview.

**C2: the menu.**
Given the busy-machine state, then the sidebar menu reads Overview, Workflows, Missions, Costs, Clinic in this order,
each with an icon and a label; the current page's entry is filled and bold, the others plain. On a phone the five
entries stay on one row, targets at least 44 px high.

**C3: one meaning per count.**
Given the busy-machine state with 2 runs needing a decision, 5 running and 1 active mission, then Overview shows an
orange "2", Workflows a teal "5", Missions "1". Hovering Overview says "2 runs need a decision", Workflows "5 runs
running", Missions "1 active mission". With 1 run, the tooltip reads "1 run needs a decision". At zero, no count and no
tooltip number is shown.

**C4: Overview starts with what needs a decision.**
Given the busy-machine state, then Overview's first section is "Needs a decision" (the 2 escalated runs, each with its
project, issue, cause and who holds it), above the agents. Given the quiet-docked state, then the section shows
"Nothing needs a decision." and the page keeps its order.

## Out of scope

- The Clinic count and the status line at the sidebar's bottom (`clinic`).
- The project cards and the project list (`project-cards`, `project-list-search`).
- A favicon or an app icon: the logo is for the sidebar.
- Reordering or hiding menu entries.

## Glossary

No new word beyond `needs a decision` (see `director-run-statuses`).

## Preview

Agreed with the director on 2026-12-07 (`specs/features/brand-and-section-menu/`): `detail-logo-2x.png`,
`desktop-overview-busy.png`, `phone-overview-busy.png`, `desktop-dark-overview.png`. States: `busy-machine`,
`quiet-docked`. The logo in these images is the first one (a straw hat on a ship's wheel), since replaced by the site's.

Preview code and fake-data states (shared by the ten features of the mission): `specs/features/dashboard-voyage/preview-reference.diff`, `specs/features/dashboard-voyage/states.js`.
