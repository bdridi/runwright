# First try on a real project

This guide goes from an empty machine to a first `quick`, then a `build` and a `shape`. Runwright has never yet run
against a real GitHub: read the last section before starting, and keep an eye on the outputs.

## Before you start

- `git`, a recent `python3`, `gh` logged in (scope `repo`), `claude`, `tmux` 3.2 or later
  (macOS: `brew install tmux`).
- The plugin installed in Claude Code (see `README.md`, *Installation*); `/runwright:setup` installs the launcher
  `~/.local/bin/runwright`, which must be in the `PATH`.
- A small GitHub test project, cloned locally, with a proof command (for example `make test`).
- To practise without touching anything: `RUNWRIGHT_FAKE=1 runwright ...` plugs in the in-memory adapters.

## 1. Prepare the machine

In Claude Code: `/runwright:setup`. The skill checks the tools, creates `~/.runwright/` (and, if missing, its
`config.toml` with every setting commented out), installs the launcher
`~/.local/bin/runwright`, registers the project, starts the first-mate, the monitor and the dashboard in three
tmux windows (one of each only): `runwright attach` shows them, and leaving stops nothing. Every step can be run again
safely. Then check:

```
runwright workflows        # the six built-in workflows must be "ok"
runwright status           # "Live runs (0)", "Open escalations (0)"
```

### The bridge

`runwright bridge`, typed in your own terminal, shows every open session in one view: the list on the left, by project,
and the session shown on the right, the first-mate at first. The terminal needs 69 columns or more; narrower, use
`runwright attach`.

- **Show a session**: click its line; what you type goes to it at once. By the keyboard: F12 (Fn+F12 on a Mac) goes to
  the list and back, the arrows choose, Enter shows. A session left scrolled up, or in one of tmux's menus, comes back at
  its prompt; a question tmux was asking (`kill-window? (y/n)`) is dropped when you show another session.
- **A long list**: the wheel, PageUp / PageDown, Home / End, or a click on `▲ 27 more` / `▼ 3 more`.
- **A line stays** as long as its window is open, even when its agent has ended. A window you open yourself with tmux is
  not listed.
- **Close it**: `q` in the list, or close the terminal. No session stops, and `runwright bridge` shows the same view.
- **After an upgrade**: `q`, then `runwright bridge`; an open bridge still runs the former list.

In Apple's Terminal: keep *View > Allow Mouse Reporting* ticked; hold Fn while dragging to select with Terminal itself; a
new line in Claude is Ctrl+J, a backslash then Enter, or Option+Enter when *Use Option as Meta Key* is ticked (Settings >
Profiles > Keyboard).

## 2. Prepare the project

In the project folder: `/runwright:init-project`. It writes `.runwright/config.toml` (the project, its repos, the proof
command active, every other project setting commented out: `runwright config --complete`), completes `AGENTS.md`,
creates on GitHub the issue types (`Feature`, `Bug`, `Task`, `Slice`, `Opportunity`, `Idea`, `Need`, `Spike`,
`Mission`) and the `Runwright Status`, `Runwright Size` and `Runwright Trust` fields. Check the file: `[proof] command` must be the command whose success means
"green". Without it, `proof` refuses. It then runs `runwright trust`: Claude Code asks once whether it trusts each
repository, and you answer in your own terminal with `runwright attach <project>`; until then, a launch is refused.

## 3. Start the monitor and the dashboard

`/runwright:setup` has already started them. Otherwise, by hand:

```
runwright monitor                 # in its own terminal, only one
runwright dashboard               # in its own terminal: http://127.0.0.1:7800 (--port to change)
```

The monitor wakes the first-mate when its mailbox has unread mail; at rest, no token is consumed.

## 4. A `quick` on a small issue

Create a small clear issue (a one-line bug, a text to change), open, with no *Blocked by*. Then, from the
first-mate or by hand:

```
runwright launch quick --project owner/repo --issue 12
```

The launch refuses, in English and with the reason, if the issue is closed, already played, blocked, or if capacity is
reached. Otherwise it creates the run and opens it in a tmux window (`runwright run <id>`), shown by
`runwright attach <project>`. The run: worktree, one
developer turn, proof, push, PR, merge, cleanup.

## 5. Follow on the dashboard

Open the dashboard: the run appears in the tab of its workflow, with its current node, its events, its
reports and its costs. On the terminal side: `runwright status --project owner/repo`.

## 6. Answer an escalation

A run that cannot move forward becomes `escalated` and writes an escalation (cause, context, what was tried) in the
mailbox of its owner: the first-mate, or the captain of a mission. The monitor wakes it. By hand:

```
runwright check                                   # reads and acknowledges the mailbox (--as captain:<project>:<mission issue>)
runwright remedy <run> retry --instruction "reread the failing test"
runwright remedy <run> answer --answer "yes, keep the old format"      # cause `question`
runwright remedy <run> send_back --node code --instruction "..."
```

Remedies: `answer`, `retry`, `send_back`, `consult`, `reask`, `resume`, `rerun_ci`, `park`, `override`, and `approve` /
`revise` for a gate. Add `--decided-alone` when an agent settles alone: it is journaled and marked `decided-alone`
on the issue. An `integrity` cause always goes to the director.

## 7. A supervised `build`

```
runwright launch build --project owner/repo --issue 14 --trust supervised
```

In `supervised`, all gates are `ask`: the run stops at the `plan` gate (after the architect's plan) and escalates
`gate.plan`. Read the plan on the issue, then `runwright remedy <run> approve` (or `revise --instruction "..."`). The
run goes on with code, proof, PR, the reviewer's review, CI, then stops at the `merge` gate: merge the PR on GitHub
(the monitor approves the gate) or `runwright remedy <run> approve`. In `review` (the default), only the merge waits;
in `full`, nothing waits. The level comes from the issue's `Runwright Trust` field, else from `[trust] default`;
`--trust` and `--gate` can only tighten.

## 8. Fill the backlog

The backlog is made of issues (`README.md`, *The backlog*). To group them, declare label prefixes in
`.runwright/config.toml`: `[backlog] label_prefixes = ["journey:", "capability:"]`. Agents then use only existing labels
with these prefixes and never create one; with `capability:`, a shaping creates `capability:<slug>` for each capability
spec.

File a need from your session, then an idea by hand:

```
/runwright:need "reports cannot be exported"
runwright file-issue --project owner/repo --type Idea --title "export reports as CSV"
```

An `Idea` and a `Need` are filed with no Runwright status and start nothing: they wait for a shaping.

## 9. A `shape`

```
runwright launch shape --project owner/repo --request "allow exporting reports as CSV"
runwright launch shape --project owner/repo --issue 120 123     # or from backlog issues
```

From a request there is no issue. From issues (`/runwright:shape #120 #123`), their titles, bodies and comments are
the request, and at publication each answered Idea, Need or Opportunity gets `Shaped into #N` and is closed. The
product frames the request, the architect gives the size (`small` or `medium`) and the technical points,
then the `ready` gate. After `approve`, the `publish_issues` action creates the issues (type, size, milestone (a release),
*Blocked by*). They can then be played by `quick` or `build`. A big capability is shaped one feature at a time with
`shape`.

## What has not yet been tried against a real Orca / GitHub

All the code passes its 300 tests on fakes; the real adapters are written from the CLI documentation, not
from an execution. On the first try, the director watches:

**The mail** (`runwright/adapters/sqlite_mail.py`)
- Every message between the runs, their workers, the first-mate and the captains is in `~/.runwright/mail.db`, by
  address, read or not. Do not delete this file while a run is live: it holds the unread mail and the open questions.

**Orca** (`runwright/adapters/orca.py`)
- **The JSON shapes of the receipts are assumed.** The adapter looks for keys by name, wherever they are: `messageId`
  / `id` (a message), `path` / `worktreePath` (a worktree), `dispatchId` (a worker), `terminalHandle` / `terminal` /
  `handle`, `status` / `state`, and strings starting with `run_` or `term_`. A different key gives a
  "returned no ... id" error or an empty path.
- **The message format**: one JSON header line `{"runwright": "message", ...}` then the JSON body, in `--body`.
  A native Orca message (`worker_done`, `ask`) is translated; if Orca changes its fields, it becomes a plain `fact`.
- **The workers' questions** go through `orchestration ask`, the answer through `orchestration reply`: the worker
  must be woken with the answer.
- **The workers**: `worker-start --spec-file -` (prompt on standard input), `worker-stop`, `worker-show`. A
  nudge (`reask`, `resume`) writes in the worker's terminal: its handle must be known.
- **`runwright run` in its terminal**: the run's terminal is opened by `terminal create --command ... --keep-open`;
  the monitor follows the pid and the terminal handle to say that a run is dead.
- **Waiting**: a run's `check --wait --timeout-ms` blocks until a message; check that it does give back control
  at the deadline (otherwise the nudge of a silent worker is not triggered).

**GitHub** (`runwright/adapters/github.py`)
- **Recent GraphQL**: `issueType`, `issueFieldValues` / `issueFields` / `setIssueFieldValue` (issue fields, `Size`,
  `Mode`) and `blockedBy` / `addBlockedBy` are recent APIs; the `X-Github-Next-Global-ID: 1` header is sent.
  A personal account may ask for `gh auth refresh -h github.com -s user`.
- A missing field or type is refused with a message: create them first (`/runwright:init-project`).
- **The mission**: a `Mission` issue; its items are its sub-issues (`runwright mission add`). A milestone is only a release.
- **CI**: the aggregated state (`none`, `pending`, `red`, `green`) is deduced from the `statusCheckRollup`; a
  repository without CI returns `none`, which `wait_ci` only accepts if it declares itself without CI
  (`ci_required = false` in its `[[repos]]` entry, or `[ci] required = false`); otherwise the run escalates
  `wait_ci.no_checks`.

**Runwright itself**
- The config's `repos` is read as a list of `{name, path}` by the engine, while `/runwright:init-project`
  writes it as a list of names: to check on a project with several repos (without `repos`, the project has one repo,
  its folder).
- No worker (`claude`) has yet followed the skills' prompts: read the `runwright report` reports closely.
- The cost (`costs` table) is filled by nothing automatic for now: mission budgets do not bite.

On the first try, look in this order: `runwright status`, the dashboard, `~/.runwright/mail.db`, then the
run's events. A run that crashes becomes `failed` (message on standard error) and `runwright run <id>` resumes it.
