# Shipyard Commands: what the director can type, ready to copy

Source: the director, interactive shaping of 2026-12-09 (`shape-req-eca2`), the Shipyard capability.

## Problem

The director's commands live in two places: slash commands in a Claude session (`/runwright:shape`,
`/runwright:upgrade`...) and terminal commands (`runwright doctor`, `runwright dock`...). Remembering which exists, and
its exact syntax, means opening the skills or `runwright --help`.

## Proposal

A **Commands** tab in the Shipyard, read-only: the director's slash commands, then the director's terminal commands,
each with its syntax, one line on what it does, **at least one concrete example**, and a **Copy** button on each
example. The dashboard never runs a command: a slash
command lives in a Claude session, and `upgrade` or `setup` restart the dashboard itself.

The list, the lines and the examples come from their source (a skill's front matter, the CLI's help), never written
in the page: a new command appears on its own, and a command without an example is a failing test. Only the director's commands are listed: not the roles' and agents' skills
(`product`, `captain`...), not the common rules (`ddd`, `ux`), not the commands only a run or an agent types
(`report`, `ask`, `run`).

## Criteria

**C1: the slash commands.**
When the director opens **Shipyard › Commands**, then « Slash commands » lists `/runwright:shape`,
`/runwright:launch`, `/runwright:setup`, `/runwright:upgrade`, `/runwright:init-project`, each with its usage
(e.g. `/runwright:launch <workflow> #<issue> | "<request>" [full|review|supervised]`), one line from its skill's
description and its examples (e.g. `/runwright:launch quick #42`, `/runwright:launch shape "let a user export their
data"`). No role, agent or common rule appears.

**C2: the terminal commands.**
Then « Terminal » lists exactly the director's `runwright` commands: `doctor`, `workflows`, `status`, `journal`,
`config`, `dock`, `sail`, `resume`, `remedy`, `abandon`, `tell`, `dashboard`, `setup`, `upgrade`, `migrate-fields`;
each with its syntax, one line from its help and its examples (e.g. `runwright resume build-212-913a --instruction
"the CI token is fixed, retry"`, `runwright config --effective --project orchard --issue 12`). The agents' and runs'
commands (`report`, `ask`, `progress`, `run`, `monitor`, `statusline`, `check`, `launch`, `next`, `file-issue`,
`mission`, `workspace`, `publish`, `instructions`) do not appear.

**C3: copy, never run.**
When the director clicks **Copy** on the example `runwright doctor --project orchard`, then that line is in their
clipboard and the button
reads « Copied » for two seconds; the page has no button that runs a command. Where the browser refuses the clipboard,
the command is selected for a manual copy.

## Out of scope

- Running a command from the dashboard.
- The full help of each command (its flags beyond the usage line): `runwright <command> --help` gives it.

## Preview

Agreed with the director on 2026-12-09 (`specs/features/shipyard/`): `desktop-12-commands.png`, `phone-390x664-5-commands.png`. State: `commands`. Its lines and examples are fake data:
the real ones come from the source.

Preview code and fake-data states (shared by the six Shipyard features): `specs/features/shipyard/preview-reference.diff`
(the preview's change to `runwright/dashboard/index.html`: take its markup and CSS, never apply it as is: its live check
runs in JavaScript where the real one is the server's, ADR 0005) and `specs/features/shipyard/states.js` (`?state=`).
