# Running Runwright day to day

What runs where, the command for each need, and what to do when something is wrong. To install it, start with
[the first try](getting-started.md); every command is in the [reference](reference.md#commands).

## How it works

```
  you ──► the bridge              ─┐            ┌─ machine:   first-mate · monitor · dashboard
      ──► runwright attach        ─┼─ views ──► │
      ──► claude.ai/code, phone   ─┘            └─ a project: captain · runs · workers
                                                   (tmux, in the background)
```

The agents run in **tmux**, a program that keeps terminals alive in the background. Runwright has its own tmux, apart
from yours, with one session for the machine and one per project; each agent has its window there.

- The **first-mate** is the agent you talk to. It launches the work and answers what is stuck.
- A **run** plays one workflow (a sequence of steps) on one issue. It opens **workers**, the agents that write.
- A **captain** leads one **mission**: a GitHub issue of type `Mission`, whose sub-issues are the work.
- The **monitor** watches GitHub and the runs, and wakes the first-mate and the captains. The **dashboard** is a web
  page.

The bridge, `runwright attach` and claude.ai/code are only views: **closing a view stops nothing**. What stops an agent:

- leaving Claude in its window (`/exit`, from the phone too), or `/desktop`;
- closing its tmux window (`Ctrl-b` then `&`), or stopping Runwright's tmux;
- a command made for it: `runwright mission close` (the captain), `runwright upgrade --restart-sessions`;
- turning the Mac off or restarting it. Nothing starts again by itself: see
  [After a restart of the Mac](#after-a-restart-of-the-mac).

A run that ends well closes its own window and its workers'.

## I want to…

`--project` takes the GitHub name, `owner/repo`. `attach`, `trust` and `doctor` also take the short name given to the
project in `~/.runwright/config.toml` (here `orchard`, for `acme/orchard`).

| I want to… | Command |
|---|---|
| see everything | `runwright bridge` in this terminal, `runwright bridge --open` in a new window |
| talk to the first-mate | write to it in the bridge, which opens on it |
| leave it a note without opening it | `runwright tell first-mate "hold the heals until Monday" --as director` |
| open one project only | `runwright attach orchard` |
| launch an issue | set its `Runwright Status` to `ready` on GitHub, or `runwright launch build --project acme/orchard --issue 14` |
| see what is live | `runwright status`, or the dashboard: `http://127.0.0.1:7800` |
| follow a run | `runwright journal build-14-913a --last 20` (`--full` for the whole text) |
| resume a run set aside or failed | `runwright resume build-14-913a --instruction "the CI token is fixed"` |
| give up on one | `runwright abandon build-14-913a`: removes its worktrees; the branch and the pull request stay |
| start a mission | `runwright mission start --project acme/orchard --issue 90` |
| add issues to it | `runwright mission add --project acme/orchard --issue 90 91 92`: 90 is the mission, 91 and 92 the issues added |
| close it | `runwright mission close --project acme/orchard`: its captain stops |
| stop new launches, let the live runs finish | `runwright dock` |
| start again | `runwright sail` |
| upgrade | `/runwright:upgrade` in your own Claude Code session, never the first-mate's |
| check the machine | `runwright doctor` (it repairs nothing; each failing line says what to do) |

A run's name is its workflow, its issue and four characters: `build-14-913a`. `runwright status` gives it.

**Answer an escalation.** A run that cannot go on asks its captain, else the first-mate, which comes to you only for
what it may not decide. The simplest is to answer it in its window. By hand, `runwright status` shows the cause, then:

| The run waits for | You answer |
|---|---|
| your approval at a gate, a step that waits for a yes (`gate.merge`, `gate.plan`…) | merge the pull request on GitHub (`gate.merge`), or `runwright remedy <run> approve` |
| the same, and you want changes | `runwright remedy <run> revise --instruction "keep the old API"` |
| the answer to a question (`question`) | `runwright remedy <run> answer --answer "yes, keep the old format"` |
| help with anything else | `runwright remedy <run> retry --instruction "…"`, or `park` to set the run aside |

Do not use `runwright check` to look: it marks the first-mate's mail as read.

**A mission** needs an open issue of type `Mission` whose text holds its orders: a ```` ```toml # runwright ```` block
with at least `objective = "…"`. A project has one active mission at a time. After changing the orders:
`runwright mission reload --project acme/orchard --issue 90`.

**Upgrade.** `/runwright:upgrade` updates the plugin, then runs `runwright upgrade`. The first-mate and the captains
keep their conversation; the monitor, the dashboard and the bridge restart. With `--restart-sessions`, the first-mate
and the captains start again too, and lose their conversation. A successful upgrade takes a docked machine out of the
dock by itself: the issues that are `ready` then start.

## The bridge

The list of the open sessions on the left, by project; the session shown on the right. It opens on the first-mate, needs
a terminal of 77 columns, and opens by itself after a setup or an upgrade
([which application, SSH, first time](getting-started.md#the-bridge)).

A line starts with the mark of what runs there: `✻` Claude Code, `◆` Codex, `▪` no agent (a run, the monitor, the
dashboard). Below the name, dimmed, is the model Runwright started it with; a model changed later in the session is not
followed. The session shown is framed, and named in the header above it. A line stays as long as its window is open,
even when its agent has ended. A window you open yourself with tmux is not listed.

| To… | Mouse | Keyboard |
|---|---|---|
| go to the list, and back | | `F12` (`Fn`+`F12` on a Mac) |
| show a session | click its line | in the list: the arrows, then `Enter` |
| write to the session shown | click it | `F12` when you are in the list |
| move in a long list | the wheel, or a click on `▲ 27 more` / `▼ 3 more` | `PageUp`, `PageDown`, `Home`, `End` |
| close the bridge | close the terminal | in the list: `q` |

**Release `Fn` before `q` on a Mac**: `Fn`+`Q` opens a Quick Note. After a click on a line, what you type goes to that
session: press `F12` before `q`.

A session left scrolled up, or in one of tmux's menus, comes back at its prompt; a question tmux was asking
(`kill-window? (y/n)`) is dropped when you show another session.

In Apple's Terminal: keep *View > Allow Mouse Reporting* ticked, and *Unicode East Asian Ambiguous characters are wide*
unticked (Settings > Profiles > Advanced), else `◆` and the frame are misaligned; hold Fn while dragging to select with
Terminal itself; a new line in Claude is Ctrl+J, a backslash then Enter, or Option+Enter when *Use Option as Meta Key*
is ticked (Settings > Profiles > Keyboard).

## `runwright attach`

`runwright attach` shows the first-mate, the monitor and the dashboard; `runwright attach orchard` shows the windows of
one project. It works in a narrow terminal and over SSH.

To talk to tmux itself, press its **prefix**, `Ctrl-b` unless your own `~/.tmux.conf` sets another, release it, then
press a key: `d` leaves, and everything goes on; `w` lists the windows (the arrows, then `Enter`); `n` and `p` go to the
next and the previous one.

Closing the terminal leaves too. The window `keeper` only keeps tmux open: leave it alone. A window whose agent has
ended keeps its last screen.

Two views on the same tmux session follow each other: change the window in one, it changes in the other. This goes for
two `attach` on one project, and for an `attach` beside the bridge.

## From a browser or a phone

The first-mate and the captains start with Claude's [Remote Control](https://code.claude.com/docs/en/remote-control.md).
Open [claude.ai/code](https://claude.ai/code), or the Code tab of the Claude app, and find them by name: `first-mate`,
or `captain:acme/orchard:90` (the project and the mission's issue). It is the same conversation as on the Mac, where the
agent goes on running. The runs' workers are not started with it.

What it needs, on the machine:

- a Pro, Max, Ultra, Team or Enterprise plan; on Team and Enterprise, an Owner turns Remote Control on first;
- Claude Code signed in through claude.ai (`/login`): an API key does not work, nor do Amazon Bedrock, Google Cloud's
  Agent Platform or Microsoft Foundry;
- the Mac awake and online. After a sleep or a network cut, Claude reconnects by itself; if the session shows a failure,
  type `/remote-control` in it.

Without the right sign-in, the session starts all the same, with Remote Control off. While it is connected, the
conversation is also stored on Anthropic's servers. To start without it, set `remote_control = false` under `[agents]`
in `~/.runwright/config.toml` (`true` by default); a session already open keeps what it started with.

**Never type `/desktop` in one of these sessions.** With a Claude subscription, it moves the conversation to the desktop
application and ends the session in tmux: the monitor can no longer wake the first-mate. (With an API key, it asks what
to open.) `/exit` ends the session too. `runwright setup` opens a new first-mate.

## Trust and permissions

- **Each repository, once.** Claude Code asks whether it trusts a folder, and a worker has nobody to answer.
  `runwright trust --project orchard` has it ask now: answer in `runwright attach orchard`, within 10 minutes. Until
  then, a launch is refused.
- **The first-mate, once**, after the setup: if it asks « Trust this folder? », choose Yes in the bridge. « No, exit »
  is the one selected, and until you answer nothing wakes it.
- **The first-mate and the captains** follow your own Claude Code permissions. If one asks before a `runwright` command,
  allow it for good: else it waits there each time.
- **The workers** start with `[workers] permission_mode`, `bypassPermissions` by default: their commands are not asked
  about. What holds them is their role, their own copy of the code, the gates and the review. Claude Code wants that
  mode accepted once: set `"skipDangerousModePermissionPrompt": true` in `~/.claude/settings.json` yourself.

## Where things are

| What | Where |
|---|---|
| machine settings, list of the projects | `~/.runwright/config.toml` |
| a project's settings | `<project>/.runwright/config.toml` |
| every setting and its default | `plugins/runwright/config/default.toml`; what applies here: `runwright config --effective --project acme/orchard` |
| the database: runs, events, missions, costs | `~/.runwright/runwright.db` |
| the mail between agents, the open questions | `~/.runwright/mail.db`; never delete it while a run is live |
| the runs' copies of the code (git worktrees) | `~/.runwright/worktrees/` |
| the last report of `runwright doctor` | `~/.runwright/doctor.json`, shown by the dashboard |
| the conversations of the agents | `~/.claude/projects/`, written by Claude Code |

- **Logs**: there is no log file. A run's events are in the database (`runwright journal <run>`); the monitor, the
  dashboard and the runs write in their own windows.
- **Backups**: Runwright makes none. The issues, the pull requests and the pushed branches are on GitHub; the journal,
  the missions' reports and the costs are only in the database.
- **Another folder**: `RUNWRIGHT_HOME` moves `~/.runwright/`, but **not the database**, which only `RUNWRIGHT_DB` (the
  path of the file) moves. Neither moves Runwright's tmux nor the launcher, and a window opened in a tmux that already
  runs does not get them: a second monitor would work on the real database. **Beside a real
  installation, never run with them a command that opens or closes a session** (`setup`, `upgrade`, `launch`, `resume`,
  `next`, `mission start`, `trust`, `sail`…).
- **To practise**: `RUNWRIGHT_FAKE=1 runwright …` calls neither GitHub nor tmux. Not with
  `setup`, `upgrade`, `dock`, `sail`, `doctor`, `monitor`, `dashboard`, `config --complete` or `config --attach-example`: they still read or write
  the real files.

## When something is wrong

Start with `runwright doctor`, then `runwright status`.

| Symptom | Likely cause | What to do |
|---|---|---|
| the first-mate is silent | it waits on a question (trust, a permission) | answer it in the bridge |
| | it has ended (`terminal first-mate: not alive` in `doctor`) | `runwright setup` opens a new one, with a new conversation |
| | the monitor is dead: nothing wakes it | `runwright setup` |
| the monitor or the dashboard is dead | its window was closed, or its program ended | `runwright setup`: it opens again only what is dead |
| a captain is dead | the same | once no run is live, `runwright upgrade --restart-sessions`; the first-mate restarts too and loses its conversation. While a run is live, it is refused **and docks the machine**: `runwright sail` undoes that |
| a run escalates `worker.blocked` | its worker could not start; the message says why: trust, permission mode… | fix what it names, then `runwright remedy <run> retry` |
| a run escalates `worker.dead` | its worker stayed silent, two reminders included (20 minutes each time) | `runwright remedy <run> retry` |
| launch refused: `claude does not trust … yet` | the repository was never trusted | `runwright trust --project orchard`, answer, launch again |
| launch refused: `no free building lane` | the project already has its two live runs that build, or the machine its ten (`the machine has no free…`); these are the defaults | wait, or raise `lanes` (the project) or `machine_lanes` (the machine) under `[capacity.building]` |
| launch refused: `docking: upgrade pending` | the machine is docked | upgrade, or `runwright sail` |
| a run is `parked` (set aside) | a `park`, or its workflow ended it there | `runwright status` lists those that can go on: `runwright resume <run>`; else `abandon` |
| a run is `failed` | it crashed; `status` does not list it, the dashboard does | read `runwright journal <run>`, then `runwright resume <run>` |
| a live run no longer moves, its window is gone | the window was closed: `resume` refuses it, since it is still noted live | [play it by hand](#play-a-run-by-hand). Its worker may still be at work in its own window: `retry` only if that window is gone too, else it closes the worker in the middle of its task |
| upgrade refused: `run(s) still live` | an upgrade waits for the runs; the machine now docks | upgrade again once the first-mate says `machine docked`. `runwright dock --park-gated` sets aside the runs that wait on you; the upgrade starts them again. `runwright sail` gives up |
| upgrade refused: `must run from the director's own session` | typed in an agent's session | type it in your own terminal |
| upgrade refused: `already in progress`; launch or resume refused: `runwright is being upgraded` | an upgrade is running, or one crashed and left `~/.runwright/upgrade.lock` | `ps -p "$(cat ~/.runwright/upgrade.lock)"` shows the upgrade if it runs: wait. If it shows nothing, or another program (after a restart, the number may be reused), remove the file and run the upgrade again |
| the dashboard says `not priced` | its agents use a model newer than this Runwright, which does not know its price (`model prices` in `doctor` names it); the missions' budgets do not count it either | `/runwright:upgrade`: the monitor then prices the past sessions by itself. If the latest version does not know it either, file an issue on `bdridi/runwright` |
| `doctor`: `tmux 3.8 or later is required` | tmux is too old | macOS: `brew install tmux`; Linux: build it from its [release](https://github.com/tmux/tmux/releases) if your distribution is behind |

### The bridge opens nothing

| Message | What to do |
|---|---|
| `already open in a window` | look for that window; nothing is wrong |
| `no screen here` | you came over SSH, or this is not a Mac: type `runwright bridge` in your own terminal |
| `bridge terminal: not chosen yet` | `runwright setup --terminal <name>`, with one of the names it lists |
| `Runwright cannot open …` | the same: Terminal, iTerm2, WezTerm, Ghostty or kitty, if installed |
| `macOS does not allow … to be controlled`, `did not answer within 30 seconds` | allow it in System Settings > Privacy & Security > Automation, then `runwright bridge --open` |
| `this terminal has … columns, the bridge needs 77` | widen the terminal, or use `runwright attach` |
| `open the bridge from your own terminal` | you are in a session of Runwright: `runwright bridge --open`, or another terminal |
| `nothing is open` | `runwright setup` |

The setup asks for the application only once; `runwright setup --terminal <name>` changes it.

### Play a run by hand

A run whose window is gone is still noted live, so `resume` refuses it. `runwright run <run>` plays it again, in your
terminal. **One engine per run**: nothing stops a second one, and two would open two workers in the same worktree. So,
in this order:

1. Tell the first-mate, which the monitor warns that the run is dead and which may play it too:
   `runwright tell first-mate "I am playing build-14-913a by hand: do not run, retry or abandon it" --as director`
   (name every run you will play).
2. Check that nothing plays the run: `pgrep -fl "runwright run <run>"` must print nothing. If it prints a line, stop:
   the run is alive.
3. Type `runwright run <run>` once, never twice, and **leave that terminal open** until the run ends: closing it cuts
   the run.
4. When it is over: `runwright tell first-mate "build-14-913a is over: handle runs as usual" --as director`.

The first-mate may still be told that the run is dead, because its former window is gone: trust your terminal, not that
message.

### After a restart of the Mac

Every session has ended, and nothing starts by itself. The runs, the missions and the mail are on disk.

1. `runwright status` still lists as live the runs the restart cut. If there are any, send the first-mate the message
   above now, before it opens: it reads it on starting.
2. `runwright setup` opens the first-mate, the monitor, the dashboard, then the bridge. The first-mate starts a new
   conversation; its unread mail is waiting for it.
3. [Play by hand](#play-a-run-by-hand) each live run, each in a terminal of its own, except those marked
   `trust interactive` (your own shaping sessions). Their workers open in the `machine` session (`runwright attach`),
   not in the project's.
4. The former workers are gone. If `status` shows a run `waiting for worker`, `runwright remedy <run> retry`, from
   another terminal, starts the step again in the same worktree; without it, the run may wait up to an hour before it
   escalates. Do the same if a run stays `waiting` with no worker shown and is not waiting for the CI (`node wait_ci` or `merge`).
5. A captain is not opened again by the setup. Once no run is live, `runwright upgrade --restart-sessions` opens the
   captains of the active missions, and the first-mate, afresh; before that, it is refused and docks the machine
   (`runwright sail` undoes it). Until then, answer their runs with `runwright remedy`.
6. Parked and failed runs have not moved: `runwright resume <run>`.
