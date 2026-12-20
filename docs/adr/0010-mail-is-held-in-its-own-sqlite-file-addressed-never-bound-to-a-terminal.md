# ADR 0010: the mail is held in its own SQLite file, by address, and a question waits there for its answer

Status: proposed (shaping `shape-req-f066`, leave Orca, 2026-12-21); accepted when its specs merge.
Features: `mailboxes-held-by-runwright`.
Extends: ADR 0009 (the `Mail` port).

## Context

Orca binds a mailbox to the terminal that created it and has no per-message acknowledgement: the adapter keeps a
table of boxes, acknowledgements and held messages in `~/.runwright/orca-boxes.json` and still loses the mailbox when
Orca restarts (#250). Workers already report with `runwright report` and ask with `runwright ask` (the CLI calls the
port); Orca's native `ask` only provides the blocking wait, capped at 30 minutes.

## Decisions

1. **Storage: `~/.runwright/mail.db`**, a SQLite file of its own (WAL, like `runwright.db`), owned by the
   `sqlite_mail` adapter with its own schema. Not tables of `runwright.db`: the event store port stays the journal
   and the state, with one module migrating one file. On `:memory:` the adapter is not shared between processes, so
   the tests use `FakeMail`.
2. **A mailbox is its address.** A message is a row `(id, to, sender, kind, body, at, acked_at)`; `check` returns
   the rows of the address not yet acknowledged, in order; `ack` stamps one row. Nothing is opened, claimed or bound;
   `close_box` deletes the address's rows.
3. **A waiting reader polls.** `check(wait=True, timeout)` reads again every second until a row arrives or the
   timeout expires: the standard library has no notification between processes on SQLite, and one indexed read per
   second per waiting run costs nothing. No socket, no FIFO, no daemon.
4. **A question is a row that waits for its answer.** `ask` writes the question, then polls for its answer and
   returns it; without Orca there is no 30-minute cap, `runwright ask` waits as long as the worker lets it.
   `answer(ask_id, text)` writes the answer on the question's row. A question whose asker is gone (run stopped,
   command interrupted) stays pending with its answer when it comes: the same question asked again by the same unit
   of the same run returns the stored answer instead of filing a second question.
5. **Nothing of the engine's protocol changes**: read without consuming, deduplicate by message id (`store.seen`),
   acknowledge. The message ids are Runwright's own.
6. **Change-over.** `runwright upgrade` (already refused while a run is live) reads the Orca mailboxes of the
   first-mate, the captains and the parked runs one last time, held messages of `orca-boxes.json` included, and
   carries the unread ones into `mail.db`; a mailbox Orca refuses to read is named and the upgrade refuses. The
   reading half of the Orca mail code stays for that only, and is deleted by `orca-removed`.
7. **While workers are still Orca dispatches** (until `sessions-in-tmux`), the Orca adapter keeps creating the Orca
   Run a dispatch needs, lazily in `start_worker`. Messages a worker sends through Orca's own `worker_done` or `ask`
   instead of `runwright report` / `runwright ask` are no longer read: the silence watch nudges that worker, as for
   any silent one.

## Consequences

- `runwright tell`, `check`, `report`, `ask` and the monitor's wake-up need no Orca; mail survives any terminal.
- The acknowledgement workarounds of the Orca adapter (peek window, held batch, idle pause, `run-use` claim for
  reading) and doctor's "acknowledged mail left unread" check disappear.
- One more file in `~/.runwright/`, to list in `docs/architecture.md` beside `runwright.db`.
