---
name: launch
description: Launches a Runwright workflow (shape, build, quick, strict-quick, heal, qualify, spike, or one of the project's own) on an issue or a request, from the project's home folder. Use as `/runwright:launch <workflow> #<issue> [#<issue>…] | "<request>" [full|review|supervised]` (several issues only for `shape`), e.g. `/runwright:launch shape "let a user export their data"` or `/runwright:launch quick #42`.
usage: '/runwright:launch <workflow> #<issue> [#<issue>…] | "<request>" [full|review|supervised]'
examples:
  - '/runwright:launch quick #42'
  - '/runwright:launch shape "let a user export their data"'
---

# launch

A workflow is not a skill: it is a YAML file played by a run (`runwright run`), in its own tmux window. You only start it.

Played only when the director types it, or by the first-mate or a captain. A session playing a role never plays it: it gives the command instead.

1. **Read the arguments**: the workflow name, then `#<n>` (an issue; `shape` takes several, `#120 #123`) or a quoted text (a request), then an optional trust level.
   No workflow named: run `runwright workflows`, show the list to the director and ask which one. A shaping workflow
   (`input: issue_or_request`) takes a request, or backlog issues (Ideas, Needs): their titles, bodies and comments are the request;
   a building workflow (`input: issue`) takes one issue.
2. **Find the project**: `project` in `.runwright/config.toml` of the current folder. Missing: offer `/runwright:init-project`.
3. **Launch**, from the project's home folder:

```sh
runwright launch <workflow> --project <owner/repo> (--issue <n> [<m>…] | --request "<text>") [--trust <level>] [--gate <gate>=ask]
```

4. **Report** the run id it prints, and where to follow it: `runwright status`, the dashboard (`runwright dashboard`,
   http://127.0.0.1:7800). A refusal is printed in English with its reason (capacity, owner, *Blocked by*, unknown
   workflow): give it to the director as is, never work around it.

The run's trust level sets its gates (the `plan` of a `build`, the `diagnosis` of a `heal`,
the `merge` of a building, the `ready` of a `shape`): `full` passes them all, `review` waits for the director
at the merge, `supervised` at every gate. It comes from the issue's `Runwright Trust` field (else the config's `[trust] default`); `--trust` and `--gate`
can only tighten it: to loosen, edit the issue. A gate that waits escalates to the first-mate, who asks the director;
the answer goes back with `runwright remedy <run> approve|revise [--instruction "..."]`, and merging the pull request on
GitHub approves a `merge` gate. You never play the workflow's roles yourself.

To shape **live with the director** instead of in a run, do not launch `shape`: use `/runwright:shape "<request>"`, which frames in your session and publishes with `runwright publish`.
