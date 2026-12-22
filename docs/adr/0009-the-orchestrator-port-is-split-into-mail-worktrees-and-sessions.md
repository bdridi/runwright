# ADR 0009: the orchestrator port is split into three ports, mail, worktrees and sessions, one per feature that leaves Orca

Status: proposed (shaping `shape-req-f066`, leave Orca, 2026-12-21); revised the same day for the exit in one go;
accepted when its specs merge.
Features: `mailboxes-held-by-runwright`, `worktrees-by-git`, `sessions-in-tmux`, `orca-removed`.

## Context

`runwright/ports/orchestrator.py` is one Protocol of 23 methods with four purposes (mailboxes, worktrees, workers,
terminals), because Orca did all four. Leaving Orca gives each purpose its own owner: SQLite for the mail, git for the
worktrees, tmux for the sessions. One port behind one name would then need a composite adapter that only forwards
calls. The director prefers several ports.

**The exit is made in one go** (director, 2026-12-21): the machine is docked, with no run live nor parked, the
director does the whole work, then reopens on tmux. Nothing is migrated and no state between two issues has to run
on a real machine: between the first issue and `sessions-in-tmux`, only `python3 -m unittest discover -s tests` and
the engine budget hold. A machine is not upgraded to a version cut in between.

Facts read in the code (`3cc29b6`): `Ports` is declared in `runwright/engine.py` as
`(code_host, orchestrator, store, config)`; the engine reaches the port by `self.orch` for the mail and the workers
only; the run measures exactly 500 code lines for a ceiling of 500 (`tests/test_engine_budget.py`: `engine.py` 444,
`escalations.py` 31, `finish.py` 12, `units.py` 13); `Orchestrator.worker()` has no caller outside the Orca adapter.

## Decisions

1. **Three ports replace `Orchestrator`**, each with its fake:

   | Port (`runwright/ports/`) | Methods, from today's port | Adapters |
   |---|---|---|
   | `mail.py`, `Mail` | `send`, `check`, `ack`, `has_unread`, `ask`, `answer(ask_id, text)` (today `answer_worker(worker, ask_id, text)`), `close_box` | `sqlite_mail`, `fake_mail` |
   | `worktrees.py`, `Worktrees` | `create(repo_path, branch, group)` (today `create_worktree(repo_path, branch)`), `remove(path)` (`remove_worktree`) | `git_worktrees`, `fake_worktrees` |
   | `sessions.py`, `Sessions` | `open_terminal(title, command, cwd, group)` (`group`: the tmux session, ADR 0011), `attach(group)` (new), `trusts(cli, folder)` (new, read-only, ADR 0011 decision 7), `send_to_terminal`, `terminal_alive`, `restart_in_terminal`, `close_terminal`, `start_worker`, `stop_worker`, `nudge_worker` | `tmux`, `fake_sessions` |

   Dropped: `open_box` (a mailbox belongs to its address and exists as soon as one writes to it, ADR 0010),
   `unread_acked` (an acknowledgement of Runwright's own store consumes), `worker()` (no caller), `open_folder`
   (tmux opens a window in any folder).
   **Amended (director's decision, 2026-12-22):** a branch's existing worktree is given back wherever it is, but
   Runwright never removes one outside its own folder (`~/.runwright/worktrees/`): the director may have made it, and
   its uncommitted files are theirs. `Worktrees` gains `keeps(path)`, true for such a worktree; `remove` leaves it in
   place, which is not an error, and `cleanup` and `abandon` succeed and say it was kept.
2. **`Ports` becomes `(code_host, mail, worktrees, sessions, store, config)`.** No composite adapter and no
   `orchestrator` name left at the end. `cli.wire` assembles the three adapters; there is no setting to pick one.
3. **The order is mail, then worktrees, then sessions, and each port is extracted by its feature**, never as one
   refactoring up front. A split alone costs the engine two lines it does not have (`Ports` gains two fields: 502 for
   a ceiling of 500); only the mail feature frees lines, by a simplification its design allows (decision 4). So
   `mailboxes-held-by-runwright` extracts `Mail` (`Ports` is then `(code_host, mail, orchestrator, store, config)`),
   `worktrees-by-git` extracts `Worktrees` and is blocked by the first for that reason, `sessions-in-tmux` renames
   what is left to `Sessions`.
4. **The engine shrinks, then stays put.** Measured on `engine.py`:

   | Feature | Change in the run | Lines |
   |---|---|---|
   | `mailboxes-held-by-runwright` | `Ports` gains `mail` (+1); the `open_box` of `_begin` goes (−1: the mailbox no longer binds to the process that reads it); the two `try/except` around an answer go (−3 in `_refuse_question`, −3 in `_answer`: an answer is a local write, it cannot stay undelivered) | 494 |
   | `worktrees-by-git` | `Ports` gains `worktrees` (+1) | 495 |
   | `sessions-in-tmux` | `orchestrator` renamed `sessions` (0); a worker that cannot start escalates `worker.blocked` instead of crashing the run (+3, ADR 0011 decision 7) | 498 |

   If the building of a feature cannot keep the run at or under its budget without packing, it stops and says so
   (AGENTS.md).
5. **The fakes.** `FakeMail` is the in-memory mailboxes of today's `FakeOrchestrator`; `FakeWorktrees` its two
   worktree methods; `FakeSessions(mail)` its scriptable workers and terminals, which drop their scripted reports
   and questions into the fake mail they were given, and play their next entry when that mail receives the answer
   to a question they asked. `RUNWRIGHT_FAKE` plugs the three. Between two features, `FakeOrchestrator(mail)` is
   what is left of it.
6. **`Sessions` keeps the worker methods.** A worker is a session that runs an agent's CLI; how it is started is
   the adapter's business, never the engine's.
7. **The Orca adapter is not maintained during the exit.** `runwright/adapters/orca.py` and
   `tests/test_orca_adapter.py` are left exactly as they are: the adapter keeps methods no port asks for any more,
   its own tests stay green, and `cli.wire` goes on passing it for the ports not moved yet. `sessions-in-tmux`,
   which moves the last port, deletes both files whole. There is no `orca` adapter of `Sessions`, no shrinking by
   steps, and no code written to make the adapter work with Runwright's own mail: the real wiring of the two
   versions in between is known not to start a worker, and nobody runs it (Context).

## Consequences

- `docs/architecture.md` changes with each feature: the module map (§1), `Ports` and the round of a run (§4:
  `orchestrator.check` / `ack` become `mail.check` / `ack`), the `worktree` action (§5), the environment table (§10).
- Tests that reach a port through `ports.orchestrator` are renamed in the feature that extracts that port.
- `orca-removed` holds no port and no adapter any more: the skill, the documentation and the names left in the
  code.
