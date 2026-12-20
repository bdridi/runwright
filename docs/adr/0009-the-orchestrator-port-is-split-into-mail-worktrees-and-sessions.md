# ADR 0009: the orchestrator port is split into three ports, mail, worktrees and sessions, one per feature that leaves Orca

Status: proposed (shaping `shape-req-f066`, leave Orca, 2026-12-21); accepted when its specs merge.
Features: `mailboxes-held-by-runwright`, `worktrees-by-git`, `sessions-in-tmux`, `orca-removed`.

## Context

`runwright/ports/orchestrator.py` is one Protocol of 23 methods with four purposes (mailboxes, worktrees, workers,
terminals), because Orca did all four. Leaving Orca gives each purpose its own owner: SQLite for the mail, git for the
worktrees, tmux for the sessions. One port behind one name would then need a composite adapter that only forwards
calls. The director prefers several ports.

Facts read in the code: `Ports` is declared in `runwright/engine.py` as `(code_host, orchestrator, store, config)`; the
engine reaches the port by `self.orch` for the mail and the workers only; the run measures exactly 500 code lines for
a ceiling of 500 (`tests/test_engine_budget.py`, measured on `a7a5395`); `Orchestrator.worker()` has no caller outside
the Orca adapter.

## Decisions

1. **Three ports replace `Orchestrator`**, each with its fake:

   | Port (`runwright/ports/`) | Methods, from today's port | Adapters |
   |---|---|---|
   | `mail.py`, `Mail` | `send`, `check`, `ack`, `has_unread`, `ask`, `answer` (today `answer_worker`), `close_box` | `sqlite_mail`, `fake_mail` |
   | `worktrees.py`, `Worktrees` | `create` (today `create_worktree`), `remove` (`remove_worktree`) | `git_worktrees`, `fake_worktrees` |
   | `sessions.py`, `Sessions` | `open_terminal`, `send_to_terminal`, `terminal_alive`, `restart_in_terminal`, `close_terminal`, `start_worker`, `stop_worker`, `nudge_worker`, `open_folder` (until `orca-removed`) | `orca` then `tmux`, `fake_sessions` |

   Dropped: `open_box` (a mailbox belongs to its address and exists as soon as one writes to it, ADR 0010),
   `unread_acked` (an acknowledgement of Runwright's own store consumes), `worker()` (no caller).
2. **`Ports` becomes `(code_host, mail, worktrees, sessions, store, config)`.** No composite adapter and no
   `orchestrator` name left at the end. `cli.wire` assembles the three adapters; the machine-only setting of
   `sessions-in-tmux` picks the `Sessions` adapter there and nowhere else.
3. **The split comes with each feature, never as one refactoring up front.** `mailboxes-held-by-runwright` extracts
   `Mail`, `worktrees-by-git` extracts `Worktrees`, `sessions-in-tmux` renames what is left to `Sessions`. Between
   two features the remaining `Orchestrator` port simply has fewer methods. Reason: the engine has no free line today
   (decision 4), and a behaviour-free split of 45 call sites and 16 test files would be paid twice.
4. **The engine does not grow.** `Ports` gains two fields in `engine.py` (+2 code lines), `self.orch` becomes
   `self.mail, self.sessions` on its existing line. `mailboxes-held-by-runwright` pays for it by a real
   simplification its design allows: the `open_box` of `_begin` goes (the mailbox no longer binds to the process
   that reads it), and the `try/except` around the answer to a refused question goes (an answer is a local write,
   it cannot stay undelivered). If the building plan of a feature cannot keep the run at or under its budget
   without packing, it stops and says so (AGENTS.md).
5. **The fakes.** `FakeMail` is the in-memory mailboxes of today's `FakeOrchestrator`; `FakeWorktrees` its two
   worktree methods; `FakeSessions(mail)` its scriptable workers and terminals, which drop their scripted reports
   and questions into the fake mail they were given. `RUNWRIGHT_FAKE` plugs the three.
6. **`Sessions` keeps the worker methods.** A worker is a session that runs an agent's CLI; how it is started is
   the adapter's business (an Orca dispatch, a tmux window), never the engine's.

## Consequences

- `docs/architecture.md` changes with each feature: the module map (§ ports and adapters), `Ports`, the round of a
  run (`orchestrator.check` / `ack` become `mail.check` / `ack`), the `worktree` action, the environment table.
- The Orca adapter shrinks at each feature and is deleted by `orca-removed`; nothing forwards calls in between.
- Tests that reach a port through `ports.orchestrator` are renamed in the feature that extracts that port.
