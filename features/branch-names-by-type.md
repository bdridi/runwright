# Branch names: a prefix per issue type, from a layered table

Source: interactive shaping with the director of 2026-12-09 (`shape-req-f577`).

## Problem

Every branch a run creates is named `runwright/<issue>-<slug>` (a shaping: `runwright/shape-<issue or run id>-<slug>`),
built in one place (`_branch_name`, `runwright/actions.py`). The name says who made the branch, which the pull request
and the run already say, and not what the work is: a feature, a fix and a chore all look the same in `git branch`, on
GitHub and in the dashboard. The project cannot change it.

## Proposal

A branch is named `<prefix>/<issue>-<slug>`: no `runwright` mention. The prefix comes from the issue's type, through a
table `[branches]`, layered like `[trust]`: plugin `config/default.toml` < machine `~/.runwright/config.toml` < project
`.runwright/config.toml`. The key `"*"` is the fallback for an issue with no type, or a type absent from the table.

Default table (plugin):

```toml
[branches]
Feature     = "feat"
Bug         = "fix"
Task        = "chore"
Spike       = "spike"
Capability  = "shape"
Opportunity = "shape"
"*"         = "chore"
```

A shaping run (`family: shaping`, and `runwright workspace`) is always prefixed `shape`, whatever the issue's type: its
branch carries specs, not the issue's work. A shaping with no issue keeps the short run id in place of the number:
`shape/<run id short>-<slug>`.

The slug is unchanged: the issue's title (a shaping without issue: the request), ASCII, lower case, 40 characters at most.

## Criteria

**C1: a building branch takes its type's prefix.**
Given the default table, when a run starts building Feature #148 "Captain card: meet the mission's captain", then its
branch is `feat/148-captain-card-meet-the-mission-s-captain`. A Bug #107 gets `fix/107-…`, a Task `chore/…`, a Spike
`spike/…`. An issue with no type, or of a type the table does not name, gets `chore/…`.

**C2: the layers override the plugin, key by key.**
Given a machine config with `[branches] Task = "task"` and a project config with `[branches] Bug = "bugfix"`, when that
project builds a Task and a Bug, then their branches are `task/…` and `bugfix/…`; a Feature stays `feat/…`.
`runwright effective` shows the `[branches]` values with the layer each comes from, like the other tables.

**C3: a shaping branch is always `shape/`.**
When the director opens `runwright workspace "Branch names by issue type"`, then the branch is
`shape/<run id short>-branch-names-by-issue-type`. When a `shape` run starts on Opportunity #124, then its branch is
`shape/124-…`; on a Feature #60, `shape/60-…` too.

**C4: a branch already created keeps its name.**
Given a run that created `runwright/150-…` before the upgrade, when it resumes after it, then it goes on with
`runwright/150-…`; existing branches are neither renamed nor deleted.

**C5: an invalid prefix is refused before any branch is created.**
A prefix must be a non-empty, valid git ref component: letters, digits, `.`, `_`, `-` and an inner `/`; no `..`, no
space, no leading or trailing `/` or `.`. Given a project config with `[branches] Bug = "my fix"`, when a run starts on
a Bug of that project, then it creates no branch and fails with `invalid branch prefix "my fix" for branches.Bug
(project): use letters, digits, '.', '_', '-' or an inner '/'`; and `runwright doctor` reports the same key, value and
layer. The same holds for `""`, `"a..b"` and `"fix/"`.

## Release note

New branches no longer start with `runwright/`: a project whose CI or branch protection matches `runwright/*` must
match the new prefixes (`feat/`, `fix/`, `chore/`, `spike/`, `shape/` by default, or its own `[branches]`).

## Out of scope

- Translating or rewording a French request into an English slug (a shaping without issue keeps the director's words, accents dropped).
- Cleaning up old `runwright/…` branches, locally or on GitHub.
- A prefix chosen by the workflow (a type, Spike included, is enough).
- Creating the Spike type on the GitHub repos: the director does it; Runwright already files `--type Spike`.
