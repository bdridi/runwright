# A role reads the rules and skills its config names, wherever they live

Source: bdridi/runwright#281 (Runwright ships bare), its first feature. #281 stays open: this feature does not answer
the whole of it (see *Out of scope*).

## Problem

A director who keeps their own rules and skills in their own repository cannot give them to a role. A rule must be
copied into a `philosophy/` folder, carry a header that names Runwright's roles, and belong to one of five sets fixed in
the code; a skill reaches a role only if the agent's tool happens to have it installed. What is only listed as a path to
open later is seldom opened: the meditations were, in 29 role sessions out of 401.

A skill the prompt asks for at the start is loaded: over the 1,198 role sessions kept on the director's machine
(2026-12-26), the role's own skill was loaded within the first three tool calls in 1,141 (95 %). So a named skill is
asked for the same way, and a rule, one sentence long, is written in the prompt itself.

## Proposal

The config names, per role, the **rules** and the **skills** it reads. The files stay where the director keeps them,
and say nothing of Runwright.

```toml
# ~/.runwright/config.toml
[skills]
paths = ["~/.claude/skills", "~/.agents/skills"]   # where a skill is looked up by name; these are the defaults

[roles.developer]
rules  = ["~/harness/kit/rules/tdd"]               # a file, or a folder
skills = ["tdd", "~/harness/kit/skills/clean-code"]   # a name, or a path
```

- **A rule** is a markdown file; its id is its file name without `.md`, whatever that name is. A folder gives every
  markdown file it holds, subfolders included. The role's prompt holds the rule's text under its id.
- **A skill** is a folder with a `SKILL.md`. A name is looked up in the folders of `[skills] paths`, in their order: the
  first that has it wins. The prompt asks to load it before starting, by its name and the path of its `SKILL.md`: a tool
  that knows the name loads it, any other reads the file.
- **A path** may start with `~`; a relative one counts from the project's folder, so a project shared with a team can
  commit its rules and name them.
- **The order of a turn**: the role's skill, its method, its extensions, its named skills, its named rules. The
  precedence does not change: the role's core always wins, and a role file beats a rule.
- **The layers** merge as for any other setting: a list the project gives replaces the machine's for that role and that
  key, and an empty list removes it. A project that only wants to add a sentence has `roles/<role>.extend.md`.

This feature adds the mechanism **beside** today's philosophy and removes nothing. Until the plugin's own rules leave, a
named rule takes the place of a philosophy rule of the same id in that role's prompt, so no id is read twice.

`runwright instructions --role <role>` prints the same skills and rules as the role's turn, so a live shaping reads them
too.

**The agents** (director, 2026-12-26). The first-mate and the captain have the same two keys, in `[agents.first-mate]`
and `[agents.captain]`, and read them through `runwright instructions`, as they read their role files. The first-mate
serves every project, so only the machine's config names what it reads: a project's file is never read for it, and a
relative path, which would count from a project's folder, is reported as not found. A captain belongs to a project:
machine, then project. What an agent reads is not in a run's fingerprint, which lists what the run's roles read.

## Criteria

**C1: a role reads what its config names, and only that role.**
Given a machine config that names for the developer a folder holding `R-red-test.md` and, in a subfolder,
`R-independent-tests.md`, and the skill `tdd`, when a developer turn starts, then its prompt asks to load `tdd` before
starting, then gives the text of both rules, each under its id, after the role's method and extensions; `R-red-test`
appears once, with the director's text, even on a project that lists the set `tdd`. The reviewer, for which nothing is
named, has neither the skill nor the two texts. Given a project config with `rules = []` for the developer, then a
developer of that project reads none of the named rules, still loads `tdd`, and the other projects are unchanged.

**C2: every skill the prompt names has its path, whatever the agent tool.**
Given a developer whose `cli` is not `claude`, with the skills `tdd` (a name) and `~/harness/kit/skills/clean-code` (a
path), when its prompt is written, then the role's own skill, `tdd` and `clean-code` are each named with the full path
of an existing `SKILL.md`. Given `tdd` in both folders of `[skills] paths`, then the path is that of the first. The
prompt of a role whose `cli` is `claude` names the same skills and the same paths.

**C3: what cannot be read is never silent.**
Given a developer whose config names the rule folder `~/harness/kit/rules/tddd`, which does not exist, and the skill
`tdx`, found in no folder of `[skills] paths`, when the director runs `runwright doctor`, then one warning per entry
names the role and the entry; when they launch a run, the launch prints the same warnings and starts, and the
developer's prompt holds only what was found. A named folder without any rule, and two named files with the same id for
one role (the first named is read), are warnings too.

**C4: a run records the rules and skills its roles read, and a review cites them.**
Given the developer of C1, when a run is launched, then the instructions fingerprint lists `R-red-test`,
`R-independent-tests` and the `SKILL.md` of `tdd`, each with its hash, and none by its place on the disk. Given the
director then edits `R-red-test.md` only, then the next run's fingerprint differs by that file's hash alone. Given a
reviewer for which `R-no-dead-code` is named, when it rejects a branch that breaks it, then its report carries
`rules_broken: ["R-no-dead-code"]`.

**C5: the first-mate reads what the machine names for it, and nothing a project names.**
Given a machine config that names for the first-mate the rule `R-say-it.md` and the skill `watch` by its path, when it
runs `runwright instructions --role first-mate`, with or without `--project`, then the output asks to load `watch`,
with the path of its `SKILL.md`, and gives the rule's text under its id. Given a project config that names another rule
for the first-mate, then `runwright instructions --role first-mate --project <that project>` does not print it.

## Glossary

- **rule** (`[roles.<role>] rules`, UI « rule »): a short text an agent always reads, one per file, its file name
  being its id. A **named rule** is one the config names for a role, by the path of its file or of a folder.
- **skill** (`[roles.<role>] skills`, UI « skill »): a folder with a `SKILL.md`. A **named skill** is one the config
  names for a role, by its name or its path, loaded before the role starts. The role's own skill stays
  `[roles.<role>] skill`, in the singular.

## Out of scope

Still to shape from #281, each a feature of its own:

- **The example to start from**: the commented block that attaches https://github.com/bdridi/harness role by role, in
  the machine's and the project's config, and its page in the documentation. Here the new settings only appear in the
  config files as any setting does, commented, with their default.
- **The bare plugin**: the plugin's values, rules, meditations and sets leave; the preview's rule and mechanics and the
  numbering of criteria go into the roles' cores; what becomes of a project's `[philosophy] sets` and `philosophy/`
  folder. It must come after this feature, or a director's roles would lose their rules before they can name their own.
- **Shape light**: where a cloud session, which has no machine layer, gets its rules and skills.

Not planned here:

- Controlling what the agent tool loads by itself (its global file, `AGENTS.md`, its installed skills).
- Measuring the effect of a change of rules: #130.
- Listing Runwright in the marketplace `bdridi`.
