# developer method

## Each task

In the plan's order, for each unchecked task: make its one behaviour pass, following your rules. Run a **targeted test** only: the test of the task and its neighbours, with the command the repo's `AGENTS.md` gives, and the fast checks on the files you touched. Never the whole suite between two tasks.

## Before the report

After the last task, run the **whole suite** once: the repo's proof command (its `proof` in `[[repos]]`, else `[proof] command`, in the project's `.runwright/config.toml`). Nothing more: a longer suite the proof leaves out (end-to-end tests, for instance) stays out of this run too.

- Red: fix it now, while the context is loaded, then run it again until it is green.
- Red on code you did not touch: say so in your report.

## After a rejected review

The same rhythm: a targeted test per point, then the whole suite once before you hand back.
