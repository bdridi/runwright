# Dock band: the machine's mode as a low nautical band

Source: the director, interactive shaping of 2026-12-07 (`shape-req-1bd5`), agreed on a preview.

## Problem

The dock bar is a flat green strip reading "sailing": it says a state but not what it means, and its three states
(sailing, docking, docked) differ by colour only.

## Proposal

The bar becomes a low nautical band, same three states and the same two actions:

- **Sailing**: a sailboat gliding on a wave line, "Sailing · the machine takes new runs", a **Dock** button and the
  hint "park runs waiting on a gate".
- **Docking** (amber): the boat heading to a lighthouse, "Docking · 2 runs still at sea" with their ids.
- **Docked**: an anchor, "Docked · in harbour, no new runs", a **Set sail** button.

With `prefers-reduced-motion` there is no animation. Nothing is carried by colour alone: the words and the drawing
differ per state.

## Criteria

**C1: sailing.**
Given the busy-machine state, then the band shows the sailboat on the wave, "Sailing · the machine takes new runs", a
**Dock** button and "park runs waiting on a gate". The boat glides slowly along the wave.

**C2: docking.**
Given the docking state with `build-73-3ae2` and `heal-21-9c0d` still live, then the band is amber, the boat heads to a
lighthouse, and reads "Docking · 2 runs still at sea" followed by the two run ids as links.

**C3: docked.**
Given the quiet-docked state, then the band shows an anchor and "Docked · in harbour, no new runs" with a **Set sail**
button. A click on Dock or Set sail calls the same actions as today (`POST /api/dock`, `POST /api/sail`).

**C4: reduced motion, and no colour alone.**
Given the system setting "reduce motion", then no element of the band moves in any state. Given a greyscale
screenshot, the three states are still told apart by their words and drawings.

## Out of scope

- A change to the dock's behaviour or its two endpoints.
- The mission page's dock tag (it keeps its badge).
- Sound, notifications.

## Glossary

- **dock band** (UI "Sailing" / "Docking" / "Docked"): the band showing the machine's dock mode; code name
  `dockbar` today.

## Preview

Agreed with the director on 2026-12-07 (`specs/features/dock-band/`): `desktop-overview-busy.png` (sailing),
`desktop-overview-docking.png`, `desktop-overview-quiet-docked.png`. States: `busy-machine`, `docking`,
`quiet-docked`.

Preview code and fake-data states (shared by the ten features of the mission): `specs/features/dashboard-voyage/preview-reference.diff`, `specs/features/dashboard-voyage/states.js`.
