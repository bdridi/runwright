# The architect decides inside the run, by the same trust rule as product

Source: bdridi/runwright#305, interactive shaping with the director of 2026-12-26 (`shape-req-f377`).
Answers: #305

## Problem

`product-decides-by-trust` says who settles a product question, what holds the merge and where the choices are read.
The architect also decides inside a run, and that rule does not cover it: a choice of its own that loses stored data
holds nothing, and nothing lists it. The opposite risk is as real. A plan is made of choices: a rule read too broadly
("any migration, any new table, any change of contract") would call the director on about one run in three, while under
`full` the architect works alone today.

## Proposal

One rule for both roles. The architect decides, by the same trust levels as product, and the run never stops for it.
The merge waits for the director only when a choice **cannot be undone**, judged by its effect. It is one of these
three, a closed list, the same for product:

1. a value a user stored is lost or altered, and reverting the pull request does not bring it back;
2. the merge itself sends something outside (a mail, a payment, a publication), the project's usual release aside;
3. a program we cannot update ourselves stops working (a mobile app already installed, a partner's agent).

The choice names what is lost, sent or broken. When nothing can be named, the choice can be undone.

| Trust | Who decides a technical question | When the director reads |
|---|---|---|
| `full` | the architect, always | after the merge; before it when a choice cannot be undone |
| `review` | the architect, always | at the merge gate, when the project keeps it |
| `supervised`, or a project's own level | the director, by approving the plan; then the architect, unless something would be lost | at the plan gate, then at the merge gate |

The comment of the choices takes two kinds of choice from the architect: one that cannot be undone, and an accepted ADR
it amends. The second is there to be read, it holds nothing. Its other choices stay in the plan and in the code.

## Criteria

**C1: under `full` and `review`, the architect decides and the run goes on.** `@architect-decides-by-trust-C1`
Given a `build` run in `full` on "Accounts list", whose plan adds a table, adds a field to a contract and amends an
accepted ADR, then no question leaves the run and the merge waits for nobody. The amended ADR is in the pull request,
and the comment of the choices holds one line for it, "Decided by the architect"; the other decisions of the plan are
not in the comment. Given the same run in `review`, then it goes the same way, and the merge waits for the director as
it does today.

**C2: a choice of the architect or of product holds the merge only for what it loses, sends or breaks.** `@architect-decides-by-trust-C2`
Given a run in `full` whose plan rebuilds the accounts table and erases the owner's note of every account, then the run
goes on to its pull request and the merge waits for the director, with "the owner's note of every account" in the
reason. Given a plan that rebuilds the same table and keeps every value, then the merge waits for nobody. Given a plan
that removes a field an installed mobile app reads, then the merge waits; given one that only adds a field, it does not.
Given the plan is revised and no longer erases the notes, then the comment no longer lists that choice, and the merge
still waits, since a run never loosens its gates: the reason says that the choice that held it was dropped.

**C3: under `supervised`, approving the plan decides it.** `@architect-decides-by-trust-C3`
Given a run in `supervised` whose plan the director approved, when the developer asks the architect what to do with an
empty file, then the architect answers alone and no question leaves the run. When the answer would erase stored
accounts, then the director receives "architect asks owner: ..." with the architect's recommendation; the first-mate
and the captains carry the question and the answer, they never answer it. Given a project's own level that does not wait
on the plan, when the plan itself would erase stored accounts, then the director is asked the same way.

**C4: a product choice that cannot be built goes back to product first.** `@architect-decides-by-trust-C4`
Given product chose to show a live balance and the architect finds it infeasible, then the architect says why, product
is asked again, and the director hears nothing when product changes its choice. Given product maintains it, then the
director decides, whatever the trust, with both views. In both cases the comment lists only the last choice.

## Out of scope

- Whether the author declared every loss: `one-list-for-every-role`.
- Correcting a choice after the merge: bdridi/runwright#302, to widen to the architect.
- The question of a role that is itself being consulted (bdridi/runwright#88).
- Lifting a hold once set.
- The number of exchanges between roles: unchanged. A developer that already asked a question may reach it during the
  back and forth of C4, and the run then escalates as it does today.
- `shape` and `qualify`: the director decides there, live or on the result.

## Decisions

| Decision | Because | Set aside, and what would bring it back |
|---|---|---|
| "Cannot be undone" is judged by its effect, for both roles | The director does not want to be called "every four mornings" where the architect works alone today | The words "deleted or rewritten", if they want to read every migration that copies data |
| The architect lists only what cannot be undone, and the ADRs it amends | The plan is already on the issue; an amended ADR is worth finding again | Its answers given outside the plan too, if their trace is missed in `quick`, `strict-quick` and `heal` |
| Against an accepted ADR, the architect decides and amends it | It answers for the plan; past runs in `full` already did so | The director always; or the director for strategic ADRs (bounded context, contract between repos, storage), if some are commitments |
| Under `supervised`, approving the plan decides it | The director already reads twice, at the plan and at the merge | Every technical question to the director, if the level is chosen to follow each one |

## Glossary

- **choice** and **cannot be undone**: widened to both roles in `product-decides-by-trust`.
