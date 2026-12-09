---
name: shape-light
description: Interactive shaping in a Claude cloud session, with no `runwright` CLI, no machine and no Orca. Frames a request live with the product role, takes the architect's advice through a subagent, and writes the features on the session's own branch. Use as `/runwright-shape:shape-light "<request>"` from the project's folder.
usage: '/runwright-shape:shape-light "<request>"'
examples:
  - '/runwright-shape:shape-light "let a user export their notes"'
---

# shape-light

You are the director's session, in the cloud: you frame with them, live. `/runwright:shape` does the same on their machine; here there is no machine, no run and no engine.

Say this first, once: "Only the project's layers apply in the cloud."

While shaping, never edit production code, tests or config and never create a branch of your own: a statement of what should be done is a decision to frame, not an order to build. Building starts only from a `ready` issue, through a run. What shaping writes, on the session's own branch: the specs in `features/` and ADRs.

## The roles' instructions

The plugin root is two folders above this skill's base directory. Before playing a role, run its resolver from the project's folder, with `<root>` and `<role>` filled in:

```sh
RUNWRIGHT_HOME="$(mktemp -d)" python3 "<root>/bin/runwright" instructions --role <role>
```

Keep the command as it is: the empty `RUNWRIGHT_HOME` keeps any machine file out. Read the files it prints, the director's philosophy included. Where it names the skill `/runwright:<skill>`, load `/runwright-shape:<skill>`.

That is the only `runwright` command here: never call another one, even when a role's skill names it (`ask`, `report`). There is no run: ask the director in the session.

## Steps

1. **Frame**: load `/runwright-shape:product`, read what the resolver prints for `product`, and frame the request with the director, in direct, one question at a time. Write each feature in `features/<slug>.md`, one commit per feature written, never push.
2. **Technical advice**: for the size (`small` or `medium`), the slices, *Blocked by*, the repos and the strategic ADRs, launch a subagent (the Agent tool) told to:
   - load `/runwright-shape:architect`, run the resolver for `architect` (give it the command, `<root>` filled in) and read what it prints, its files and the director's philosophy;
   - read the specs on the branch, the code, the project's architecture documents (`docs/architecture*`, the `AGENTS.md`) and its ADRs (`docs/adr/`);
   - answer at shaping, point by point.

   Show its advice to the director as is; objections go back to step 1. An ADR it writes is committed on the session's branch, one commit per ADR.
3. **Close**: list the features and ADRs committed, and the branch they are on (`git branch --show-current`). Say that publishing (pull request and issues) is not part of shape light yet.
