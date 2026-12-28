# ADR 0012: users install the branch `dist`, which the release builds; `main` stays the only source

Status: proposed (shaping `shape-req-27ad`, 2026-12-28); accepted when its specs merge.
Extends: ADR 0005 (`runwright-shape` stays a folder of links on `main`; its built copy holds real files).
Feature: `plugin-ships-only-what-runs`.

## Context

The marketplace `bdridi/agent-plugins` names the whole repository, so Claude Code copies all of it (15 MB for 0.89.0)
where 1.3 MB runs. The director wants one folder per plugin holding only what runs, developers who keep working at the
root, and a release that builds the clean folder.

Observed with Claude Code 2.1.358, an isolated `CLAUDE_CONFIG_DIR` and local bare repositories behind an `https` URL:

- `git-subdir` accepts a `ref` and takes its version from the folder's own `plugin.json`;
- `git-subdir` drops the links that leave the folder: `plugins/runwright-shape` taken from `main` loses its 5 links;
- an entry naming the repo's root, once the root has no `plugin.json`, still "updates": to a plugin versioned by commit,
  without skills, which the launcher ignores;
- a `ref` that does not exist makes the update fail and keeps the installed version.

## Decisions

1. **`main` is the only source, and its layout does not move.** The code, the skills, the config and the workflows stay
   at the root; `.claude-plugin/plugin.json` and `release.md` too.
2. **The release builds the plugins on the branch `dist`.** It holds `plugins/runwright/` and `plugins/runwright-shape/`
   and nothing else. The build copies a closed list of what ships and follows links, so each folder holds real files. A
   file outside the list does not ship; a listed file that is missing fails the build.
3. **One push, all or nothing.** `main`, the tag `vX.Y.Z` and `dist` leave in the same `git push --atomic`. Each `dist`
   commit has the previous one as parent and names the `main` commit it was built from. Nobody else writes `dist`.
4. **The pull request proves the build, not only the root.** The suite builds the plugins in a temporary folder, checks
   the kinds of files they hold, and runs the built `runwright` from there with no clone in reach.
5. **The contract with the marketplace** is the name of the branch and the path of each folder:
   `{"source": "git-subdir", "url": "https://github.com/bdridi/runwright.git", "path": "plugins/runwright", "ref": "dist"}`.
   The entry changes only once a release has created `dist`. The root of `main` stays a valid plugin, so the former entry
   keeps working for whoever has not read the new one.

## Rejected

- **Moving the sources into `plugins/runwright/` on `main`.** One copy too, but it moves about 150 files, changes how
  every test and the proof reach the code, breaks the former marketplace entry from the merge until the entry changes,
  and leaves `runwright-shape` without its files under `git-subdir`.
- **A built copy committed on `main`.** Two copies of each file in every search and every worktree, an agent editing the
  one that is overwritten, and a copy that is stale by design between a merge and its release, so no proof can require
  the two to be equal.
- **Installing from the tag.** The marketplace would change at each release.

## Consequences

- A machine already on the version that creates `dist` keeps its whole-repo copy until the next version: Claude Code
  compares versions, not sources.
- `runwright-shape` in `dist` changes with each release, no longer with each merge, once a marketplace entry names it;
  that entry and its trial in a cloud session stay with #314.
- `docs/architecture.md` §1, §8 and §8.3, `README.md` and `AGENTS.md` say where to develop and what the release writes.
