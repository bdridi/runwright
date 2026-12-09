# Captain card: meet the mission's captain

Source: the director, interactive shaping of 2026-12-07 (`shape-req-1bd5`), agreed on a preview.

## Problem

A mission's captain is an agent that decides things alone, but the page shows it as a name in a row. Its budget and
the decisions it took alone sit in separate cards, its limits (what it never does) are nowhere on the page, and
nothing says in a human voice where the mission stands.

## Proposal

A card **"Meet your captain"** on the mission page: an original, cheerful straw-hat pirate avatar (an original
character, not a copy of any existing one), "Captain of CAP-007", and a speech bubble with a **templated** line from the
mission's state (no LLM). Then **Never**: the real lines of `[charters.captain] never` and the
orders' charter lines, **Decided alone · N** with each event's real `remedy` and `instruction` and its run link, the
budget spent / budget with a bar, and the model. Budget and decided-alone move into this card: the old separate cards go
(ADR 0003, decisions 2 and 5).

## Criteria

**C1: the bubble speaks from the mission's state.**
Given mission-underway (#73 with the reviewer), then the bubble reads "Land ho! #73 is with the reviewer."; given 3 of 7
done and nothing running, "All hands: 3 of 7 islands taken."; given mission-start, "Weighing anchor: no island taken
yet."; given mission-complete, "Anchored at the treasure: the mission is complete." The line is a fixed template filled
with the mission's data, never generated.

**C2: Never.**
Given `[charters.captain] never = ["merge without a green proof", "contradict the validated spec", "leave the mission's
objective", "exceed the mission's budget"]` and the orders' own charter lines, then the card shows under **Never** each real line, the plugin's first, then the orders'.
The objective is not repeated in the card: it is already shown above the voyage. A captain with
no orders' charter shows only the plugin's lines.

**C3: decided alone.**
Given two `decided_alone` events (#72: remedy `retry`, instruction "Retry after a GitHub rate limit"; #71: remedy
`block`, instruction "Add Blocked-by #72 on #73"), then the card shows "Decided alone · 2" and two lines, each with its
remedy, its instruction and a link to its run (`build-72-a3e3`). With none, "Decided alone · 0" and "Nothing yet".

**C4: budget, model, and the old cards are gone.**
Given budget 120 and 40 spent, then the card shows "$40 / $120" with a bar a third full, and the model (`opus`). The
mission page no longer shows a separate Budget card nor a separate Decided-alone card.

## Out of scope

- An LLM-written line, or a chat with the captain.
- Editing orders or the charter from the dashboard.
- Logging new fields on decisions: only the existing `remedy` and `instruction` are shown.
- The voyage band (`mission-voyage`).

## Glossary

- **captain card** (UI "Meet your captain"): the mission page's card for its captain agent.

## Preview

Agreed with the director on 2026-12-07 (`specs/features/captain-card/`): `detail-captain-2x.png`,
`desktop-mission-underway.png`, `desktop-mission-start.png`, `desktop-mission-complete.png`. States:
`mission-start`, `mission-underway`, `mission-complete`.

Preview code and fake-data states (shared by the ten features of the mission): `specs/features/dashboard-voyage/preview-reference.diff`, `specs/features/dashboard-voyage/states.js`.
