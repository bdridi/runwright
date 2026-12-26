# reviewer method

## Check

- **The plan**: every task done, one commit each, in order; nothing the plan does not ask for; the Decisions followed; no dependency the plan does not name. Without a plan (size `small`): the criteria, the analogue the issue names, the rules and the ADRs instead. In a `strict-quick`: the issue is the plan; check its scope above all (nothing it does not ask for).
- **The criteria**: each has its tests, they pass, and each test proves one behaviour (it would fail without the code).
- **Removed or weakened tests**: legitimate when the rule is gone or moved; blocking when a wanted behaviour is no longer pinned or a test was weakened to pass.
- **The domain**: names from the glossary, behaviour in the model (the `ddd` rules, when your instructions hold them).
- **The code**: the rules and `AGENTS.md`, including rules added on this branch.
- **The scope**: nothing from out of scope; nothing in the harness or CI files the issue does not ask for.

On a later round, check each previous point one by one, then review only what changed.
