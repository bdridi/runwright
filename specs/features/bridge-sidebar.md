# Bridge: a sidebar lists the sessions by project, one click shows one

Source: the director, interactive shaping of 2026-12-21 (`shape-req-f066`): leave Orca, whose updates broke the
factory (#250).

## Problem

With tmux alone, the director sees one session at a time and must call tmux's tree to reach another. Orca showed
every terminal at a glance, by project; leaving it must not cost that view.

## Proposal

`runwright bridge` opens one tmux view in two parts: a main area that shows one session, and a narrow sidebar on
the left that lists every open session, grouped by project, the machine's group (`machine`) first:

```
+----------------------+--------------------------------------------+
| machine              |                                            |
| > first-mate         |  (the selected session, full size:         |
|   monitor            |   the director types in it)                |
|   dashboard          |                                            |
| orchard              |                                            |
|   build-12  run      |                                            |
|   build-12  developer|                                            |
| flownest             |                                            |
|   captain #40        |                                            |
+----------------------+--------------------------------------------+
```

## Criteria

**C1: every open session is listed under its project.**
Given the first-mate, the monitor, the dashboard, a run of `orchard` with one developer and a captain of
`flownest`, when the director runs `runwright bridge`, then the sidebar shows them as above, the first-mate
selected and shown in the main area.

**C2: a click shows the session.**
Given the bridge open, when the director clicks `build-12 developer` (or moves to it with the arrows and presses
Enter), then that session fills the main area, its line is marked, and what the director types goes to it at once,
with no other click or key: clicking `first-mate` is how the director chats with the first-mate.

**C3: the list follows the factory.**
Given the bridge open, when a run starts or a session closes, then its line appears or disappears within a few
seconds without any action; when the session shown closes, the first-mate is shown instead.

**C4: the bridge is only a view.**
Given the bridge open, when the director closes it or their terminal application, then no session stops; a second
`runwright bridge` shows the same sessions.

**C5: the line under the mouse lights up.**
Given the bridge open in a terminal application that reports the mouse's moves, when the director moves the mouse
over `build-12 developer` without clicking, then that line is highlighted like a menu item, distinct from the mark of
the session shown; a project's name and an empty row never light up. In a terminal application that reports only
clicks, nothing lights up and the click still works.

**C6: a long list scrolls, and the shown session stays in view.**
Given eight projects running about forty sessions, more than the screen holds, when the director turns the mouse
wheel over the sidebar or presses PageUp / PageDown in it, then the list scrolls; a dimmed `▲ 27 more` / `▼ 3 more`
says what is hidden above and below, the name of the project being scrolled stays at the top, and a hovered or
clicked line is the one under the mouse. When the shown session changes to one out of view, the list scrolls to it.

## Out of scope

- Marks on a line (waiting for the director, silent, escalated): the dashboard shows them.
- Closing, restarting or launching from the sidebar.
- Several sessions shown side by side.
- A hand pointer over the lines: tmux and Apple's Terminal do not carry it (spike of 2026-12-21).

## Glossary

- **bridge** (code `bridge`; UI "bridge"): the director's tmux view of every session, with its sidebar. Not
  "cockpit", a word kept for the web dashboard (director's decision, 2026-12-21).

Preview: skipped
