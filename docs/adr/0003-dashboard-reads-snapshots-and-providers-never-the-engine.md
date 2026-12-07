# ADR 0003: the dashboard shows the doctor from a snapshot, gets the registry and charters from its caller, and groups statuses itself

Status: proposed (shaping `shape-1bd5`, UI improvements: sidebar, branding, Clinic, voyage, captain, 2026-12-07);
accepted when its specs merge.
Features: `director-run-statuses`, `clinic`, `project-cards`, `issue-cost-by-role`, `captain-card` (the others are
page-only).

## Context

Ten dashboard features need data the server does not have: the doctor's checks, the registry's aliases, the captain's
charter, who is at work on a run, an issue's cost across its runs. The server reads the database in `mode=ro`, never a
config file, never GitHub or Orca (its docstring); it polls `/api/overview` every few seconds. `runwright doctor`
runs `gh` and `orca` (tools, `gh auth`, terminals, mailboxes, a GitHub field and the CI secrets of every repo of every
project): seconds of work and GitHub calls, never on a poll. The run is at its 500-line ceiling. Built by several
quick runs without a plan, the features need these choices written once.

## Decisions

1. **Doctor results are a snapshot beside the database.** `runwright doctor` (and the doctor appended to `setup` and
   `upgrade`) writes `~/.runwright/doctor.json`: `{"captured_at", "checks": [{status, scope, name, detail, fix}]}`,
   the `Check` dataclass as it is (statuses `ok | warning | failing`, scope `machine` or the project's alias). The
   monitor writes it too, at its own slow cadence (`[monitor] doctor_interval_seconds`, default 600), never on every
   tick. The dashboard reads the file like the quota (`capacity/claude.json`): missing or unreadable gives
   `doctor: null`, its `captured_at` joins the overview's version stamp, and the page says when it was checked. The
   dashboard never runs the doctor.
2. **The registry and the charters come from the caller, like the lanes.** `runwright dashboard` gives the server two
   more providers next to `lanes`: the registry (`[projects.<alias>].project`, for `aliases`) and the captain's
   charter (`[charters.captain]`, merged as the captain reads it, plus the orders' own charter when the milestone
   block has one). The server still reads no config file; a provider that fails gives `null` and the rest of the page
   shows. The orders' own charter is a flat key of the orders, like `objective`, `budget_usd`, `workflows` and
   `trust`: `charter = ["..."]`, lines **added** to the captain's charter, never replacing it. The lines shown are the
   effective `[charters.captain] never` (plugin < machine < project < the orders' `[config]`, the stack `runwright
   config --effective` prints, so a `[config.charters.captain]` in the orders replaces the list there as it does for
   the captain), then the orders' `charter` lines, in order, a line already shown dropped. Anything in `charter` other
   than a non-empty string is ignored. (Amended while building `captain-card`, #148.)
3. **Run statuses are grouped by the dashboard, never by the engine.** *Running* is `running` + `waiting`; *Needs you*
   is `escalated` (a gate whose policy is `ask` already escalates as `gate.<name>`: there is no other state where a
   run waits on a decision). The engine's statuses, events and budget do not change. `/api/runs` takes `running` and
   `needs` and still accepts `active` (old links) as their union.
4. **Who is at work is derived, not recorded.** For a live run: `escalated` gives `{kind: director}` with the
   escalation's cause; a `waiting` run with a consult gives the consulted role (`state.waiting.consult.role`);
   otherwise the current node's kind in the drawn workflow (`flow.py`) gives `{kind: agent, role}` for a role node,
   `{kind: script, node}` for an action. One function in the dashboard package serves runs and programme rows.
5. **Existing data only.** An issue's cost is keyed by `(project, issue)` over `costs JOIN runs` (an issue number alone
   is ambiguous across projects); a run with no issue has none. A decision taken alone shows the `remedy` and
   `instruction` its `decided_alone` event already carries: no new field is logged. The captain's model is the
   `agents` row's.

## Consequences

- No change to `engine.py` nor its satellites; `tests/test_engine_budget.py` is untouched.
- The page-only features (english-ui, brand-and-section-menu, project-list-search, dock-band, mission-voyage) need no
  server change.
- `docs/architecture.md` §1 (server, doctor) and the server's docstring list the snapshot and the providers; the
  feature that adds each writes its line.
- A Clinic is as fresh as its snapshot: after a fix, `runwright doctor` refreshes it at once.
