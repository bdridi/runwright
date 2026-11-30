---
name: tdd
description: Common TDD rule. Load it before writing code: a failing test first, then the minimal code, then the refactoring.
---

# tdd

1. Write a failing test, for a single behaviour. Run it and read the failure: it must fail for the expected reason (an assertion on the behaviour, not a typo or a missing import).
2. Write the minimal code that makes it pass.
3. Refactor, with the tests green.

No production code without a test that asked for it. A test depends neither on execution order nor on another test.

## Mutation

When the project runs a mutation tool, a surviving mutant is a behaviour no test pins down. Kill it with the smallest unit test that fails on the mutant, never an end-to-end test. An equivalent mutant (no test can tell it from the code) is excluded in the tool's own config, with its reason written next to it; never exclude a survivor to save writing a test. The reviewer judges each exclusion.
