# Qualify challenges an Opportunity as a product hypothesis, instead of preparing it for development

Source: interactive shaping with the director of 2026-12-07 (`shape-req-7906`). Examples of today's behaviour: the
qualify reports on bdridi/runwright#112 and #94.

## Problem

`qualify` takes the Opportunity as a settled need and prepares it for development: criteria C1..C3, slices, the
technical approach file by file, `Suggested: Type / Size / Trust`. Its verdict is a size scale (`quick win (small) |
feature (medium) | capability (large)`), and the architect's part is "size, risk, approach". Nobody asks whether the
bet is worth making, what it really brings to the product, what it costs beyond lines of code, or whether a lighter
or different option would serve the same value better. The director gets a pre-spec when they needed a study to
decide on.

## Proposal

An Opportunity is a **product hypothesis**. `qualify` studies and challenges it: the value it can bring and to whom,
its limits and risks, improvements, alternatives (doing nothing and a lighter variant included). The architect
challenges it too, from the architecture's side: fit (engine budget, coupling, maintenance), what it opens or closes
later, technical alternatives serving the same value, and an order of magnitude only as a cost signal; they may
contradict the product's reading, not only complete it.

The flow is unchanged: the product drafts, the architect challenges, the product gives the verdict (one `revise` at
most, then `director decides` with both views). The final status stays `qualified`: an Opportunity never goes to
building from `qualify`. A shaping session takes a pursued Opportunity over to frame it (criteria, size, slices).

The report, posted on the issue in English:

```
Verdict: pursue | reshape | not yet | drop | director decides — the reason in one line
Hypothesis    the bet, restated: who, which problem, what we believe will change
Value         what it brings to the product and to whom; the evidence we have, the evidence we lack
Limits        product risks, what it costs the user, what it contradicts (vision, existing features)
Alternatives  do nothing (the cost of not doing it), a lighter variant, another approach: each with its trade-off
Improvements  how to make the bet stronger or cheaper
Architect's view  architectural fit (engine budget, coupling, maintenance), what it opens or closes later,
                  technical alternatives serving the same value, order of magnitude as a cost signal only, objections
Proof         not yet: the missing proof; pursue/reshape: the signal that will tell us it worked
For shaping   pursue/reshape: what to shape (the retained form, the open questions); otherwise absent
```

## Criteria

**C1: the report is a study of the hypothesis, not a spec.**
Given an Opportunity #90 « let the captain retry a failed run by itself » in `proposed`, when `qualify` finishes,
then its comment on #90 has, as `qualify.yaml` and the product and architect roles ask for it, the sections Verdict, Hypothesis, Value, Limits, Alternatives (with « do nothing » among
them), Improvements, Architect's view and Proof, and has no criteria `C1..`, no slices and no `Suggested: Type / Size
/ Trust`. Its report data is `{"verdict": ...}` only.

**C2: the verdict is one of five, about the opportunity.**
Given that comment, the first line of the report (right after the run's result, `**done** — `) is `Verdict:`
followed by exactly one of `pursue`, `reshape`, `not yet`, `drop`, `director decides`, and a one-line reason. With `not yet`, the Proof section names the missing proof; with `pursue`
or `reshape`, it names the signal of success and the For shaping section says what to shape; with `director
decides`, both the product's and the architect's views are given. An Opportunity that turns out to be a defect is a
`drop` whose reason says « refile it as a Bug ».

**C3: the verdict is a label, one at a time.**
Given #90 qualified `reshape`, then #90 is `qualified` and carries the label `verdict:reshape`, and no other
`verdict:*` label. Given a report whose data has no verdict, or one outside the five, the run escalates with the
reason (`verdict 'x' is not one of pursue, reshape, not yet, drop, director decides`) and sets neither the status
nor a label.

**C4: rework loops on qualify.**
Given #90 `qualified` with `verdict:reshape`, when the director comments « the value is for the director, not the
captain » and sets #90 to `rework`, then `qualify` starts again on #90 with that comment as its instruction, and when
it finishes #90 is `qualified` again, with a new report and its label replaced (e.g. `verdict:pursue` instead of
`verdict:reshape`). On this rework the product reads its previous report on #90 and the architect sees the
director's comment. The loop `proposed → qualified → rework → qualified` may repeat.

## Glossary

- **verdict** (`verdict`, UI « Verdict »): qualify's conclusion on an Opportunity, one of `pursue`, `reshape`,
  `not yet`, `drop`, `director decides`; also posted as the label `verdict:<verdict>` (`verdict:not-yet`,
  `verdict:director-decides`).
- **pursue**: the value is there, shape the Opportunity as it is.
- **reshape**: the value is there in another form (the improvement or alternative of the report); that form is what
  gets shaped.
- **not yet**: the value is not shown; the report names the missing proof.
- **drop**: not worth its cost, a duplicate or against the vision; the reason is given.

## Out of scope

- The shaping that takes a `pursue` or `reshape` Opportunity over (`/runwright:shape` or `shape` reading the qualify
  report as its input): its own opportunity if needed.
- Closing an Opportunity on `drop`: the director closes it; `qualify` never closes an issue.
- Statuses: unchanged (`qualified` stays the final status, `ready` on an Opportunity is not used by `qualify`).
- Already qualified issues: their old reports stay as they are, and they get no `verdict:*` label.

## Also updated

- The first-mate and captain skills: after `qualify`, a `pursue` or `reshape` goes to shaping (no more « the director
  sets Type, Size, Trust and `ready` »); their relay to the director quotes the verdict line.
- The glossary (vision §10) and the qualify row of `docs/architecture.md`.
