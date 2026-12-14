# ADR 0008: a mission is a Mission issue, its items are its sub-issues, an issue belongs to the mission of its parent

Status: accepted (build of bdridi/runwright#216, 2026-12-14).
Replaces: the milestone as the container of a mission (docs/architecture.md §6, §7, §8).

## Context

A mission used to be a GitHub milestone: its orders were in the milestone's ```` ```toml # runwright ```` block, its
programme was the milestone's issues, its captain was `captain:<project>:<milestone>`, and `routing.mission_of` matched
an issue's milestone. The director wants milestones back for what GitHub made them for, a product's releases (MVP,
V2...). An issue must be able to sit in a release and in a mission at once.

## Decisions

1. **A mission is an open issue of type `Mission`.** Its orders are the ```` ```toml # runwright ```` block of its
   body (same keys as before: `objective`, `budget_usd`, `workflows`, `charter`, `[config]`...). `mission start`
   refuses an issue that is missing, closed, of another type, or whose block is absent, invalid or has no `objective`.
2. **Its items are its GitHub sub-issues, in GitHub's order.** Only the direct sub-issues count: a sub-issue of a
   sub-issue is not an item. GitHub gives an issue one parent, so an issue is in at most one mission.
3. **An issue belongs to a mission when its parent is the mission's issue.** The codeHost port reads `parent` with
   every issue (`Issue.parent: int | None`, one GraphQL field, no extra call), so `routing.mission_of`, `owner_of` and
   the captain's `next` keep deciding without a new GitHub read.
4. **Names.** Mission id `<owner/repo>#<n>`, captain address `captain:<owner/repo>:<n>`. The stored mission keeps the
   issue's number (`issue`) and title (`title`); the title is the mission's display name (box, terminal, dashboard).
5. **Putting an issue in a mission is a command.** `runwright mission add` makes issues sub-issues of the mission's
   issue (codeHost `add_sub_issue`, GraphQL `addSubIssue`, never replacing another parent). A shaping attached to a
   mission makes every issue it publishes a sub-issue of that mission. The `milestone` of a draft or of `file-issue`
   is a release, never a mission.
6. **Legacy missions are closed, not converted in place.** A stored mission without `issue` (a milestone mission
   started before this change) routes nothing to its captain and is not probed; `doctor` warns about it with the path:
   create the Mission issue with the same block, `runwright mission add --from-milestone <m>` to fill it, close the old
   mission, start the new one.

## Consequences

- The engine is untouched: `routing` is shared, and the rule stays one comparison.
- One GraphQL field more per issue read; the monitor's programme probe reads `subIssues` instead of a milestone.
- `get_milestone` leaves the port; `milestone_issues` stays only to migrate a legacy mission.
