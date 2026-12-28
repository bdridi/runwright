# An installed plugin holds only what makes it run

Source: interactive shaping with the director of 2026-12-28 (`shape-req-27ad`).

## Problem

Whoever installs Runwright receives the whole repository. Version 0.89.0 takes 16 MB in the Claude Code cache, and each
version kept there takes as much again: 12 MB of specs, 1.6 MB of tests, then the documentation, the decisions, the
change fragments and the repository's own rules. None of it is read when Runwright runs. What serves to develop
Runwright and what a user needs are mixed at the root, so nothing says which is which, and each new file ships by
default.

## Proposal

Each plugin of the repository has its own folder, which holds what its user needs and nothing else:

- `plugins/runwright/`: the main plugin;
- `plugins/runwright-shape/`: shape light, already there, kept as a plugin of its own.

Everything else in the repository serves to develop Runwright and is never installed. The marketplace
`bdridi/agent-plugins` points at the folder `plugins/runwright` of this repository, as it does for `kit/` of
`bdridi/harness`. The commands a user types to install and upgrade do not change.

The release notes ship: `runwright upgrade` tells the director what is new from them. The release made by GitHub on
each merge to `main` therefore writes the version and the notes in `plugins/runwright/`, before it tags and publishes.

**One copy of the code** (director's decision, 2026-12-28): the plugin's files live in its folder and are developed there,
as in `kit/` of `bdridi/harness`. The release writes only the version and the notes. Refused: developing at the root
and letting the release build the folder, which leaves two copies of each file on `main`, and the tests on the one the
user does not get. `AGENTS.md` says so to whoever develops Runwright: what goes in each plugin's folder, what stays
outside, and that the version and the notes are the release's to write.

**The switch** touches two repositories: this one, then the marketplace. A user who installs or upgrades around it must
end up with a plugin that works, or keep the one they have. In order:

1. just before the merge, the marketplace entry is pinned to the last tag released before the move;
2. the move is merged, and its release is green;
3. the entry points at the folder `plugins/runwright`, with no tag;
4. the director upgrades their machine.

Steps 1 and 3 are done in `bdridi/agent-plugins` by the director's session, on their word (2026-12-28), never by the run.
Accepted: between 2 and 3, whoever updates the plugin without refreshing the marketplace gets a copy with no skills; the
usual two update commands repair it after step 3.

## Criteria

**C1: only what runs is installed.**
Given a machine without Runwright, when the director installs `runwright@bdridi`, then the installed folder holds no
specs, no tests, no `docs/`, no change fragments, no `AGENTS.md` and no `.github/`, and it takes less than 4 MB.

**C2: the installed plugin does everything it did.**
Given that installed folder alone, with no clone of the repository, when the director sets up the machine, launches a
workflow, opens the dashboard and reads a role's instructions, then each works as before the move.

**C3: a machine already installed upgrades with the same commands.**
Given a machine on the last version before the move, when the director updates the marketplace and the plugin, then runs
`runwright upgrade`, then the machine is on the new version, the report shows its release notes, and the projects, the
runs and the settings of `~/.runwright/` are untouched.

**C4: a development file never ships by accident.**
Given a pull request that puts a spec, a test or a screenshot in `plugins/runwright/`, that makes a link leave that
folder or a command need a file outside it, or that brings a plugin's folder back at the root, when the proof runs, then
it is red and names the file.

**C5: a merge still releases, in the plugin's folder.**
Given a change fragment merged to `main`, when GitHub makes the release, then the new version and its notes are in
`plugins/runwright/`, the fragment is gone, the tag and the GitHub release carry that version, and a machine that
updates the plugin receives it. The merge that makes the move is itself released this way.

## Out of scope

- Repairing or evolving shape light, and its entry in `bdridi/agent-plugins`: the director handles it apart (#314, #292).
  Here it only keeps its own folder, and its links follow the files that move. Pointing `bdridi/agent-plugins` straight
  at its folder does not work yet: its links are lost on the way, it needs real files.
- Rewriting the git history: the old files stay in it, they are no longer installed.
- Removing the versions already in a user's Claude Code cache.
