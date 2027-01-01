# ADR 0007: the ready queue is a snapshot written by the monitor, the dashboard reads it and drops what already runs

Status: proposed (shaping `shape-req-9cfc`, waiting runs table, 2026-12-09); accepted when its specs merge.
Features: `waiting-runs-table`.
Extends: ADR 0003 (decision 1, the snapshot beside the database; decision 4, derived data).

## Context

`waiting-runs-table` shows the issues that are `ready`, not blocked by an open issue, and without a live run. The
dashboard never calls GitHub (ADR 0003) and the database does not hold the queue. The monitor already lists the queue
on each tick to find the issues to trigger (`_probe_triggered`), so the list exists in memory at no extra cost.

## Decisions

1. **The queue is a snapshot beside the database.** The monitor writes `~/.runwright/waiting.json`:
   `{"captured_at", "waiting": [{project, issue, title, url, workflow}]}`, with the atomic write of
   `doctor_report._replace`. `project` is the full `owner/repo` name. There is no `since`: the table has no "how long
   ready" column.
2. **Zero new GitHub calls.** The snapshot is built from what `_probe_triggered` already lists. Only issues with
   `status == ready` and no open blocker are kept. `workflow` is the one the trigger will launch with.
3. **A failed read never erases the last snapshot.** On RateLimited or any error the file is left as it is; an empty
   `waiting` is written only when the queue was read and is really empty.
4. **Written before the docked early return.** A docked machine starts nothing but still has waiting issues: the
   snapshot is read and written before the monitor's docked return.
5. **Order.** Projects in registry order, then the listing order (the queue's order) within a project. The server
   keeps the order as written.
6. **The server reads it through a provider, like `doctor_path`** (a `waiting_path` handed by `runwright dashboard`).
   The overview gains `waiting`, and `captured_at` joins the version stamp. A missing or unreadable file gives
   `waiting: null`, meaning unknown ("Queue not read yet"), never an empty list ("Nothing is waiting").
7. **The server drops rows that already have a live run.** A snapshot is older than the run that just started, so on
   each overview the server removes every row whose `(project, issue)` matches a live run (`running`, `waiting`,
   `escalated`). The monitor does not need to know the runs.
8. **A run's `progress` needs no ADR.** The per-run `progress` (distinct history nodes over the workflow's nodes) is
   derived from existing data (ADR 0003 decision 4).

## Consequences

- No change to `engine.py` nor its satellites; no new GitHub call, no new table.
- The queue is as fresh as the monitor's tick; the filter of decision 7 makes a started issue vanish at once.
- The monitor gains one write in the tick; the server gains one provider and a join on live runs. The project page
  filters the same `waiting` by project.
- `docs/architecture.md` §1 and the server's docstring list the snapshot; the feature writes its line.

## Amendments

- 2026-12-30 (#343, `fleet-waiting-table`), decision 1: a row also holds `family`, the family of its workflow, and
  `trust`, the level its run is expected to start with: `{"level", "source"}`, `source` being `issue`, `mission`,
  `default` (the project's config) or `run` (the parked run that will resume keeps its own level). `trust` is `null`
  when the level does not exist. The monitor resolves it while it has the issue, the config and the mission at hand,
  with no new GitHub call. A snapshot from before this has neither key: the trust is unknown, the family `building`.
- Same date, decision 7: the server also gives each row `lanes_taken`, whether the lanes of its family are all taken
  for its project. It is computed on each overview, from the live runs, and never stored: a snapshot would be late.
- 2027-01-01 (#364, `fleet-blocked-issues`), decision 2: a `ready` issue with an open blocker is kept too. Each row also
  holds `blockers`, `[{issue, title, not_ready}]`: the open issues that block it, an empty list when it can start.
  `not_ready` is true when only the director can move that blocker: no live run, and a status that neither starts nor
  follows a run. A blocker is open when the project's list of open issues, already read in the round, holds it: still
  no new GitHub call. A snapshot from before this has no `blockers`: it listed only issues that could start.
- Same date, decision 5: within a project the rows follow the blocking order (`runwright/blocking_order.py`), no longer
  the listing order, which only decides between two issues the blocking leaves equal. The projects stay in registry
  order, and the server still keeps the order as written.
