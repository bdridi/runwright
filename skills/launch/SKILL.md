---
name: launch
description: Launches an runwright workflow (shape, frame, build, quick, or one of the project's own) on an issue or a request, from the project's home folder. Use as `/runwright:launch <workflow> #<issue> | "<request>" [assisted|autopilot]`, e.g. `/runwright:launch shape "let a user export their data"` or `/runwright:launch quick #42`.
---

# launch

A workflow is not a skill: it is a YAML file played by a run (`runwright run`), in its own Orca terminal. You only start it.

1. **Read the arguments**: the workflow name, then `#<n>` (an issue) or a quoted text (a request), then an optional mode.
   No workflow named: run `runwright workflows`, show the list to the director and ask which one. A shaping workflow
   (`input: request`) takes a request; a building workflow (`input: issue`) takes an issue.
2. **Find the project**: `project` in `.runwright/config.toml` of the current folder. Missing: offer `/runwright:init-project`.
3. **Launch**, from the project's home folder:

```sh
runwright launch <workflow> --project <owner/repo> (--issue <n> | --request "<text>") [--mode assisted|autopilot]
```

4. **Report** the run id it prints, and where to follow it: `runwright status`, the dashboard (`runwright dashboard`,
   http://127.0.0.1:7800). A refusal is printed in English with its reason (capacity, owner, *Blocked by*, unknown
   workflow): give it to the director as is, never work around it.

In `assisted` mode, every gate (the plan of a `build`, the `ready` of a `shape` or `frame`) waits for the director:
the run escalates to the first-mate, who asks them; the answer goes back with
`runwright remedy <run> approve|revise [--instruction "..."]`. You never play the workflow's roles yourself.

To shape **live with the director** instead of in a run, do not launch `shape`: use `/runwright:shape "<request>"`, which frames in your session and publishes with `runwright publish`.
