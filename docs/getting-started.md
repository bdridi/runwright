# First try on a real project

This guide goes from an empty machine to a first `quick`, then a `build` and a `shape`. The agents have only just moved
to tmux: read the last section before starting, and keep an eye on the outputs.

## Before you start

- `git`, `python3` 3.15 or later, `gh` logged in (scope `repo`, plus `user` for a personal account:
  `gh auth refresh -h github.com -s user`), `claude` logged in, `tmux` 3.8 or later (macOS:
  `brew install tmux`; Linux: a distribution may be behind, then build it from its
  [release](https://github.com/tmux/tmux/releases)).
- The plugin installed in Claude Code (see `README.md`, *Installation*); `/runwright:setup` installs the launcher
  `~/.local/bin/runwright`. Put `~/.local/bin` in your `PATH` first (`export PATH="$HOME/.local/bin:$PATH"` in your shell
  profile, then a new terminal): without it the monitor and the dashboard cannot start, and the first-mate cannot run
  `runwright`. If setup warns about it, add the line, open a new terminal, end the first-mate in `runwright attach`
  (`/exit`, or « No, exit » if it shows its question) and leave (`Ctrl-b` then `d` by default), then start Claude Code
  again from that terminal and rerun `/runwright:setup`, which reopens what is dead.
- The workers' permission mode accepted. Nobody attends a worker, so it starts with `--permission-mode
  bypassPermissions` (the setting `[workers] permission_mode`): its commands are not asked about; what holds it is its
  worktree, its role, the gates and the review. Claude Code asks to accept that mode, and a worker would stop there: set
  `"skipDangerousModePermissionPrompt": true` in `~/.claude/settings.json` yourself. Without it, the first run escalates
  `worker.blocked`.
- A small GitHub test project, cloned locally, with a proof command (for example `make test`).
- To practise without touching anything: `RUNWRIGHT_FAKE=1 runwright ...` plugs in the in-memory adapters.

## 1. Prepare the machine

In Claude Code: `/runwright:setup`. The skill checks the tools, creates `~/.runwright/` (and, if missing, its
`config.toml` with every setting commented out), installs the launcher
`~/.local/bin/runwright`, registers the project, starts the first-mate, the monitor and the dashboard in three
tmux windows (one of each only): `runwright attach` shows them, and leaving (`Ctrl-b` then `d` by default) stops nothing. If the
first-mate asks « Trust this folder? », answer it there right away (« No, exit » is selected: choose Yes): until then
nothing wakes it. It runs with your own Claude Code permissions: if it asks before a `runwright` command, allow it for
good, else it waits there at each wake. Every step can be run again safely. Then check:

```
runwright workflows        # every built-in workflow must be "ok"
runwright status           # "Live runs (0)", "Open escalations (0)"
```

### The bridge

The bridge shows every open session in one view: the list on the left, by project, and the session shown on the right,
the first-mate at first. It opens by itself, in a new window of your terminal application, at the end of
`/runwright:setup` and `/runwright:upgrade`; `runwright bridge --open` opens it any time, `runwright bridge` shows it in
the terminal you type it in. The terminal needs 77 columns or more; narrower, use `runwright attach`.

- **Which application**: the setup asks once, and writes your answer in `~/.runwright/config.toml` (`[bridge] terminal`):
  Terminal, iTerm2, WezTerm, Ghostty or kitty. Change it there, or with `runwright setup --terminal <name>`.
- **The first time**, macOS may ask whether to allow the control of Terminal or iTerm2: allow it. Refused by mistake: System
  Settings > Privacy & Security > Automation. Until then, type `runwright bridge` yourself.
- **Over SSH** nothing opens: type `runwright bridge` in the terminal you are in.
- **From tmux**, one of Runwright's sessions included, `runwright bridge --open` works too (you can ask the first-mate for
  it); `runwright bridge` alone is refused in a session of Runwright. A tmux started over SSH goes on opening nothing once
  you are back at the Mac: use another terminal. One started at the Mac opens the window there, even when you are away.

- **Read a line**: its mark says which agent tool runs the session, `✻` Claude Code, `◆` Codex, `▪` none (a run, the
  monitor, the dashboard). Below, dimmed, the model Runwright started it with; a model changed later in the session is
  not followed. The session shown is framed, and named in the header above it.
- **Show a session**: click its line; what you type goes to it at once. By the keyboard: F12 (Fn+F12 on a Mac) goes to
  the list and back, the arrows choose, Enter shows. A session left scrolled up, or in one of tmux's menus, comes back at
  its prompt; a question tmux was asking (`kill-window? (y/n)`) is dropped when you show another session.
- **A long list**: the wheel, PageUp / PageDown, Home / End, or a click on `▲ 27 more` / `▼ 3 more`.
- **A line stays** as long as its window is open, even when its agent has ended. A window you open yourself with tmux is
  not listed.
- **Close it**: `q` in the list, or close the terminal. No session stops, and `runwright bridge` shows the same view.
- **After an upgrade** the open bridge ends and a new one opens; the former window may stay, at a prompt: close it.

In Apple's Terminal: keep *View > Allow Mouse Reporting* ticked, and *Unicode East Asian Ambiguous characters are wide*
unticked (Settings > Profiles > Advanced), else `◆` and the frame are misaligned; hold Fn while dragging to select with
Terminal itself; a new line in Claude is Ctrl+J, a backslash then Enter, or Option+Enter when *Use Option as Meta Key* is
ticked (Settings > Profiles > Keyboard).

## 2. Prepare the project

In the project folder: `/runwright:init-project`. It writes `.runwright/config.toml` (the project, its repos, the proof
command active, every other project setting commented out: `runwright config --complete`), completes `AGENTS.md`,
creates on GitHub the issue types (`Feature`, `Bug`, `Task`, `Slice`, `Opportunity`, `Idea`, `Need`, `Spike`,
`Mission`) and the `Runwright Status`, `Runwright Size` and `Runwright Trust` fields. Check the file: `[proof] command`
must be the command whose success means "green" (without it, `proof` is red), and a project without CI needs
`required = false` under `[ci]` (without it, the run escalates `wait_ci.no_checks`). It then runs
`runwright trust`: Claude Code asks once whether it trusts each repository, and you answer in your own terminal with
`runwright attach <project>`; until then, a launch is refused.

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
`runwright attach <project>`. The run: worktree, one developer turn, proof, push, PR, CI, then it waits for you at the
`merge` gate (`[trust] default` is `review`): merge the PR on GitHub, and the monitor lets the run finish with its
cleanup.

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

## What has not yet been tried against a real tmux / GitHub

The tests play the runs on fakes. The tests of the tmux adapter also play on a real tmux server of their own, but no
Claude runs there. On the first try, the director watches:

**The mail** (`runwright/adapters/sqlite_mail.py`)
- Every message between the runs, their workers, the first-mate and the captains is in `~/.runwright/mail.db`, by
  address, read or not. Do not delete this file while a run is live: it holds the unread mail and the open questions.

**tmux** (`runwright/adapters/tmux.py`)
- **A whole run by a logged-in Claude has not yet been played in tmux.** Follow the first one with
  `runwright attach <project>`: each worker's window must show it at work, then the run must move on after
  its report. The windows of a run and its workers close when it is `done`.
- **tmux 3.8a and a preview of 3.8 have been tried**; `doctor` refuses anything older than 3.8 (ADR 0011).
- **A worker that waits on a question at its start** escalates `worker.blocked`, and the message names the question
  and its fix. Two are known: the repository is not trusted (`runwright trust --project <p>`), or the
  workers' permission mode was never accepted (*Before you start*).
- **With `CLAUDE_CONFIG_DIR` set**, Runwright cannot read which repositories Claude Code trusts: `runwright doctor`
  says so and a launch is not refused; an untrusted repository then shows as a `worker.blocked`.

**GitHub** (`runwright/adapters/github.py`)
- **Recent GraphQL**: `issueType`, `issueFieldValues` / `issueFields` / `setIssueFieldValue` (issue fields,
  `Runwright Status`, `Runwright Size`, `Runwright Trust`) and `blockedBy` / `addBlockedBy` are recent APIs; the `X-Github-Next-Global-ID: 1` header is sent.
  A personal account may ask for `gh auth refresh -h github.com -s user`.
- A missing field or type is refused with a message: create them first (`/runwright:init-project`).
- **The mission**: a `Mission` issue; its items are its sub-issues (`runwright mission add`). A milestone is only a release.
- **CI**: the aggregated state (`none`, `pending`, `red`, `green`) is deduced from the `statusCheckRollup`; a
  repository without CI returns `none`, which `wait_ci` only accepts if it declares itself without CI
  (`ci_required = false` in its `[[repos]]` entry, or `[ci] required = false`); otherwise the run escalates
  `wait_ci.no_checks`.

On the first try, look in this order: `runwright status`, the dashboard, `~/.runwright/mail.db`, the
windows of the run and its workers (`runwright attach <project>`), then the run's events (`runwright journal <run>`).
A run that crashes becomes `failed` (message on standard error) and `runwright run <id>` resumes it.
