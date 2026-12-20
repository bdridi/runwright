# ADR 0010: the mail is held in its own SQLite file, by address, and a question waits there for its answer

Status: proposed (shaping `shape-req-f066`, leave Orca, 2026-12-21); revised the same day for the exit in one go;
accepted when its specs merge.
Features: `mailboxes-held-by-runwright`.
Extends: ADR 0009 (the `Mail` port).

## Context

Orca binds a mailbox to the terminal that created it and has no per-message acknowledgement: the adapter keeps a
table of boxes, acknowledgements and held messages in `~/.runwright/orca-boxes.json` and still loses the mailbox when
Orca restarts (#250). Workers already report with `runwright report` and ask with `runwright ask` (the CLI calls the
port); Orca's native `ask` only provides the blocking wait, capped at 30 minutes, and its `reply` types a late answer
into the worker's terminal.

The exit from Orca is made in one go, machine docked, no run live nor parked (ADR 0009, Context): no mail is carried
over from Orca.

## Decisions

1. **Storage: `~/.runwright/mail.db`**, a SQLite file of its own (WAL, like `runwright.db`), owned by the
   `sqlite_mail` adapter with its own schema. Not tables of `runwright.db`: the event store port stays the journal
   and the state, with one module migrating one file. The adapter opens a connection per call (it is used from the
   dashboard's threads too), so `:memory:` cannot serve as its fake: the tests of the rest use `FakeMail`. A read
   never creates the file: a missing file is an empty mail.
2. **A mailbox is its address.** A message is a row `(seq, id, recipient, sender, kind, body_json, at, acked_at)`;
   `check` returns the rows of the address not yet acknowledged, in the order they were written; `ack` stamps one
   row and an acknowledged row is never returned again. Nothing is opened, claimed or bound; `close_box` deletes the
   address's rows. Acknowledged rows are kept (the trace of what was delivered); nothing prunes them.
3. **A waiting reader polls.** `check(wait=True, timeout)` reads again every second until a row arrives or the
   timeout expires (`timeout=0`: no deadline): the standard library has no notification between processes on
   SQLite, and one indexed read per second per waiting run costs nothing. No socket, no FIFO, no daemon.
4. **A question is a row of its own that waits for its answer**, table `questions(ask_id, run, unit, addressee,
   question, asked_at, answer, answered_at, delivered_at)`. `ask` writes the question and its message to the run in
   one transaction, then polls for the answer, returns it and stamps `delivered_at`. `answer(ask_id, text)` writes
   the answer on the row; the first answer stays. Without Orca there is no 30-minute cap: `runwright ask` waits as
   long as its caller lets it. A question whose asker is gone (command cut, run stopped) stays open with its answer
   when it comes: the same question asked again by the same unit of the same run, while the first is not delivered,
   joins it instead of filing a second one, and returns the stored answer at once. A delivered question is closed:
   the same words asked later are a new question.
5. **Nothing of the engine's protocol changes**: read without consuming, deduplicate by message id (`store.seen`),
   acknowledge. The message ids are Runwright's own (`uuid4`).
6. **Nothing is carried over from Orca.** No code reads an Orca mailbox, `orca-boxes.json` is neither read nor
   deleted, and messages a worker would send through Orca's own `worker_done` or `ask` do not exist for Runwright.

## Pending the sessions spike

- An answer that arrives after the asker's command was cut reaches the worker when it runs the same `runwright ask`
  again (the role cores say so). Whether the run also types that answer into the worker's session, as Orca's `reply`
  did, depends on how a worker is nudged in tmux: decided with `sessions-in-tmux`, not needed by this feature.

## Consequences

- `runwright tell`, `check`, `report`, `ask` and the monitor's wake-up need no Orca; mail survives any terminal.
- The acknowledgement workarounds (peek window, held batch, idle pause, `run-use` claim for reading) are no longer
  on any path, and doctor's "acknowledged mail left unread" check disappears.
- One more file in `~/.runwright/`, to list in `docs/architecture.md` beside `runwright.db`.
