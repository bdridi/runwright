---
set: tdd
roles: [developer, reviewer]
---
When the project runs a mutation tool, a surviving mutant is a behaviour no test pins down. Kill it with the smallest unit test that fails on the mutant, never an end-to-end test. An equivalent mutant (no test can tell it from the code) is excluded in the tool's own config, with its reason written next to it; never exclude a survivor to save writing a test. The reviewer judges each exclusion.
