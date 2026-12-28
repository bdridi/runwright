# ADR 0012: each plugin is developed in its own folder, the one users install

Status: proposed (shaping `shape-req-27ad`, 2026-12-28); accepted when its specs merge.
Amends: ADR 0005 (the links of `runwright-shape` follow the files that move).
Feature: `plugin-ships-only-what-runs`.

## Context

The marketplace `bdridi/agent-plugins` names the whole repository, so Claude Code copies all of it (15 MB for 0.89.0)
where less than 2 MB runs. Observed with Claude Code 2.1.358, an isolated `CLAUDE_CONFIG_DIR` and local repositories
behind an `https` URL:

- `git-subdir` installs the folder alone and takes the version from the folder's own `plugin.json`;
- it drops the links that leave the folder: `plugins/runwright-shape` loses its 5 links that way, and keeps them, as
  real files, from the marketplace this repository carries;
- once the root has no `plugin.json`, an entry that still names the root "updates" to a plugin versioned by commit,
  without skills, which the launcher ignores; an entry pinned to an earlier tag keeps installing that tag.

## Decisions

1. **The plugin's files live in `plugins/runwright/` and are developed there** (director's decision, 2026-12-28): one copy
   of the code, and the tests read the folder the user receives. The folder is self-contained: no link leaves it, and
   it reads no file above it.
2. **What develops Runwright stays outside**: tests, specs, docs, change fragments, CI, `bin/release` and its module.
3. **The version and the notes are in the plugin's folder and only the release writes them**:
   `plugins/runwright/.claude-plugin/plugin.json` and `plugins/runwright/release.md`.
4. **The proof command does not change.** A run reads it from the project's folder, not from its branch: the tests put
   the plugin's folder on Python's path themselves.
5. **The contract with the marketplace** is the path of the folder, on the default branch:
   `{"source": "git-subdir", "url": "https://github.com/bdridi/runwright.git", "path": "plugins/runwright"}`.
   Moving or renaming the folder breaks every install: it takes a new switch.
6. **The switch has three steps**: pin the former entry to the last tag before the move; merge the move and let it be
   released; point the entry at the folder. The entry never names the folder before a release has written its version.

## Refused

- **Developing at the root, the release building the folder on `main`**: two copies of each file, one of them stale
  between a merge and its release.
- **The release building the folders on a branch of their own**: one copy on `main`, but the tests and the developer
  work on another tree than the one users get.

## Consequences

- `runwright-shape` keeps its links and its place in the repository's own marketplace. A `git-subdir` entry for it needs
  real files instead of the links: #314 decides how.
- A link to `release.md` at the root of `main` is broken: the site's documentation holds one in each language.
