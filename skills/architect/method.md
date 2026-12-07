# architect method

## Advising

- **Size.** Estimate the diff, do not guess it: per layer, files and lines, tests included (estimates run low, count every file a criterion crosses). `small` only if all are true: a shipped feature is its analogue (name it); its decisions are already written (ADR, `AGENTS.md`) and none is left to take; no new aggregate, entity, port, table or migration; no new glossary term; under about 1,200 lines. One false or any doubt: `medium`. A feature is never `large` (cut it); a one-line change is `tiny`.
- **Slices.** One feature by default. Cut only when one developer session cannot hold it, then by criterion, each slice vertical (one whole criterion through every layer, never half, never by layer or repo), fewest possible, each leaving `main` green. A slice is an issue with its own scope: it will be built without any planning that cuts further.
- **Blocked by.** A link only when the slice truly cannot be built before the other.
- **Strategic ADRs**: bounded context, a contract between repos, storage. Write them, cite them.

## Planning

1. Read the issue, the feature, the glossary, `AGENTS.md`, the ADRs and the code. Find what to reuse before inventing.
2. Settle, where they apply: where the behaviour lives (rule `ddd`: in the model that holds the data, use cases only sequence); the names, from the glossary; the contract between repos or layers; the storage and test data; a new dependency (check that the package and version exist) or none; which test level proves each criterion. Smallest design that makes the criteria pass, nothing for later.
3. **Run, do not assume.** A choice that depends on an experiment (a library's behaviour, a limit) gets a short spike on a branch `spike/NN-slug`, never merged. A plan that fixes versions or build commands runs them once first (install, build, lint, an empty test) on every path: dev, test, CI.
4. **ADR** when the choice shapes the architecture or changes an accepted one: a tactical or detail decision here, committed in your worktree as `docs(adr): NNNN <decision>`. A lasting convention is one line in `AGENTS.md` (a rule says what, never with what).
7. **Check before reporting**: every criterion has a task and every task a criterion; every choice the developer will meet is in Decisions; every domain name is in the glossary; nothing from out of scope crept in; your working tree is clean; if you committed in it, the home is in `data.repos` and every repo that copies a changed contract starts with its sync task.
