# Runwright

**An agent factory that ships your backlog, on your rules.**

Runwright puts Claude agents to work on your GitHub issues, from a framed need to a merged pull request: the spec, the
plan, the code, the proof, the review, CI and the merge. You talk to one agent; a whole factory runs behind it, in tmux,
on your machine.

[![Release](https://img.shields.io/github/v/release/bdridi/runwright)](https://github.com/bdridi/runwright/releases)
[![Tests](https://github.com/bdridi/runwright/actions/workflows/tests.yml/badge.svg)](https://github.com/bdridi/runwright/actions/workflows/tests.yml)
[![License: MIT](https://img.shields.io/github/license/bdridi/runwright)](LICENSE)

[![One feature, end to end: shaped live in a terminal, approved on its issue, then built and merged on the dashboard](https://bdridi.github.io/runwright/img/hero.gif)](https://bdridi.github.io/runwright/)

**[Website](https://bdridi.github.io/runwright/)** · **[Documentation](https://bdridi.github.io/runwright/docs.html)** · **[First try](docs/getting-started.md)** ·
**[Release notes](plugins/runwright/release.md)**

> ⭐ **If Runwright is useful to you, star this repository** (the Star button, at the top right of this page): it
> is how others find it.

## What you get

- **Shape**: a request, an idea or a backlog issue becomes a small feature with its spec and its acceptance criteria,
  published as an issue that waits for your yes.
- **Build**: a `ready` issue becomes a merged pull request. The run creates the worktree, has the plan then the code
  written, runs your proof command, opens the PR, has it reviewed, waits for CI and merges.
- **Stay in control**: you set the trust (`full`, `review`, `supervised`) by project, by mission or by issue. A gate
  stops the run and waits for you; nothing is merged that you asked to see first.
- **Get back on its feet**: a run saves its state after each step and resumes where it stopped. What is stuck escalates
  to an agent that answers under its charter; only what the charter forbids comes up to you. A bug goes to `heal`:
  diagnosis, red test, fix.
- **See everything**: a local dashboard shows each run step by step, the decisions that wait for you, the missions,
  the costs and Claude's quota.

[![The Portfolio: one card per product with its lanes, its live runs, its mission, its health and its cost](https://bdridi.github.io/runwright/img/portfolio.jpg)](https://bdridi.github.io/runwright/)

The idea fits in one sentence: **what is mechanical is played by Python, what takes judgement is given to an agent**. A
workflow describes in YAML what has to be done; a dumb engine executes it step by step; the agents only write what takes
thinking (a spec, a plan, code, a review, a decision).

## The path of a feature

1. **Shaping**: `/runwright:shape "<request>"` or `/runwright:shape #120 #123` (backlog issues) in your session
   (interactive), or the `shape` workflow (autonomous: `runwright launch shape --issue 120 123`). The product writes the feature, the architect gives its advice (size `small` or `medium`, slices); the
   specs are merged by a PR and the issues published as `proposed`.
2. **Approval**: you move the issue to `ready` on GitHub. The status of an issue triggers a workflow through the
   [`[triggers]` table](docs/reference.md#which-workflow-an-issue-starts-triggers): `ready` starts building.
3. **Building**: the monitor sends `issue.triggered`; the first-mate (or the captain) runs `runwright next`, which
   starts the workflow the `[triggers]` table gives for the issue's status, type and Size (by default `Bug` → `heal`,
   `tiny` and `small` → `strict-quick`, `medium` and `large` → `build`). The run creates the worktree,
   has the plan then the code written, runs the proof, opens the PR, has it reviewed, waits for CI and merges.
4. **Escalation**: when a run is stuck (proof red in a loop, question to the owner, gate), it writes to the first-mate
   or the captain, who answers with a remedy; only what falls outside the charter comes up to you.

## Installation

Requirements: macOS or Linux, `python3` 3.15 or later (standard library only), `git`, `gh` logged in (scope `repo`),
`claude` (Claude Code) and `tmux` 3.8 or later (macOS: `brew install tmux`; Linux: a
distribution may be behind, then build it from its [release](https://github.com/tmux/tmux/releases)).

Three moves:

```
claude plugin marketplace add bdridi/agent-plugins      # 1. the `bdridi` marketplace, which lists the plugin
claude plugin install runwright@bdridi                  # 2. the plugin (or `/plugin install runwright@bdridi`)
```

The marketplace `bdridi/agent-plugins` only lists the plugin: Claude Code fetches it from `main` of this repo, the
folder `plugins/runwright/` alone: what it holds is all a machine receives.
To try an unpublished branch for one session: `claude --plugin-dir /path/to/the/clone/plugins/runwright`.

3. In a new Claude Code session: **`/runwright:setup`**. The skill checks the tools, then runs `runwright
   setup` (the plugin's copy, `${CLAUDE_PLUGIN_ROOT}/bin/runwright setup`, as long as `runwright` is not in the
   `PATH`). This command:
   - creates `~/.runwright/` and, if missing, `~/.runwright/config.toml` with every setting commented out;
   - installs the **launcher** `~/.local/bin/runwright` (and warns if `~/.local/bin` is not in the `PATH`:
     the monitor and the dashboard then cannot start; `docs/getting-started.md` says how to recover);
   - opens three tmux windows in `~/.runwright/`: the **first-mate**, the **monitor** and the **dashboard** (never
     twice: running the command again only recreates what is dead). They live on Runwright's own tmux server, in the
     session `machine`: `runwright attach` shows them, and leaving stops nothing.

   The skill then registers your projects in `~/.runwright/config.toml` and gives you the dashboard address. Before the
   first launch, accept the workers' permission mode (`docs/getting-started.md`, *Before you start*).

   Runwright ships **bare**: its roles have no rule about how software is built. While no role names a rule or a skill,
   `/runwright:setup` offers the harness https://github.com/bdridi/harness. One yes installs its plugin, `mainstay`, and
   attaches it to the product, architect, developer, diagnoser and reviewer roles; a no changes nothing. You can also
   clone it and name its folders by path: [both ways](docs/getting-started.md#your-own-rules-and-skills).

Then, in each project: **`/runwright:init-project`** (its config `.runwright/config.toml` with the proof command
active and every other setting commented out,
its `AGENTS.md`, the issue types and the `Runwright Status`, `Runwright Size` and `Runwright Trust` fields on GitHub).
It ends with a question of Claude Code, whether it trusts each repository: answer it in your own terminal, in
`runwright attach <project>`; until then a launch is refused.
The step by step of a first try is in `docs/getting-started.md`.

Already installed? [Running Runwright day to day](docs/operating.md) has the commands by need, the bridge, the phone, and
what to do when something is wrong.

## How it works

```
   director ◄── first-mate ────── launches ─────┐
   (word)        │  one per machine,            │
                 │  every project               ▼
                 └ launches ► captain ─ launches ► run ── one per workflow in progress
                             one per mission     │  (one issue, or none: shaping)
                                                 │
   messages: mailboxes (SQLite) ◄────────────────┤  role reports, facts, remedies, escalations
        ▲                                        │
     monitor (only one, observes)                ├─► eventStore: the journal (SQLite, the dashboard)
                                                 └─► codeHost (GitHub) · mail (SQLite) · worktrees (git) · sessions (tmux)
```

### The pieces

- **Workflow**: a YAML file, a graph of nodes. A node is an agent turn (`role`), a deterministic action
  (`action`: create the worktree, run the proof, push, open the PR, wait for CI, merge…), a decision
  (`gate`) or a group played together (`parallel`). Each result leads to the next node (`on:`), with capped
  returns (`max`); an unexpected result escalates.
- **Run**: the execution of a workflow on an issue (building) or a request (shaping). It runs in its own
  tmux window (`runwright run <id>`), saves its state after each step and resumes where it stopped; its actions
  are idempotent. It launches the **workers** (Claude sessions, one per role turn) and reads their reports.
- **Roles**: `product` (frames the need), `architect` (the technical plan), `developer` (the code), `reviewer` (the
  review). Each has its skill, its model and the list of results it may return.
- **Agents that judge**: the **first-mate** (one per machine, the director's only interlocutor) and one **captain** per
  **mission** (a `Mission` issue whose sub-issues are its items). They launch the runs, answer escalations with remedies (`retry`, `send_back`,
  `answer`, `park`…) under their **charter**, and note what they decided alone. At rest, they consume nothing.
- **Monitor**: only one per machine. It observes (GitHub, the runs, the workers), sends **facts** (`issue.triggered`,
  `run.done`, `ci.red`, `worker.dead`…) and wakes an agent as soon as its mailbox has unread mail.
- **Director**: you. The last resort, not the first question. You approve what is published (`proposed` →
  `ready`), start the missions, settle what the charter forbids.
- **Journal**: a SQLite database (`~/.runwright/runwright.db`): runs, events, missions, costs. The **dashboard**
  (`http://127.0.0.1:7800`) reads it: the graph of each run, escalations, missions, costs and Claude quota.

### The built-in workflows

| Workflow | Family | What it does |
|---|---|---|
| `shape` | shaping | a request or a backlog line becomes a ready feature |
| `qualify` | shaping | a `proposed` Opportunity gets a verdict (product, with the architect's advice) as a comment and becomes `qualified` |
| `build` | building | an issue becomes a merged PR: plan, code, proof, review, CI |
| `quick` | building | an issue becomes a merged PR: developer, proof, merge, with no plan and no review |
| `strict-quick` | building | an issue becomes a merged PR: no plan, but validated by a reviewer before publication (default for `small` issues) |
| `heal` | building | a Bug becomes a merged PR: diagnosis and red test, remedy, proof, validation, CI |
| `spike` | building | a `ready` Spike: the architect checks the hypothesis with throwaway code on its branch, pushed with no PR; `outcome:*` conclusion and report on the issue, which is closed |

A project adds its own in `<project>/.runwright/workflows/*.yaml` (a file of the same name replaces the built-in one).

## Documentation

- [The website](https://bdridi.github.io/runwright/): the tour, with the video and the dashboard's screens.
- [First try on a real project](docs/getting-started.md): from an empty machine to a first `quick`, a `build`, a `shape`.
- [Running Runwright day to day](docs/operating.md): the command for each need, and what to do when something is wrong.
- [Reference](docs/reference.md): the backlog, the `[triggers]` table, upgrading, every command, the configuration.
- [Architecture](docs/architecture.md): the contract between modules. [Vision](docs/vision.md): the why.
- [Release notes](plugins/runwright/release.md): what is shipped.

## Developing

```
python3 -m unittest discover -s tests
```

The plugin, as a user receives it, is `plugins/runwright/`: its code, its skills and its workflows are developed there;
tests, specs and docs stay outside (`AGENTS.md`, *Where things live*).

A PR writes neither the version nor `plugins/runwright/release.md`: it adds a fragment `changes/<fix|feat>-<issue>-<slug>.md` (a
note in English, see `changes/README.md`). On merge to `main`, the GitHub workflow `release` cuts the version,
tags it `vX.Y.Z` and publishes the release. Runwright is also a Runwright project (`.runwright/`): its defects, filed
by the first-mate or a captain (`runwright file-issue --runwright`), go to `heal`.

Python 3.15, standard library only. Every port has a `fake` adapter: the tests never call the real
GitHub, nor touch the real `~/.runwright` or `~/.local/bin`; real tmux only on a throwaway socket, real git only in
temporary folders. The engine (`plugins/runwright/runwright/engine.py` and its
satellites) has a budget of 500 lines, checked by `tests/test_engine_budget.py`. The repo rules are in `AGENTS.md`.

## License

[MIT](LICENSE). You can use, copy, modify and redistribute Runwright, including in a commercial product, as long as the
copyright notice and the licence text stay with it. Contributions are welcome: open an issue before a large change.
By contributing, you agree that your contribution is released under the same licence.

Runwright is built in the open by one person. If it saves you time, **star the repository**: it is the simplest way to
support it.
