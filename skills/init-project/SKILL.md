---
name: init-project
description: Bootstraps a project for Runwright, once: its `.runwright/config.toml` (project, repos, proof command, overridden roles), its AGENTS.md, and the GitHub issue types and fields (Runwright Status, Runwright Size, Runwright Trust) of its queue, then has each agent tool ask once whether it trusts the project's repositories. Use in a project's home folder before the first launch, or when `runwright launch` refuses for lack of a config.
usage: '/runwright:init-project'
examples:
  - '/runwright:init-project'
---

# init-project

You bootstrap the current project, from its home folder. Ask the director only what you cannot read from the repo, and show what you write before writing it.

1. **`.runwright/config.toml`**: ask the director which rule sets the project applies. Write only the **active** part, what this project needs:

```toml
project = "<owner>/<repo>"     # the GitHub repo that holds the issues
# Without `repos`, the project is one repo: this folder. A multi-repo project lists each, in the order its developers
# usually play:
# [[repos]]
# name = "specs"                     # the home: specs and plans, never code unless an issue names it
# path = "<absolute path of its clone>"
# role = "home"
# [[repos]]
# name = "api"
# path = "<absolute path of its clone>"
# proof = "<the proof command of this repo>"
# ci_required = false                # this repo has no CI on its pull requests

[proof]
command = "<the command whose success means green, e.g. make test>"

# the rule sets of the director's philosophy this project applies, among "tdd", "bdd", "ddd", "clean-code" and "ux"
# (`ux` when it has screens). A set left out is not applied, except `clean-code` by the reviewer and `tdd` by the diagnoser
[philosophy]
sets = ["<the sets the director chose>"]
```

   Add an override only when the director asked for it (a role's model, `[ci] required = false`, a trust level, a trigger...). Then run `runwright config --complete`: it adds every other setting of a project, commented out, with its default value and explanation, without changing a value. Safe to rerun; on a project that already has a config, running it is all this step does. Each role's `rules` and `skills` are written with an example (the harness https://github.com/bdridi/harness, cloned in `~/harness`), commented like the rest: leave them so unless the director asks for rules of this project alone, since the machine's file is where their own rules and skills are named.

   A role's skill is its core, which no file changes; its method can be changed per project (diagnoser, developer, reviewer, architect, product). `.runwright/roles/<role>.extend.md` adds to it (how this project reproduces a bug, runs its harness, names its tests), `.runwright/roles/<role>.override.md` replaces it, and `.runwright/roles/<role>.md` is still read as an extend. Create them only when the director has something to say. A project may also hold `.runwright/philosophy/` (`values.md`, `rules/R-<name>.md`, `meditations/<id>.md`), the director's values, rules and meditations that every agent applies, created only when the director has something to say.

   **Parallel runs share the machine.** Each run gets `RUNWRIGHT_RUN_SLOT`, `RUNWRIGHT_PORT_BASE` and `RUNWRIGHT_PORTS_PER_RUN`: the proof receives them in its environment, and workers are told to export them. If the proof or the e2e tests start servers, have the project map its ports onto them, with its usual ports as fallback outside a run (e.g. `E2E_PORT=${RUNWRIGHT_PORT_BASE:-8788}`, the next server on `RUNWRIGHT_PORT_BASE + 1`); a project that keeps fixed ports collides as before.

   The proof is the project's: it reads only its own worktree, never another repo's folder. Merging rules: `config/default.toml`, then the machine, then this file.
2. **`AGENTS.md`**: create it, or add to the existing one (never overwrite) the project's technical rules and its domain notes, and, for a UI, how to run a preview. Rules say what, never with what.
3. **GitHub**: the issue types `Feature`, `Bug`, `Task`, `Slice`, `Opportunity`, `Idea`, `Need`, `Spike`, `Mission` (the issue of a mission: its orders are its block, its items its sub-issues; no status cell triggers it), and, on the repo owner's issues, three single-select fields created with their full option lists (names from `[fields]`): `Runwright Status` (proposed, qualified, ready, rework, running, to-approve, approved, blocked), `Runwright Size` (tiny, small, medium, large) and `Runwright Trust` (full, review, supervised). Create all options at once: GitHub's API cannot add an option to an existing field without erasing the values set on issues. A field that exists but lacks an option is never changed by Runwright: tell the director to add it in the owner's issue field settings. A project with older fields (`Runwright status`, `Size`, `Trust`, `Mode`): once the new fields exist and no run is live, `runwright dock`, `runwright migrate-fields --project <p>`, then `runwright sail`; deleting the old fields is the director's action, never yours. If GitHub refuses (a personal account needs `gh auth refresh -h github.com -s user`), give the director the message as is.
4. **Trust.** Run `runwright trust` in the background (it waits for the director, up to 10 minutes per question); as soon as it says a tool opens, tell the director to open `runwright attach <project>` in their own terminal and answer the tool's question; report its lines. Never answer the question yourself, never write a tool's trust.
5. **Check**: `runwright workflows --project <alias>`, and tell the director what was created, what already existed (never modified), and what is left for them.

Change only these files, plus `.gitignore`; on GitHub only the types and fields.
