# Shape light publishes: specs by a pull request the director merges, then the issues

Source: interactive shaping with the director of 2026-12-09 (`shape-req-9dda`), capability « shape light » (slice b).

## Problem

A shaping's specs must stay alive in the repo, and its issues on GitHub. Locally, `runwright publish` pushes, opens the
specs pull request, merges it and publishes the issues in one go. A cloud session cannot run it, and the director does
not want a merge on `main` without them: they want to read the specs one last time on GitHub. An issue published before
its spec is on `main` would point to nothing, and a `ready` one could start a building from a spec not yet merged.

## Proposal

On the director's go, the session pushes its branch and opens the specs pull request (the features and the ADRs; the
drafts of the issues travel in its description, never as a committed file), and creates no issue. The director merges it themselves. Once merged, the director tells the
session; the session checks on GitHub that the pull request is merged, then creates the issues itself, directly on
GitHub, always `proposed`, in Runwright's format.

The config does not say how to create a Runwright issue, only the names and values (`[fields]`: the status and size
fields; `[queue]`: the value of `proposed`). **The recipe is carried by the skill itself**, the one `runwright publish`
follows (`publish_issues`): the drafts in dependency order; an issue that already exists with the same title is taken
up, never created twice; the body gets the link to its spec on `main`, then the `toml # runwright` block of its repos;
the issue gets its type, its milestone, its *Blocked by* links to the issues already published, the status field set
to `proposed` only when empty, and the size field. A project without `.runwright/config.toml` gets plain issues
(title, body, *Blocked by*), and the session says so; it never creates a field, a type or a config. When the cloud
session cannot set the type, a field or a *Blocked by* link, the issue is still created and the session lists, issue by
issue, what the director sets by hand.

## Criteria

**C1: the go opens the pull request and creates no issue.**
Given features written and the architect's advice agreed, when the director says go, then the session pushes its
branch, opens a pull request carrying the specs and the ADRs, with the drafts in its description, gives its link, and no issue is created on
GitHub.

**C2: after the director's merge, the issues are created `proposed`, in Runwright's format.**
Given that pull request merged by the director on a Runwright project whose fields exist on GitHub, when the director
tells the session it is merged, then the session checks the merge on GitHub and creates one issue per draft,
dependencies first, each with its type, Runwright Status `proposed`, its size, its `toml # runwright` block, its
*Blocked by* links and the link to its spec on `main`, field names and values taken from the config; it lists them
(`#n title`, `proposed`) and reminds the director that nothing is built until an issue is `ready`. An issue published
this way is read by the director's machine (monitor, `runwright launch`) exactly as one from `runwright publish`. Whatever the session could not set (type, field, *Blocked by*) is listed,
issue by issue, for the director to set by hand; the issue is created anyway.

**C3: nothing is published from a pull request that is not merged.**
Given the pull request still open (or closed without merge), when the director says it is merged, then the session
creates no issue and says what it found (open, or closed without merge).

**C4: publishing again does not duplicate.**
Given issues already created for part of the drafts (a session interrupted midway), when the session publishes again,
then it creates only the missing ones and never resets the Status of an issue that already has one.

## Out of scope

- Merging the specs pull request from the session.
- Publishing `ready` from the cloud: always `proposed`; the director moves an issue to `ready`.
- Creating the GitHub fields or the Runwright config of a project: `/runwright:init-project` stays the way.
- Closing a shaped Opportunity or Capability as `runwright publish` does: a later feature if the director wants it.
