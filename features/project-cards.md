# Project cards: a short name, counters in words, two labelled lanes

Source: the director, interactive shaping of 2026-12-07 (`shape-req-1bd5`), agreed on a preview.

## Problem

The sidebar lists projects by their full GitHub name in a narrow column (`bdridi/…` everywhere, so every avatar reads
« B »). Their counters are bare numbers with no word, and the capacity lanes are tiny unlabelled ticks: the director
cannot tell which project is busy, nor what "2" means.

## Proposal

On desktop the sidebar is about 300 px wide. Under "All projects", **one separated card per project**:

- its **alias** as title: its registry key in `~/.runwright/config.toml` `[projects.<key>]` (e.g. `flownest`), the full
  GitHub name small underneath;
- **counters in words**: "1 running", "1 needs a decision"; a zero shows nothing;
- **two labelled lanes**, "Building 1/2" and "Shaping 0/2" (live runs / lanes of the family), whose segments split
  the card's full width: two lanes are halves, three are thirds.

Aliases are provided by the caller like `lanes` (ADR 0003, decision 2). A project the registry does not know shows its
full name.

## Criteria

**C1: the card.**
Given the busy-machine state, then the card of `FlowNestFR/flownest-specs` reads `flownest` with
"FlowNestFR/flownest-specs" small underneath, and each project is a separate bordered card, the chosen one highlighted.
"All projects" stays first, with the machine's totals.

**C2: counters in words.**
Given `flownest` with 1 running run and 0 escalated, then its card reads "1 running" and nothing for decisions. Given
`lumo` with 1 escalated run and no running one, then it reads "1 needs a decision" in orange. Given 2 and 3, "2 running ·
3 need a decision" (singular and plural as in English). A project with nothing live shows no counter.

**C3: two labelled lanes that fill the card.**
Given `antimurphy` with `[capacity.building] lanes = 3`, `[capacity.shaping] lanes = 2`, 2 building runs and 0 shaping,
then the card shows "Building 2/3" with three equal segments (two filled) and "Shaping 0/2" with two halves (none
filled), each lane's segments spanning the card's whole width. The lane labels never rely on colour alone.

**C4: an unknown project.**
Given runs of `acme-labs/harbor-api` that is not in the registry (no alias), then its card shows
`acme-labs/harbor-api` as title and no second line. Given the provider of aliases fails, then every card shows the full
name and the page still loads.

## Out of scope

- Searching the list, scrolling, the phone drawer (`project-list-search`).
- The "1 problem" tag from the doctor (`clinic`).
- Letting the director rename an alias in the dashboard: the alias is the registry key.
- Changing the lanes' semantics or capacity.

## Glossary

- **alias** (the registry key `[projects.<key>]`, UI the alias itself): a project's short name.

## Preview

Agreed with the director on 2026-12-07 (`features/project-cards/`): `desktop-overview-busy.png`,
`desktop-sidebar-search.png`. States: `busy-machine`, `quiet-docked`.

Preview code and fake-data states (shared by the ten features of the mission): `features/dashboard-voyage/preview-reference.diff`, `features/dashboard-voyage/states.js`.
