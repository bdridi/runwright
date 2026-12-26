# Product decides inside the run, by trust level, and its choices are listed on the issue

Source: bdridi/runwright#291 (qualified `reshape`), interactive shaping with the director of 2026-12-26
(`shape-req-a516`).
Answers: #291

## Problem

The director frames the work, then wants to be left alone without losing control of the product. Today a product
question raised in a run can be settled by the first-mate or a captain, product's own criteria to ask the owner do not
depend on the trust given to the run, and the choices product makes alone are buried in its reports. One of them was
even credited to the director, who had never seen it.

## Proposal

In a building run (`build`, `quick`, `strict-quick`, `heal`), product settles the product questions, within limits set
by the trust level:

| Trust | Who decides | When the director reads |
|---|---|---|
| `full` | product, always | after the merge; before it when a choice cannot be undone |
| `review` | product, always | at the merge gate, when the project keeps it |
| `supervised`, or a project's own level | the director, on product's recommendation | at the question |

A choice **cannot be undone** when it is one of these three, a closed list, judged by its effect (reworded by
`architect-decides-by-trust`, which gives the same rule to the architect):

1. a value a user stored is lost or altered, and reverting the pull request does not bring it back;
2. the merge itself sends something outside (a mail, a payment, a publication), the project's usual release aside;
3. a program we cannot update ourselves stops working.

The choice names what is lost, sent or broken. When nothing can be named, it can be undone.

Product still chooses and the run goes on to its pull request, but the merge waits for the director's yes, whatever the
trust.

The first-mate and the captains carry a product question to the director and carry the answer back; they never answer
it. An escalated question says which role asks it.

Every choice is listed in one comment on the issue, kept up to date. A choice is listed when it changes what a person
sees, a business rule, a word or a criterion; the smaller ones are not.

Product wins on what and why, the architect on how. A choice the architect calls infeasible goes back to product, then
to the director if product maintains it; one against an accepted ADR is the architect's (`architect-decides-by-trust`).

## Criteria

**C1: under `full` and `review`, product chooses and the run goes on.** `@product-decides-by-trust-C1`
Given a `build` run in `full` on "Accounts list", when the developer, playing its node, asks product whether an
empty account shows 0 € or is hidden, and the spec does not say, then product answers with its choice, the developer
goes on, and no question leaves the run. Given the same run in `review`, then it goes the same way, and the merge waits for the director as it
does today.

**C2: a choice that cannot be undone holds the merge, even under `full`.** `@product-decides-by-trust-C2`
Given a run where product chose alone to erase the closed accounts already stored, whatever its trust, then the run goes
on to its pull request and the merge waits for the director, with that choice given as the reason. Given a run in `full` whose
only choice is "an empty account shows 0 €", then the merge waits for nobody. Given the
director made the irreversible choice themselves, then it adds no hold.

**C3: under `supervised`, the director decides, and the question says who asks.** `@product-decides-by-trust-C3`
Given a run in `supervised`, or launched with `--trust supervised` on an issue in `full`, or in a level the project
defined itself, when the same question comes, then the director receives a question that reads "product asks
owner: ..." with product's recommendation. The comment of C4 records the director's answer word for word, and the
developer goes on with it. If the first-mate or a captain settled it alone, the comment names them, not the director.

**C4: the choices are read in one comment, each with its true author.** `@product-decides-by-trust-C4`
Given a run where product made two choices and the director one, then the issue has one comment listing the three, each
with its question, the choice, the reason, the option refused, the spec it touches and who decided. A choice made by
product is never shown as the director's, nor the reverse. Given a later run adds a choice on the same issue, then the
same comment gains a line and no second comment appears. Given a run with no choice to list, then there is no comment. The
comment is written before the merge gate: a run that stops earlier has not listed its choices yet.

## Out of scope

- Correcting a choice after the fact: shaped separately.
- The question of a role that is itself being consulted, not relayed to product (#88): its own issue. Until then it
  still leaves the run.
- `shape` and `qualify`: the director decides there, live or on the result.
- Detecting a choice product did not declare.
- A choice of an abandoned run does not hold the merge of a later run on the same issue.
- While a product question waits for the director, the dashboard still says "with the first-mate".

## Glossary

- **choice** (`choice`, UI « choice »): an answer to a product or technical question that the spec did not give, with
  its reason and its author.
- **cannot be undone** (`irreversible`, UI « cannot be undone »): a choice whose effect is in the closed list above.
