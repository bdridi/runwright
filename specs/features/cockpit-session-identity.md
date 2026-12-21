# Cockpit: each session shows its agent tool and its model, the one shown is outlined

Source: the director, interactive shaping of 2026-12-21 (`shape-req-8853`), after trying the cockpit's prototype
(`cockpit-sidebar`, #258).

## Problem

In the cockpit, a session is only a name. The director cannot tell at a glance which agent tool runs it (Claude Code
today, Codex tomorrow) nor on which model, and, with several sessions open, which line is the one shown in the main
area: the small mark beside it is easy to miss, and nothing above the main area says what it shows.

## Proposal

Each session line of the sidebar starts with the small mark of its agent tool and shows, on a second, dimmed and
indented line, the model it runs. The entry of the session shown in the main area is outlined. A header above the
main area repeats the shown session's identity: mark, name, project, model.

```
+----------------------------+---------------------------------------------------+
| machine                    | ✻ first-mate · machine · claude-sonnet-4-5        |
| ╭────────────────────────╮ |---------------------------------------------------|
| │ ✻ first-mate           │ |                                                   |
| │   claude-sonnet-4-5    │ |  (the shown session: the director types in it)    |
| ╰────────────────────────╯ |                                                   |
|   ▪ monitor                |                                                   |
|   ▪ dashboard              |                                                   |
| orchard                    |                                                   |
|   ✻ build-12 run           |                                                   |
|     claude-haiku           |                                                   |
|   ✻ build-12 developer     |                                                   |
|     claude-opus-4-1        |                                                   |
+----------------------------+---------------------------------------------------+
```

The marks are characters of the terminal, one cell wide (a terminal shows no image): `✻` Claude Code, `◆` Codex, `▪` a
process that runs no agent (the monitor, the dashboard). The model is the one Runwright started the session with.

The sidebar is wider than the first cockpit's (about 36 columns, the width the preview settles), and the list
scrolls when the factory runs more sessions than the screen holds.

## Criteria

**C1: each line says its agent tool and its model.**
Given the first-mate on Claude Code with `claude-sonnet-4-5`, a developer of `orchard` on Claude Code with
`claude-opus-4-1` and the monitor, when the director opens `runwright cockpit`, then the first-mate's line starts with
`✻` and is followed by the dimmed line `claude-sonnet-4-5`, the developer's by `claude-opus-4-1`, and the monitor's
line starts with `▪` with no model line. A model longer than the sidebar is cut with `…`.

**C2: the shown session is outlined.**
Given the cockpit showing the first-mate, then its entry (both lines) is drawn inside a frame; when the director
clicks the developer, the frame moves to the developer's entry. The line under the mouse is highlighted as before,
and never looks like the frame.

**C3: a header names what the main area shows.**
Given the cockpit showing the developer of `orchard`, then the line above the main area reads
`✻ build-12 developer · orchard · claude-opus-4-1`; when the director switches to the first-mate, it reads
`✻ first-mate · machine · claude-sonnet-4-5` within the same refresh.

**C4: nothing is said by colour alone.**
Given a terminal showing no colour, then the tool is still told by the shape of its mark, the model by its own line,
and the shown session by its frame and by the header.

## Out of scope

- A model changed inside the session after its start (Claude Code's `/model`): the line keeps the model Runwright
  started the session with (director's decision, 2026-12-21).
- Images or a smaller font: a terminal has neither.
- A hand pointer over the lines: Apple's Terminal 2.14 keeps its text cursor (checked by hand by the director,
  2026-12-21).
- A mark for a tool Runwright does not run yet beyond Codex's.

## Glossary

- **agent tool** (code `cli`, as in a role's `cli = "claude"`; UI: its mark only, no word): the program that runs an
  agent's session, Claude Code or Codex.
