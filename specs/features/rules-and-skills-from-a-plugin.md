# A role's rule or skill is named from an installed plugin

Source: interactive shaping with the director of 2026-12-28 (`shape-req-d24f`).

## Problem

A director attaches rules and skills to a role by their path (`named-rules-and-skills.md`). Rules and skills that come
as a Claude Code plugin have no path to name: the plugin is installed in a folder that holds its version
(`~/.claude/plugins/cache/bdridi/runwright/0.89.2/`), and the folders of the versions before stay beside it. A config
that names that folder goes on reading the old rules after an upgrade of the plugin, and nothing says so. A skill of a
plugin is not in `~/.claude/skills` either, so its name alone is not found.

So the harness Runwright proposes (`bdridi/harness`, the plugin `mainstay`) can only be attached from a clone, by
paths written by hand, as on the director's machine today.

## Proposal

A rule or a skill is named in one of two ways, in the same lists (`[roles.<role>] rules` and `skills`,
`[agents.first-mate]`, `[agents.captain]`), in the machine's file or a project's:

- **by its path**, as today: nothing changes for a config that names paths;
- **from its plugin**: the config names the plugin and what it holds, never the folder it is installed in. Runwright
  finds the folder of the version Claude Code has installed each time it reads the role's instructions.

```toml
[roles.developer]
rules  = ["mainstay:rules/tdd", "~/my-rules/R-no-dead-code.md"]   # from a plugin, and by a path
skills = ["mainstay:tdd", "clean-code"]                          # from a plugin, and by a name of [skills] paths
```

`<plugin>:<skill>` is the name Claude Code itself gives a plugin's skill, and `<plugin>:<path in the plugin>` gives a
rule file or a folder of rules (ADR 0013). An entry that starts with `/`, `~` or `.` stays a path, and a skill's name
without `:` is still looked up in `[skills] paths`. Two installed plugins of the same name are told apart by their
marketplace, as Claude Code does: `mainstay@bdridi:rules/tdd`.

A relative path whose first folder holds a `:` is now written `./<path>`; no other path changes. Everything else is
`named-rules-and-skills.md` unchanged: a rule's id is its file name, a folder gives every markdown
file it holds, the prompt names every skill with the path of its `SKILL.md`, the fingerprint lists hashes and no place
on the disk, a list of the project replaces the machine's.

Runwright still knows nothing of any harness: it only knows how to find an installed plugin.

## Criteria

**C1: a role reads the rules and loads the skills its config names from a plugin.** `@rules-and-skills-from-a-plugin-C1`
Given the plugin `mainstay` installed, and a machine config that names for the developer the rule folder `rules/tdd`
and the skill `tdd` of that plugin, when a developer turn starts, then its prompt asks to load the skill before
starting, by the name Claude Code gives it and the full path of its `SKILL.md` in the installed plugin, then gives the
text of each rule of the folder under its id. `runwright instructions --role developer` prints the same. A developer
whose `cli` is not `claude` gets the same skills, paths and rules.

**C2: after an upgrade of the plugin, the next run reads the new version, and nobody edits the config.**
`@rules-and-skills-from-a-plugin-C2`
Given the developer of C1 and a first run, when the director upgrades `mainstay` to a version where the text of one
rule changed, and launches a second run, then the developer's prompt holds the new text, the fingerprint of the second
run differs from the first by the hashes of what changed, and `~/.runwright/config.toml` is byte for byte the same. The
folder of the former version, still on the disk, is not read.

**C3: a plugin that cannot be read is never silent.** `@rules-and-skills-from-a-plugin-C3`
Given a config that names for the developer a rule of the plugin `mainstay`, which is not installed, when the director
runs `runwright doctor`, then one warning names the role, the entry and the plugin, and says to install it; a launch
prints the same finding and starts, and the developer's prompt holds only what was found. Given the plugin installed
but without the rule folder or the skill named, then the warning names the entry as not found in that plugin. Given two
installed plugins named `mainstay`, from two marketplaces, then nothing is read for the entry and the warning names
both and asks to write the marketplace. Given `mainstay` installed for one project only, then it is not read and the
warning says to install it for the user. Given Claude Code's list of installed plugins cannot be read, then the warning
names that file, and no folder is guessed.

**C4: a path is read as before.** `@rules-and-skills-from-a-plugin-C4`
Given a machine config that names for the developer the folder `~/harness/kit/rules/tdd` and the skill `tdd`, found in
`~/.claude/skills`, and for the reviewer a rule of the plugin `mainstay`, when their turns start, then the developer
reads what it read before this feature, the reviewer reads the plugin's rule, and neither reads the other's.

## Out of scope

- Installing a plugin: Runwright reads what Claude Code has installed. The setup that offers the harness is
  `setup-offers-the-harness.md`.
- A plugin installed by another agent tool than Claude Code.
- Shape light (bdridi/runwright#292, where a cloud session gets its rules and skills): a cloud session may have a
  plugin installed, which this feature may answer; it is shaped there.
- Pinning a role to one version of a plugin.
