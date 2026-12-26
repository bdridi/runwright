# One list of what cannot be undone, for every role of a run

Source: bdridi/runwright#305, interactive shaping with the director of 2026-12-26 (`shape-req-f377`).
Answers: #305

## Problem

The author of a choice is the only one to say that it cannot be undone: when they forget, a loss is merged under `full`
and nobody sees it. Two other roles keep a list of their own, and an open one. The diagnoser holds the merge for "a
migration, a public contract, security, data loss, a change in the engine's protocol"; the reviewer escalates when a
change "touches a sensitive zone". Of the 27 past `heal` runs in `full`, 8 waited for the director at the merge; at
least 4 of them because of the diagnoser, and none of these 4 lost, sent or broke anything.

## Proposal

Every role of a building run reads the closed list of `architect-decides-by-trust`, and no other. The author declares;
the reviewer then reads the real diff against the list. A role that holds the merge names what is lost, sent or broken.
When it cannot name it, it holds nothing.

## Criteria

**C1: the reviewer holds the merge for a loss nobody declared.** `@one-list-for-every-role-C1`
Given a `build` run in `full` whose branch erases the owner's note of every account, and no choice says so, when the
reviewer finds nothing else to fix, then the branch is approved and the merge waits for the director, whose reason names
"the owner's note of every account" and the reviewer. Given the architect had declared it, then the merge waits once,
with the architect's reason. A reviewer never lifts a hold.

**C2: the reviewer no longer escalates for a sensitive zone.** `@one-list-for-every-role-C2`
Given a branch in `full` that adds a table and changes an authentication file, with nothing lost, sent or broken, when
the reviewer finds nothing to fix, then it is approved and the merge waits for nobody. Its other reasons to escalate
stay: it doubts its verdict, the change leaves the scope, a decision of the plan looks wrong.

**C3: the diagnoser holds the merge only for the list.** `@one-list-for-every-role-C3`
Given a `heal` in `full` whose remedy adds a CI check, corrects a total or refuses a past date, then the merge waits for
nobody. Given a remedy that erases stored accounts, then the run goes on to its pull request and the merge waits, with
what is lost in the reason. Given a `heal` in `review` or `supervised`, then its gates wait as they do today.

## Out of scope

- `quick` has no reviewer: there, the author stays the only one to say it.
- Security and CI as reasons of their own to hold the merge: removed, on purpose.
- The gates a trust level sets: unchanged.

## Decisions

| Decision | Because | Set aside, and what would bring it back |
|---|---|---|
| The author declares, then the reviewer checks on the real diff | A held merge costs the director one reading, the work is done; a forgotten loss is not caught up | The author alone; the reviewer alone holding the merge, if the architect still calls too often |
| The diagnoser and the reviewer take the same list, here | One mechanism for all, and this is where the director is called for nothing today | An issue of its own, later; security kept in the list, if they want to read those fixes before the merge |

## Glossary

No new word.
