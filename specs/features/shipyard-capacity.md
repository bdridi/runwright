# Shipyard Capacity: the lanes move from the Clinic, and say where each value comes from

Source: the director, interactive shaping of 2026-12-09 (`shape-req-eca2`), the Shipyard capability.

## Problem

The lanes per family are configuration, set once, not health: they sit in the Clinic, which is about what is wrong
with the machine. And the page shows a project's « 1/3 » without saying why it has 3 lanes and not the plugin's 2:
the director has to run `runwright config --effective` to know which layer set it.

## Proposal

The **Capacity** tab leaves the Clinic for the **Shipyard**, content unchanged, read-only, with one addition: each
lanes value (`lanes` per project and family, `machine_lanes` per family) shows the layer it comes from (plugin,
machine, project), as `runwright config --effective` says. The Clinic keeps **Doctor report** alone.

## Criteria

**C1: Capacity is in the Shipyard.**
When the director opens **Shipyard**, then its tabs include **Capacity**, with today's content (lanes used per project
and family, the machine's gauges, the configuration findings). The Clinic shows Doctor report only, with no tab bar.
The old addresses `#/clinic/capacity` and `#/insights` open `#/shipyard/capacity`; `#/clinic` opens Doctor report.

**C2: each value says its layer.**
Given `[capacity.building] lanes = 3` in `bakery`'s `.runwright/config.toml` and nothing elsewhere, then the
`bakery` building cell reads « 1/3 » with « project » beside the 3, `orchard`'s building cell reads « 0/2 » with
« plugin », and the machine's building gauge reads « 4/10 · plugin ». The layer is the one `runwright config
--effective --project bakery` prints for that key; a value a live mission's orders set (`[config]`) reads
« mission ».

**C3: still read-only.**
The tab has no field, no button that changes a value; it says « Set in `.runwright/config.toml` or
`~/.runwright/config.toml` » under the table.

## Out of scope

- Editing the lanes from the dashboard.
- Any change to the sidebar's machine gauges.

## Preview

Agreed with the director on 2026-12-09 (`specs/features/shipyard/`): `desktop-13-capacity.png`, `desktop-14-clinic-doctor-only.png`. State: `capacity`.

Preview code and fake-data states (shared by the six Shipyard features): `specs/features/shipyard/preview-reference.diff`
(the preview's change to `runwright/dashboard/index.html`: take its markup and CSS, never apply it as is: its live check
runs in JavaScript where the real one is the server's, ADR 0005) and `specs/features/shipyard/states.js` (`?state=`).
