# ADR 0005: `tune` ships built-in; its bench is plugin config, and keep or revert is decided by actions outside the run

Status: proposed (shaping `shape-req-9747`, reshaping #94, 2026-12-09); accepted when its specs merge.
Features: `tune-loop`, `tune-experiments-tab`, `tune-runwright-proof`.
Reverses: the architect's view on #94 ("keep `tune` a recipe until two projects run it").

## Context

#94 was qualified `not yet`: no project had a bench and nobody had run the loop. Its architect's view advised a
project recipe (`.runwright/workflows/tune.yaml`, `[actions.*]` commands, a project role) until two projects use it.
The director reshaped it for a strategic reason: Runwright goes public, and a stranger must be able to run `tune` on
their own project from the plugin and its docs, proven first on Runwright's own suite (84.7 s, 1,598 tests).

A recipe built on today's project mechanisms has three gaps: a project action times out at 300 s and a timeout reads
as `red` (a bench of an 85 s suite measured base and candidate alternately takes 10 to 15 minutes); project actions do
not get the run's variables; and a built-in workflow is validated against every project's action registry, so a
built-in `tune.yaml` that names a project action (`bench`) would be invalid in every project that has none. The run
counts 497 lines of its 500.

## Decisions

1. **`tune` is a built-in workflow and `experimenter` a built-in role, now**, before a second project uses them. A
   project still overrides `tune.yaml` by name (`.runwright/workflows/`) and the role's method by its layers (ADR
   0002): built-in is the default, never a lock. The price, accepted: the plugin fixes a graph shape and a config
   contract (`[tune]`) on one project's evidence, and changing them later is a plugin release.
2. **The bench and the guards are plugin config, not project actions**: a `[tune]` table (the bench command, the
   guards, the cap) read by built-in actions, like `proof` reads `[proof] command`. The built-in workflow names only
   built-in actions, so it validates in every project; those actions set their own timeouts and pass the run's
   variables (`isolation.run_environment`) as `proof` does. `[actions.<name>]` keeps its 300 s limit and no run
   variables; adding `timeout` and the variables there is a separate, generic change.
3. **Keep or revert is decided by built-in actions, never by the run.** The loop is a graph of today's grammar:
   `baseline` → `experiment` (role) → `proof` → `measure` (returns `kept` or `reverted`) → one shared node whose single
   edge back to `experiment` carries the cap (`max`), so passing it escalates `<node>.loop` to the run's owner like any
   other loop. The actions live in one module of their own, not imported by `engine.py`: nothing enters the run's
   budget.
4. **Measured relative to the current best, interleaved; no stored score.** Each `measure` runs the bench on the
   try's parent (the best kept state, in a temporary worktree) and on the candidate, alternately, N times, and keeps
   the try only when the median gain exceeds the spread measured in that same try. Guards compare the candidate with
   that same parent, so a kept state never regresses a guard from the one before it, hence never from the base. The
   "best score" shown is the candidate median of the last kept try: a figure to display, not a threshold.
5. **The journal is the only state.** Each action's `data` (`action_done`) records the try: hypothesis, scores,
   spread, guards, verdict, and the best commit. Revert resets to the last recorded best commit, never `HEAD~1`. The
   try log the experimenter reads, the PR's table and the dashboard's Experiments tab are views of those events; no
   file under `.git/` or in the repo holds state.
6. **The plugin stays stdlib-only; so does this repo's coverage guard.** The guard measures line coverage of
   `runwright/` with `sys.monitoring` (PEP 669, a line event disabled after its first hit): about +8 % on the suite,
   measured on 370 tests (26 s plain, 28 s covered), against about 2.5 times for `trace` (65 s). No `coverage.py`, so
   the "standard library only" rule of `AGENTS.md` keeps no exception.

## Consequences

- No change to `engine.py` nor its satellites; `tests/test_engine_budget.py` is untouched.
- `launch` refuses `tune` without a bench through a generic check (a built-in action may name the config it requires),
  never a branch on the workflow's name.
- The PR's table needs the code host to write a body it did not open with (a port method and its fake), or the table
  is built before `open_pull_request`; settled in the plan.
- Like the coverage guard, the bench only sees code run in the test process: what tests run in a subprocess is outside
  both sides of the comparison alike.
- `docs/architecture.md` §5 (the `[tune]` table, the tune actions) and §9 (eight built-in workflows) change with
  `tune-loop`.
