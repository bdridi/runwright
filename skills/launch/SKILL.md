---
name: launch
description: Launches an adze workflow (shape, frame, build, quick, or one of the project's own) on an issue or a request, from the project's home folder. Use as `/adze:launch <workflow> #<issue> | "<request>" [assisted|autopilot]`, e.g. `/adze:launch shape "let a user export their data"` or `/adze:launch quick #42`.
---

# launch

A workflow is not a skill: it is a YAML file played by a run (`adze run`), in its own Orca terminal. You only start it.

1. **Read the arguments**: the workflow name, then `#<n>` (an issue) or a quoted text (a request), then an optional mode.
   No workflow named: run `adze workflows`, show the list to the director and ask which one. A shaping workflow
   (`input: request`) takes a request; a building workflow (`input: issue`) takes an issue.
2. **Find the project**: `project` in `.adze/config.toml` of the current folder. Missing: offer `/adze:init-project`.
3. **Launch**, from the project's home folder:

```sh
adze launch <workflow> --project <owner/repo> (--issue <n> | --request "<text>") [--mode assisted|autopilot]
```

4. **Report** the run id it prints, and where to follow it: `adze status`, the dashboard (`adze dashboard`,
   http://127.0.0.1:7800). A refusal is printed in English with its reason (capacity, owner, *Blocked by*, unknown
   workflow): give it to the director as is, never work around it.

**Interactive shaping**: with `--interactive` (a shaping workflow only), the run is owned by this session instead of the
first-mate: the director frames live with the product, and decides the `ready` gate even in `autopilot`. Do not play it
by hand: use `/adze:shape "<request>"` (or `/adze:shape frame "<capability>"`), and `adze attach <run>` to pick it up again.

In `assisted` mode, every gate (the plan of a `build`, the `ready` of a `shape` or `frame`) waits for the director:
the run escalates to the first-mate, who asks them; the answer goes back with
`adze remedy <run> approve|revise [--instruction "..."]`. You never play the workflow's roles yourself.
