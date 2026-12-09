# Mission voyage: a lighter page and a sea route instead of the space band

Source: the director, interactive shaping of 2026-12-07 (`shape-req-1bd5`), agreed on a preview.

## Problem

A mission's page opens on a giant title and a long objective in heavy type, then a rocket and space band that says
little: how far along the mission is, which issue is in progress, and where the end is.

## Proposal

- **Lighter head.** The title is about 23 px semibold; the objective is normal weight, about 14 px, on a light
  background, clamped to 3 lines with "more" / "less" shown only when the text overflows.
- **Voyage.** The band becomes a low sea voyage (about 130 px): a start port, one island per issue in programme order,
  a wavy route, and a treasure island that is the objective ("Treasure: the objective"). An original pirate ship bobs
  on the route **between the last done island and the island of the issue in progress**. Done islands are flagged, the
  current one highlighted, planned ones faded; hovering or tapping an island shows "#73 · title".
- Nothing started: the ship is at the port. All done: it is at the treasure island.
- Counter: "3 / 7 islands taken · 1 running · 3 planned". `prefers-reduced-motion` is respected.

## Criteria

**C1: the lighter head.**
Given the mission `CAP-007 · Sourced assumptions` whose objective is 5 lines long, then the title is about 23 px
semibold, the objective shows 3 lines at about 14 px normal weight on a light background with "more"; a click shows all
5 lines and "less". Given a one-line objective, then neither link is shown.

**C2: the voyage underway.**
Given mission-underway (7 issues, #70 to #72 done, #73 running, #74 to #76 planned), then the band shows a port, seven
islands in the order #70 to #76, the treasure island labelled "Treasure: the objective", the three first flagged, #73
highlighted, the last three faded, the ship between #72 and #73, and the counter "3 / 7 islands taken · 1 running · 3
planned". Hovering #73 shows "#73 · retirement-age-by-birth-year · Retirement age follows the birth year" (tap on a phone).

**C3: the ends.**
Given mission-start (nothing started), then the ship is at the port, every island is faded and the counter reads "0 / 7
islands taken · 0 running · 7 planned". Given mission-complete, then every island is flagged, the ship is at the treasure
island and the counter reads "7 / 7 islands taken".

**C4: motion and phone.**
Given "reduce motion", then the ship does not bob and nothing moves. At 390 x 664 the band fits the width without a
horizontal page scroll, islands stay tappable (44 px target), and the ship's place is told by its position, not by
colour alone.

## Out of scope

- The captain's card, budget and decided-alone list (`captain-card`).
- Changing the programme, its order or its states; the voyage only draws them.
- Any character or ship copied from an existing work: the ship is an original drawing.
- Mission reports and the missions list.

## Glossary

- **voyage** (UI the sea band): the mission page's drawing of its programme as islands on a route.

## Preview

Agreed with the director on 2026-12-07 (`specs/features/mission-voyage/`): `desktop-mission-underway.png`,
`desktop-mission-underway-tip.png`, `desktop-mission-start.png`, `desktop-mission-complete.png`,
`phone-mission-underway.png`, `phone-mission-full.png`, `desktop-dark-mission.png`. States: `mission-start`,
`mission-underway`, `mission-complete`.

Preview code and fake-data states (shared by the ten features of the mission): `specs/features/dashboard-voyage/preview-reference.diff`, `specs/features/dashboard-voyage/states.js`.
