# First try on a real project

This guide goes from an empty machine to a first `quick`, then a `build` and a `shape`. The agents have only just moved
to tmux: read the last section before starting, and keep an eye on the outputs.

Once the first run has gone through, [Running Runwright day to day](operating.md) is the page to keep open: the commands
by need, the bridge, the phone, and what to do when something is wrong.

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
- To practise without touching GitHub nor tmux: `RUNWRIGHT_FAKE=1 runwright ...` plugs in the in-memory adapters
  ([not with every command](operating.md#where-things-are)).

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

Runwright ships bare: its roles have no rule about how software is built. While no role names a rule or a skill,
`/runwright:setup` offers the harness https://github.com/bdridi/harness: on a yes, it installs its plugin `mainstay` and
attaches it to five roles (see *Your own rules and skills* below); on a no, it changes nothing and offers it again at
its next run.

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
  it); `runwright bridge` alone is refused in a session of Runwright. A tmux you started over SSH opens nothing, even
  once you are back at the Mac: use another terminal. In a tmux you started at the Mac, what counts is where its session
  was last attached from when the tmux window was created: from the Mac, the bridge opens on its screen; over SSH, nothing
  opens. Attach again at the Mac and open a new tmux window.
- **After an upgrade** the open bridge ends and a new one opens; the former window may stay, at a prompt: close it.

Its marks, its keys, how to close it and the settings of Apple's Terminal are in
[Running Runwright day to day](operating.md#the-bridge).

### Your own rules and skills

Runwright ships bare: a role has its own skill and its method, and no rule about how software should be built. You
attach your own, role by role, in `~/.runwright/config.toml`, so every project of the machine reads them; the files
stay where you keep them.

```toml
[roles.developer]
rules  = ["~/my-rules/tdd", "mainstay:rules/clean-code"]   # files or folders of markdown files, by path or from a plugin
skills = ["tdd", "mainstay:clean-code"]                    # names, paths of skill folders, or from a plugin
```

- **A rule** is a markdown file of plain text, one rule per file; its file name, without `.md`, is its id. Its text
  is written in the role's prompt, so keep it short. A folder gives every markdown file it holds, subfolders included
  (a linked subfolder is not entered).
- **A skill** is a folder with a `SKILL.md`. A name is looked up in `[skills] paths` (`~/.claude/skills`, then
  `~/.agents/skills`, by default); the role is asked to load it before it starts, with the path of its file.
- **From a plugin**: a rule or a skill of a Claude Code plugin you installed for the user is named by the plugin, never
  by the folder it is in: `"<plugin>:<path in the plugin>"` in `rules` (a file or a folder), `"<plugin>:<skill>"` in
  `skills`. The next run after an upgrade of the plugin reads the new version. Two installed plugins of one name are
  told apart by their marketplace, `<plugin>@<marketplace>:…`.
- `[agents.first-mate]` and `[agents.captain]` take the same two keys. The first-mate serves every project: only the
  machine's file names what it reads, by absolute paths or from a plugin.
- A project's `.runwright/config.toml` may give its own list for a role: it replaces the machine's. A relative path
  counts from the project's folder, so a project shared with a team commits its rules and names them.

**An example to start from.** The harness https://github.com/bdridi/harness holds rules and skills on how software is
built. There are two ways to attach it, and both give the roles the same rules and skills; choose one.

| | The plugin `mainstay` | A clone |
| --- | --- | --- |
| Choose it | to use the harness as it is | to read it, change it and make it yours |
| In the config | `mainstay:rules/tdd` | `~/harness/kit/rules/tdd` |
| To update | `claude plugin marketplace update bdridi`, then `claude plugin update mainstay@bdridi` | `git pull`; your own edits are read at the next run |

*With the plugin*: answer yes when `/runwright:setup` offers it. It installs the plugin and makes the lines of the five
roles active. By hand:

```sh
claude plugin marketplace add bdridi/agent-plugins && claude plugin install mainstay@bdridi
runwright config --attach-example   # the five roles at once, when no role names a rule or a skill
```

To choose role by role, leave out the last command: the machine's file and each project's file carry the example as
comments (`plugins/runwright/config/example.toml` in the repository), so uncomment, for each role you want, its header
(`[roles.developer]`) and its `rules` and `skills` lines. Nothing is read while they stay commented.

*With a clone*: clone it where you like, then run its `install`. It links the skills into `~/.claude/skills`, where a
role finds them by name, and makes `~/.claude/CLAUDE.md` import the harness's meditations.

```sh
git clone https://github.com/bdridi/harness ~/harness && ~/harness/install
```

Then name the folders by path in `~/.runwright/config.toml`, for each role you want:

```toml
[roles.developer]
rules  = ["~/harness/kit/rules/tdd", "~/harness/kit/rules/clean-code", "~/harness/kit/rules/ddd"]
skills = ["tdd", "clean-code"]
```

Use the plugin or `install`, not both, or every skill shows twice in Claude Code. The harness knows nothing of
Runwright: any other folder of rules and skills is attached the same way. `runwright instructions --role developer`
shows what the role will read; `runwright doctor` warns of a path or a name it cannot find, and a launch says it too.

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
runwright status                                  # the open escalations and their cause (`check` would mark the mail as read)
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
`--trust` and `--gate` of a launch can only tighten. The director can also give the issues of a live shaping their
level as they publish them (`runwright publish <id> --drafts f.json --as ready --trust full`, from their own session).

## 8. Fill the backlog

The backlog is made of issues ([reference](reference.md#the-backlog)). To group them, declare label prefixes in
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

**The mail** (`plugins/runwright/runwright/adapters/sqlite_mail.py`)
- Every message between the runs, their workers, the first-mate and the captains is in `~/.runwright/mail.db`, by
  address, read or not. Do not delete this file while a run is live: it holds the unread mail and the open questions.

**tmux** (`plugins/runwright/runwright/adapters/tmux.py`)
- **A whole run by a logged-in Claude has not yet been played in tmux.** Follow the first one with
  `runwright attach <project>`: each worker's window must show it at work, then the run must move on after
  its report. The windows of a run and its workers close when it is `done`.
- **tmux 3.8a and a preview of 3.8 have been tried**; `doctor` refuses anything older than 3.8 (ADR 0011).
- **A worker that waits on a question at its start** escalates `worker.blocked`, and the message names the question
  and its fix. Two are known: the repository is not trusted (`runwright trust --project <p>`), or the
  workers' permission mode was never accepted (*Before you start*).
- **With `CLAUDE_CONFIG_DIR` set**, Runwright cannot read which repositories Claude Code trusts: `runwright doctor`
  says so and a launch is not refused; an untrusted repository then shows as a `worker.blocked`.

**GitHub** (`plugins/runwright/runwright/adapters/github.py`)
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
