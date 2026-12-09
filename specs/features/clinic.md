# Clinic: the machine's capacity and the doctor's report in one place

Source: the director, interactive shaping of 2026-12-07 (`shape-req-1bd5`), agreed on a preview.

## Problem

`runwright doctor` finds what is wrong (a missing GitHub field, a stale plugin, a dead terminal) but only prints it in
a terminal the director has to think of opening. The dashboard's **Insights** page shows capacity and never says the
machine is ill. Nothing in the dashboard warns that something needs fixing.

## Proposal

**Insights** is renamed **Clinic**, with two tabs: **Capacity** (today's page, unchanged) and **Doctor report**.

- The report lists the machine's checks, then each project's, with the doctor's real names (`tool git`, `gh auth`,
  `launcher`, `version`, `terminal monitor`, `config`, `queue field Runwright Status`, `workflows`...), its statuses
  (`ok`, `warning`, `failing`), the detail and the fix, and "checked 4 min ago · run `runwright doctor` to refresh".
- **Data** (ADR 0003, decision 1): `runwright doctor` writes `~/.runwright/doctor.json`; the monitor writes it too every
  `[monitor] doctor_interval_seconds` (default 600); the dashboard only reads it, never runs `gh` or the doctor on a
  poll.
- **Signals**: the Clinic menu entry shows a red count of problems (warning + failing); the sidebar-bottom status line
  reads "2 problems · see Clinic" (a link to Doctor report), else "Runwright OK"; a project card shows "1 problem" when
  the doctor flags that project.

## Criteria

**C1: the Clinic and its tabs.**
Given the dashboard, then the menu entry reads "Clinic" (no "Insights" anywhere), and opening it shows two tabs,
**Capacity** (selected, today's content) and **Doctor report**. The old address `#/insights` opens Capacity.

**C2: the report, with problems.**
Given a `doctor.json` captured 4 min ago with `version` at warning ("installed 0.33.2, running 0.34.0", fix
`runwright upgrade`) and, for project `bakery`, `queue field Runwright Status` failing ("lacks parked", fix: the
doctor's own text), then Doctor report shows "checked 4 min ago · run `runwright doctor` to refresh", the section
"Machine" then one section per project (its alias, e.g. `bakery`, full name small), each check on one line with a
status icon and word (ok, warning, failing: never colour alone), its detail, and for a problem its fix. Problems come
first in a section.

**C3: the signals.**
Given the same file (2 problems), then the Clinic menu entry shows a red "2", the sidebar-bottom status line reads
"2 problems · see Clinic" and a click opens Doctor report, and the `bakery` card shows "1 problem". Given every check
`ok`, then there is no count on the menu, the status line reads "Runwright OK", and the report says "All checks pass".

**C4: no report yet, and a stale one.**
Given no `doctor.json` (a fresh machine, or an unreadable file), then Doctor report says "No doctor report yet: run
`runwright doctor`", the menu shows no count and the status line reads "Runwright OK". Given the file last written 2 h
ago, the page says "checked 2 h ago". Reloading the page or polling never starts a doctor run: the file's `captured_at`
is the only time shown.

## Out of scope

- Any auto-fix: the page shows the fix text, the director runs it.
- Running the doctor from the dashboard (a button): the page only reads.
- New doctor checks or new statuses: the report shows the checks as `runwright doctor` writes them.
- The Capacity tab's content.

## Glossary

- **Clinic** (`clinic`, UI "Clinic"): the page with the Capacity and Doctor report tabs; replaces Insights.
- **doctor report** (`doctor.json`, UI "Doctor report"): the snapshot of `runwright doctor`'s checks.
- **problem** (UI "problem(s)"): a check whose status is `warning` or `failing`.

## Preview

Agreed with the director on 2026-12-07 (`specs/features/clinic/`): `desktop-clinic-capacity.png`,
`desktop-clinic-doctor-alert.png`, `phone-clinic.png`. States: `doctor-alert`, `busy-machine`.

Preview code and fake-data states (shared by the ten features of the mission): `specs/features/dashboard-voyage/preview-reference.diff`, `specs/features/dashboard-voyage/states.js`.
