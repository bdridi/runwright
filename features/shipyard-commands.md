# Shipyard Commands: what the director can type, ready to copy

Source: the director, interactive shaping of 2026-12-09 (`shape-req-eca2`), the Shipyard capability.

## Problem

The director's commands live in two places: slash commands in a Claude session (`/runwright:shape`,
`/runwright:upgrade`...) and terminal commands (`runwright doctor`, `runwright dock`...). Remembering which exists, and
its exact syntax, means opening the skills or `runwright --help`.

## Proposal

A **Commands** tab in the Shipyard, read-only: the director's slash commands, then the director's terminal commands,
each with its syntax, one line on what it does, and a **Copy** button. The dashboard never runs a command: a slash
command lives in a Claude session, and `upgrade` or `setup` restart the dashboard itself.

The list and the lines come from their source (a skill's description, the CLI's help), never written in the page: a
new command appears on its own. Only the director's commands are listed: not the roles' and agents' skills
(`product`, `captain`...), not the common rules (`ddd`, `ux`), not the commands only a run or an agent types
(`report`, `ask`, `run`).

## Criteria

**C1: the slash commands.**
When the director opens **Shipyard › Commands**, then « Slash commands » lists `/runwright:shape`,
`/runwright:launch`, `/runwright:setup`, `/runwright:upgrade`, `/runwright:init-project`, each with its usage
(e.g. `/runwright:launch <workflow> #<issue> | "<request>" [full|review|supervised]`) and one line from its skill's
description. No role, agent or common rule appears.

**C2: the terminal commands.**
Then « Terminal » lists the director's `runwright` commands (among them `doctor`, `workflows`, `dock`, `sail`,
`abandon`, `config --effective`, `dashboard`), each with its syntax and one line from its help; `report`, `ask` and
`run` do not appear.

**C3: copy, never run.**
When the director clicks **Copy** on `runwright doctor`, then `runwright doctor` is in their clipboard and the button
reads « Copied » for two seconds; the page has no button that runs a command. Where the browser refuses the clipboard,
the command is selected for a manual copy.

## Out of scope

- Running a command from the dashboard.
- The full help of each command (its flags beyond the usage line): `runwright <command> --help` gives it.
