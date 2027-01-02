# Architecture V2 — the contract

> This document is **the contract** between the modules. The vision (the why) is in `docs/vision.md`. A module
> implements what is written here; if it needs to change the contract, it says so in its report instead of inventing it.

## 1. The repo tree

```
plugins/runwright/              the plugin, exactly as a user receives it, published from the marketplace
                                `bdridi/agent-plugins` (`runwright@bdridi`), which points at this folder (ADR 0012).
                                It reads no file above it. The paths indented below are relative to it, as are
                                those of the other sections
  .claude-plugin/plugin.json      name "runwright", its version (written by the release)
  LICENSE
  release.md                      the notes of each version (written by the release)
  bin/runwright                   the CLI entry point: python3, adds the plugin's folder to sys.path
  bin/runwright-launcher          the launcher copied to ~/.local/bin/runwright: runs the bin/runwright of the highest
                                  version in the Claude Code cache (standalone, no import of runwright)
  config/default.toml             the default configuration (roles, trust levels, charters, capacity, defaults)
  workflows/*.yaml                the built-in workflows: shape, build, quick, strict-quick, heal, qualify, spike
  skills/<name>/SKILL.md          roles (product, architect, developer, diagnoser, reviewer), agents (first-mate, captain),
                                  design guides (ddd, ux), setup, upgrade, init-project
  runwright/
    yamlish.py                    parser of the YAML subset (indented blocks only)
    workflow.py                   loads and validates a workflow -> Workflow (graph); finds its files by layer (plugin < machine < project)
    blocks.py                     the building blocks of a workflow for the Shipyard: actions (plugin, project), roles of the effective config, gates, ends
    commands.py                   the director's commands for the Shipyard: the slash commands (`usage` / `examples` header of the skills), the terminal commands (`examples=` of their declaration in the CLI)
    shipyard.py                   the Shipyard: the workflows of a scope (layer, validity, YAML, drawing, *uncommitted* mark) and its building blocks (`blocks`) read-only; `check` (verdict of a text) and `save` (writes a workflow file of the machine or the project, never git nor GitHub); `load_file` gives the verdict of `runwright workflows` (ADR 0005)
    engine.py                     the run: dumbly executes a workflow (budget of 500 lines with its satellites, `tests/test_engine_budget.py`; imports neither GitHub nor tmux)
    specs.py                      where a project's specs live (`[specs] dir`): the root, the line its readers are given, the stop on specs left at the home root (§12)
    scope.py                      pure multi-repo logic: repos in play, focus, home repo, locations (§11)
    units.py                      the units of a node (per repo or per branch) and their combination
    choices.py                    the choices of a run and the losses its roles found: the report's check and its true author (`runwright report`), the list, the text of the issue's comment and the merge gate's reason (`list_choices`); pure logic, the engine does not import it (`roles.py` puts its closed list in the prompts)
    issue_block.py                reads and writes the ```` ```toml # runwright ```` block of an issue (a Mission issue's orders included)
    backlog.py                    the backlog labels a project declares (`[backlog] label_prefixes`): the line its agents read in `runwright instructions`, the `capability:<slug>` labels a shaping creates (not in the engine)
    drafts.py                     the format of the published issues (ADR 0005): drafts of a JSON or of the ```` ```json # runwright-drafts ```` block, dependency order, bodies, queue value, the issues a draft answers; pure logic, shared by `publish_issues` and `runwright drafts`
    triggers.py                   the `[triggers]` table: which workflow the status of an issue starts (`resolve`, `route_for`, `errors`); the engine does not import it (§13)
    rework.py                     the director's return (`rework`): the run it replays and its comments as instruction; the engine does not import it (§13)
    writers.py                    which reviews and comments reach a worker: those of who can write, the others journaled; the engine does not import it (§9)
    messages.py                   envelopes: Message, Report, Escalation, Remedy; their (de)serialisation
    actions.py                    the built-in deterministic actions, by name
    roles.py                      the role table (skill, cli, model, allowed results) and the prompt of a turn
    named.py                      the rules and skills the config names for a role or an agent, wherever they live:
                                  the files, the section of the prompt, what could not be read (§5)
    installed_plugins.py          where Claude Code has installed a plugin, or why it gives no folder; `named.py` alone
                                  calls it (§5, ADR 0013)
    instructions.py               the resolution of a role layer by layer (core, method, extends), the instruction files
                                  of a project and their fingerprint
    isolation.py                  the variables that separate the parallel runs of a project: slot and ports (§10)
    config.py                     reads config/default.toml + ~/.runwright/config.toml + <project>/.runwright/config.toml (merge);
                                  the project registry of the machine (`[projects.<alias>]`: `project`, `path`)
                                  `[specs] dir` (default `specs`): the root of the specs from the home repo's folder, `.` for that folder (§12)
    config_file.py                the commented config file: every setting of the defaults (their text), added as a comment
                                  to a project's or the machine's file; a role's `rules` and `skills` with the values
                                  of the example harness (`config/example.toml`), which it also makes active in the
                                  machine's file (`--attach-example`)
    routing.py                    the single addressing rule (§6), the agents that judge
    dock.py                       the dock: state of the machine before an upgrade, its transitions (§8.4)
    launch.py                     the launch command (capacity, owner, Blocked by, trust); missions
    trust.py                      the trust levels and the policy of each gate, resolved at launch (§4.1)
    filing.py                     `runwright file-issue` without an observation: an ordinary issue, of any type
    defects.py                    `runwright file-issue`: signature, deduplication, recurrence, template (§8.2)
    feedback.py                   `runwright feedback`: what an outside machine sends about Runwright (§8.2.1)
    private_details.py            what a public text must not hold: a registered project, a folder, an email (§8.2.1)
    monitor.py                    the monitor loop: two cadences (§8), its probes (§13)
    round_cache.py                the code host reads of a monitor round, made once: one list of open issues per project
    costs.py                      the cost of the sessions: workers of a run, interactive shaping, steering (§7.1)
    transcripts.py                reads the Claude Code logs (~/.claude/projects): first prompt, responses, marks
    pricing.py                    the price of a response at the API rate, its tokens by type
    quota.py                      the Claude quota (5 h / 7 d windows) noted by `runwright statusline`; its reading
    escalations.py                delivery of an escalation; redelivery of the undelivered ones
    machine.py                    `runwright setup`: ~/.runwright, the launcher, the terminals of the first-mate,
                                  the monitor and the dashboard
    upgrade.py                    `runwright upgrade`: guards, lock, version, completed config files, notification
                                  (or restart) of the agents, relaunch of the dashboard and the monitor, release notes
    bridge.py                     `runwright bridge`: builds the view on its own tmux server (`runwright-bridge`: the sidebar, and a
                                  client of Runwright's server nested beside it) and attaches the director to it; only a view,
                                  it speaks to tmux itself, not through the `Sessions` port
                                  `--open`: the same in a new window of the director's terminal application
    terminal_window.py            opens a command in a new window of Terminal, iTerm2, WezTerm, Ghostty or kitty: which are
                                  installed, whether there is a screen; knows nothing of the bridge
    sidebar.py                    the bridge's left pane: the windows that carry a handle, by project, with the agent tool
                                  and the model written on each (`@runwright_cli`, `@runwright_model`); its view (scroll,
                                  frame), the mouse and the keys, and the session it shows, which it names in the header
                                  (`@bridge_title`, the top border of the right pane); the only module that needs `curses`
    cells.py                      the width of a text in cells of the terminal, as tmux draws it; its cut to a width
    folder_trust.py               `runwright trust`: each agent tool asks its question once, in a session the director attends
    tool_trust.py                 whether an agent tool (Claude Code) trusts a folder: read in its file, never written
    capacity.py                   the lanes by family: how many, from which layer, who occupies them, what is refused (§8.5)
    doctor.py                     `runwright doctor`: the read-only health check of the machine and the projects
    doctor_report.py              its last report, `~/.runwright/doctor.json`: written by the CLI and the monitor, read by
                                  the dashboard (ADR 0003)
    blocking_order.py             the order of the waiting issues, following what blocks them
    waiting_snapshot.py           the ready issues waiting to start, `~/.runwright/waiting.json`: written by the
                                  monitor, read by the dashboard (ADR 0007)
    effective.py                  `runwright config --effective`: the config layer by layer, what a launch would resolve
    cli.py                        the subcommands of bin/runwright
    ports/code_host.py            Protocol CodeHost + dataclasses
    ports/mail.py                 Protocol Mail: the mailboxes, by address (ADR 0010)
    ports/worktrees.py            Protocol Worktrees: the folder of a run's branch (ADR 0009)
    ports/sessions.py             Protocol Sessions: where the agents run, can be seen and typed to (ADR 0011) + Worker;
                                  `open_terminal(…, cli="", model="")`: the agent tool and the model it runs, only shown
    ports/event_store.py          Protocol EventStore + dataclasses
    adapters/fake_code_host.py    in memory
    adapters/github.py            through `gh` (subprocess)
    adapters/fake_mail.py         in memory: the mailboxes, and what went through them
    adapters/fake_worktrees.py    in memory: the paths, no folder
    adapters/git_worktrees.py     through `git` (subprocess), under `~/.runwright/worktrees/`
    adapters/fake_sessions.py     in memory: workers, sessions; scriptable (programmed worker answers)
    adapters/tmux.py              through `tmux` (subprocess): a session is a window of Runwright's own server
                                  (`@runwright`), its agent the pane that carries the handle, whatever stands beside it;
                                  the agent's tool and model are on the window too, each when there is one, for the bridge
    adapters/sqlite_mail.py       the mail in SQLite, `~/.runwright/mail.db` (§7.2)
    adapters/sqlite_store.py      SQLite; `:memory:` serves as the fake
    dashboard/server.py           http.server, read-only on the database, 127.0.0.1; only writes: the dock (§8.4) and, through the caller's `shipyard` provider, `POST /api/shipyard/check` (the verdict of a text) and `/save` (the file of a workflow: the only thing the server has written, never a commit); four reads outside the database: `GET /api/shipyard/workflows`, `/workflow`, `/blocks` and `/commands`, returned by the same provider
    dashboard/box_office.py       the Costs page: runs (workflow, role, model, distribution, day, top) and steering
    dashboard/programme.py        the programme of a mission: the drafts of its preparation, the sub-issues of its Mission issue and its navigation
    dashboard/run_list.py         the list of the Workflows page: the runs of a scope filtered, counted and paginated in SQL
    dashboard/at_work.py          who holds a live run (agent, script, the one deciding), deduced without recording anything (ADR 0003, 0004)
    dashboard/questions.py        the questions of a run, counted per step and per one asked for the bubbles of its journey, with who held those to the owner (ADR 0004) and which wait
    dashboard/issue_cost.py       what an issue cost over all its runs, by role, keyed by project + issue (ADR 0003, decision 5)
    dashboard/week.py             how the factory did over the last 7 days, for all products or one: the runs finished, those which arrived without the director, the median time of a build, the machine's sleep left out, and what was spent, deduced from the runs, their events and the sleeps (ADR 0003, 0004)
    dashboard/asleep.py           the time the machine slept, which no duration counts: the recorded sleeps clipped to a window
    dashboard/index.html          the page: Portfolio, the four areas (the Factory is built, the others say "soon") and the Platform
.claude-plugin/marketplace.json the repo's own marketplace, which lists only `runwright-shape`
plugins/runwright-shape/        the second plugin, "shape light" (ADR 0005, §14): `plugin.json` (name
                                "runwright-shape", without `version`: each commit is one), its only own file
                                `skills/shape-light/SKILL.md`, and relative symbolic links, never copies,
                                to `runwright`, `config` and `skills/{product,architect}` of
                                `plugins/runwright/`, and `cli` to its `bin` (claude.ai refuses a plugin that has a `bin/` folder)
tools/release.py                the release on merge: the fragments of `changes/` become a version (§8.3); with
bin/release                     its entry point, outside the plugin: only the release uses them
tests/test_*.py                 unittest, `python3 -m unittest discover -s tests`
```

Code rules (reminder from AGENTS.md): Python 3.15, standard library only; public functions that read
like a story; displayed messages, docstrings, comments and test names in English.

## 2. The workflow grammar

Header: `name`, `family` (`shaping` | `building`), `input` (`issue` | `request` | `issue_or_request`: `shape`, which starts from one or several issues or from a request; the request is each issue's title, body and the comments of those who can write to the repository (§13, the others in the journal), then the director's `--request` under `## Director's words`), `start`, `nodes`. Optional:
`description`, `gates` (nothing else).

A node has **exactly one** of these keys: `role`, `action`, `gate`, `parallel`. And:

| Key | Value |
|---|---|
| `role: <role>` | an agent turn; `prompt:` (optional, text) details the instruction of the turn |
| `action: <name>` or a list of names | actions played in sequence, the first not returning `ok` stops and gives its result |
| `gate: <name>` | a decision; results `approve` / `revise` |
| `parallel:` list of node names | these nodes (role or action, without `on`) play together; result `ok` if all return a success result (`ok`, `done`, `approved`, `agreed`), else the first other result in list order |
| `for_each: repos` | (role or action) one turn per repo of the project, in sequence; same combination as `parallel` |
| `on:` | `result: node`, or `result:` + block `next: node` / `max: N` (cap of passes through this return) |

Reserved ends: `done`, `escalate`, `park`. A result absent from `on` → escalation with cause `<node>.<result>`.
An exceeded `max` → escalation `<node>.loop`. The validator refuses (with the line): unknown key, unknown target node,
unreachable node, missing `start`, unknown role (per the config), unknown action (per the registry).

**The three layers.** A workflow is found by its name in `workflows/` of the plugin, in `~/.runwright/workflows/`
(the machine; `RUNWRIGHT_HOME/workflows/`) and in `<project>/.runwright/workflows/`, in this order: plugin < machine <
project, the highest layer replaces those below. `workflow.layered(project_dir)` returns a `WorkflowFile(name,
layer, path, overrides, overridden_by)` per file; `discover(project_dir)` only keeps the winners and it is what
the launch, `[triggers]`, the mission, the dashboard graph and `runwright workflows` read. Only `workflow.py`
knows the layers: the engine changes nothing for them. The machine folder is never created, and a project whose
`.runwright/workflows` is the machine's (home as the current folder) adds no project layer. A
machine workflow is validated with the machine config (plugin < machine), never that of a project: it cannot
use the action or role that a project alone declares.

YAML subset (`yamlish.py`): mappings and `- ` lists in blocks indented with spaces; scalars: bare or
quoted strings, integers, `true`/`false`; `#` comments; `|` multiline strings. Refused with line
number: tabs, `{`, `[`, anchors, tags, multiple documents. `parse(text) -> dict | list`.

## 3. The messages (`runwright/messages.py`)

Everything that circulates is a `Message`: `id: str`, `sender: str`, `to: str` (an address, §6), `kind: str`,
`body: dict`, `at: str` (ISO). The `kind`s:

| kind | From → to | body |
|---|---|---|
| `report` | worker → its run | `{"result": "done", "summary": "...", "data": {...}}` (`data` optional) |
| `question` | worker → its run | `{"to": "<role>" \| "owner", "question": "...", "ask_id": "<id to answer>"}` |
| `answer` | run/owner → worker | `{"ask_id": "...", "answer": "..."}` |
| `escalation` | run → owner | `Escalation`: `{"item", "run", "node", "cause", "context", "tried": {...}, "recommendation"}` |
| `remedy` | owner → run | `{"remedy": "<name>", "node": "<node>"?, "instruction": "..."?, "role": "..."?, "answer": "..."?, "decided_alone": bool}` |
| `fact` | monitor → address | `{"fact": "<name>", "subject": "...", "detail": {...}}` (e.g. `pr.merged`, `ci.red`, `worker.dead`, `run.dead`, `mission.orders_reloaded` sent by `mission reload`, `note` sent by `tell`) |
| `wake` | monitor → agent (terminal) | text only, never in a mailbox |

The dock facts (§8.4, sender `dock`): `machine.docking` (`by`, `at`, `park_gated`, `live`, `parked`) to the
first-mate and the registered `running` captains; `machine.docked` (`since`, `by`) to the first-mate only;
`machine.sailing` (`by`, `relaunched` [{run, owner}], `not_relaunched` [{run, reason}]) to the first-mate and the
captains. The caller of a `dock` or a `sail` is not warned.

Remedies (`remedy`): `answer`, `retry`, `send_back`, `consult`, `reask`, `resume`, `rerun_ci`, `park`, `override`,
`approve`, `revise` (the last two answer a gate). Reserved causes besides `<node>.<result>` and
`<node>.loop`: `question` (a worker asks the owner; its context reads `<role> asks <to>: <question>`, for a node's role,
a relay and a consultation), `gate.<name>`, `worker.dead`, `action.error`,
`worker.blocked` (the worker of a unit could not start: its session waits on a question, ended at once, or its folder does
not exist; the context names it and its fix, `retry` starts it again with the instruction it did not receive; in a
`for_each`, the instruction goes to the first repo's worker only: when a later one is blocked, give it again with
`retry --instruction`),
`issue.unreadable` (the issue of the run could not be read at the first `for_each` node: GitHub down or limited; `retry` reads it again),
`integrity` (always to the director).

## 4. The run (`runwright/engine.py`)

```python
class Run:
    def __init__(self, workflow, state, ports: Ports, actions, roles, clock=time.monotonic): ...
    def play(self, wait: bool = True) -> str:   # plays up to an end; returns the status
```

`Ports` is a dataclass `(code_host, mail, worktrees, sessions, store, config)`. `RunState` (dataclass, serialised as JSON in
the database): `id, workflow, family, project, issue (int|None), request (str|None), mission (str|None), owner
(str|None: who its escalations go to, set by `launch`, which already computed it for its guards), trust (the trust level), gates (dict[str, str]:
the policy of each gate, frozen at launch), node, status, passes: dict[str,int], context: dict,
waiting: dict|None, history: list[dict]`.

- `clock` (seconds) is injectable: the tests move time forward without waiting. It measures the silences
  (`active_at`), so by default it is the clock of the time awake (`time.monotonic`): it stops while the machine sleeps.
  It restarts at a reboot, so `runwright run` starts the silence of each awaited worker again before playing.
  `history[].at` is an instant, on the wall clock.
- `passes` counts the passes per node (`passes["build"]`) and, for a return capped by `max`, per result
  (`passes["proof.red"]`); exceeding `max` escalates `<node>.loop`.
- `waiting` (the current step, `None` between two steps): `{"units": [...], "escalation": {"cause", ...} | None,
  "consult": {"worker", "role"}?}`. A unit: `{"node", "repo", "result", "worker", "relay", "rounds", "nudges",
  "active_at"}`, one per worker, per repo (`for_each`) or per branch (`parallel`).

A `report` or a `question` is attached to its unit by the single key `unit` of its body (the one of the worker's prompt,
`<key>:relay` for the worker of a relay, `<run>:<node>:<pass>:consult` for a consultation): without a key, or with the
key of an earlier pass, the message is journaled as a `fact` (`ignored`) and has no effect.
Exception: the answer of a relay (`<key>:relay`) arriving after its node is journaled as `answer` (`late`). The
sender's name is no longer used to match it.

Statuses: `running`, `waiting` (a worker, a gate, a remedy), `escalated`, `done`, `parked`, `failed`.

The story of `play()`:
1. read the unread mail of its mailbox, one message at a time (`mail.check(address)`, which does not consume); if never
   journaled (`store.seen`): apply it, journal it (`store.record_message`), acknowledge it (`mail.ack`);
2. while the status is `running`: play the current node, save (`store.save_run`) after each step;
3. watch the silence of the workers; if the run is waiting and its mailbox is empty: with `wait=True`,
   `mail.check(address, wait=True, timeout=<next silence deadline>)` then back to 1; with
   `wait=False`, `play` returns the status (the tests play step by step this way). `runwright run <id>` calls `play()`
   and so loops until `done`/`parked`/`failed`. A relaunched run resumes on its saved state; a run that crashes is
   noted `failed` and resumes the same way.

The protocol, in the run and never in the YAML: relay of questions (a `question` to a role → a turn of this
role with the question, then `answer` to the asker: the run writes the answer in the mail and the asker's command,
`runwright ask`, returns it, whether it was waiting or is run again (§7.2); the relayed report passes its `summary`,
and its `data.repos` only widens `in_play`, to the repos that already have a worktree in the run, §11; a role's answer,
relayed or consulted, is journaled as `answer` with the report's `data`, whose `gates` tighten like a node's; during this
relay, a question to a role is only journaled: the same one gets the relay's answer, another stays open and is relayed
when its asker runs its command again after the relay; so is a question whose escalation is open (the owner is not told
twice); the asker's `blocked` report is held, and it is the relay worker whose silence is watched (nudge, then
`worker.dead` with the held report);
to `owner` → escalation `question`, and the consulted role's question is journaled too); cap of rounds (config `max_exchange_rounds`: the questions relayed); during a
consult, only the consulted role's questions are taken up: another worker's is journaled, without counting as activity,
since the consult's report restarts the node; nudge of a silent worker (`reask`, `resume`; one that cannot be typed is
said in the run's window and never ends the run); a unit's worker that cannot start escalates `worker.blocked` (a
relay's or a consultation's still ends the run `failed`); idempotence: an action of a
step (key `<run>:<node>:<pass>`, followed by `:<repo>` for a `for_each` and by `:<action>` when the node chains
several) already noted `action_done` in the journal is not replayed, its result is read back; a `wait` result
is not noted (the action is replayed at the next wake-up);
`decided_alone` of a remedy is journaled and set on the issue (field or comment).

Gates: the run reads the frozen policy of each gate in `state.gates` (`ask` | `skip` | `park`; an absent gate
waits, `ask`). `ask` → escalation `gate.<name>` to the owner, waiting for an `approve`/`revise` remedy; the instruction
of a `revise` goes to the node taking over. The escalation's text is followed by
`context["gate_reasons"][<name>]` when an action wrote one (`list_choices`, for `merge`). `data.gates` is there for the projects' workflows: the shipped roles hold the merge through `choices` and `holds` (§7). In a mission, the owner is the captain. A report can **tighten** the
remaining gates (`data.gates`, e.g. `{"merge": "ask"}`: skip < park < ask), never loosen them; the run journals
`gates`.

### 4.1 Trust (`runwright/trust.py`)

A trust level is a table of policies, `[trust.<level>]`: shipped are `full` (`"*" = "skip"`), `review`
(`"*" = "skip"`, `merge = "ask"`), `supervised` (`"*" = "ask"`); a project adds some or overrides them. The policy of a
gate in a level: the most precise wins, `"<workflow>.<gate>"` (or the table `[trust.<level>.<workflow>]`), then
`<gate>`, then `"*"`, else `ask`. Nothing to list: only the exceptions are written.
The shipped default is `[trust] default = "review"`: the merge waits for the director; a project (`[trust]`) or an issue
(`Runwright Trust` field) loosens it if wanted.

`launch` resolves everything once and freezes it in the run (`state.trust`, `state.gates`, journaled in `run_started`):

```
level   = `[fields] trust` field of the issue | `trust` of the mission
          orders | [trust] default             (config layers: plugin < machine < project < `[config]` of the orders)
gates   = policy(level, workflow, gate) for each gate of the workflow
        < `gates = { merge = "ask" }` of the issue's block
        ⊓ --trust <level> and --gate <gate>=<policy> of the launcher: they only tighten
during the run: a report only tightens
```

`state.trust` is the level in force (`level_in_force`), while `gates` are resolved from the issue's level as above. In
this order: without a launcher level, the issue's; when one of the two lets product decide and the other does not, the one
that does not; else the launcher's when it is at least as strict on every gate, the issue's otherwise.

**Who settles a choice** (`roles_decide`): under `full` and `review`, by name, product its product questions and the
architect its technical ones; the run never stops for them. Under any other level, a project's own included, the
director decides the product questions on product's recommendation. There, approving the plan decides what it says, and
the architect settles alone after it, except what cannot be undone, which it asks the director; when the run does not
wait on the plan (gate `plan` absent or `skip`), the plan itself is covered too. The prompt of a building run's role says
so (§5), with the closed list of what cannot be undone (`choices.CANNOT_BE_UNDONE`: a stored value lost or altered,
something the merge sends outside, a program we cannot update that stops working). A choice that cannot be undone and
that the director did not make tightens `merge` to `ask`, whatever the level.

**A loss a role found**: every role of a building run judges by that closed list, and no other. The author declares its
choice; the reviewer then reads the real diff against the list, and the diagnoser its remedy. Having chosen nothing,
they report a loss as `holds` (§7), which tightens `merge` to `ask` the same way; a role that cannot name what is lost,
sent or broken holds nothing. The reviewer sends it only with `approved`: a hold sent with a rejection would outlive
the fix. `quick` has no reviewer: there the author alone says it.

Only the director loosens: by editing the issue or the config, or by publishing a shaping with its level (`runwright
publish --trust`, §14). The old names are still read: `assisted` → `supervised`,
`autopilot` → `full` (issue, block, and the state of a run from before 0.8.0 read from the database). An interactive
shaping run has the level `interactive`.

The context of a run (`state.context`) carries what the actions and the roles pass to each other: `repos` (one state per
repo, §11), `in_play`, `focus`, `repo_path`, `reports` (the last report per node), `drafts` (issues proposed by shaping), `slot`, `port_base`,
`ports_per_run` (§10), `gate_reasons` (what follows the text of a gate, per gate) and `choices` (`{"url", "by":
{"product": 2, "director": 1}}`, the choices comment of the issue).

The dashboard points at these choices without copying their text. Each row of `/api/runs` and the `run` of
`/api/run/<id>` carry `choices`, the same `{"url", "by"}` or `null`; the page composes the mark's label and links it to
the comment. `/api/runs?choices=1` keeps the runs that have one (`json_extract` on `state_json`, no column), and
`facets.choices` counts them under every other filter.

`/api/run/<id>` also carries `questions`, read from all the run's events (its `events` stop at the first 2,000): one row
per step and per one asked, in the order first asked, `{"node": "code", "to": "architect", "count": 3, "waits": false}`.
`to` is a role's name, or who held a question to `owner`: `director`, `first-mate`, `captain` (ADR 0004). One question
is one `ask_id` (§7.2), and belongs to the node of its first event. `waits`: the run is live, the node is the one being
played, the question was sent in its current pass and has no `answer` yet.

## 5. Actions (`runwright/actions.py`) and roles (`runwright/roles.py`)

An action: `def name(ctx: ActionContext) -> ActionResult`; `ActionResult(result: str, data: dict)`. The registry
`ACTIONS: dict[str, callable]`. `ActionContext` gives `state`, `ports`, `config`, `repo` (for `for_each`). Built-in:
`worktree` (branch `<prefix>/<issue>-<slug>`, see below, + worktree through the worktrees port, in
`~/.runwright/worktrees/<project>[/<repo>]/<branch, slashes as dashes>`: `<project>` is its alias in the machine registry,
else its GitHub repo's name, `<repo>` is there when the project has several; a new branch starts from the fetched head of
the default branch, a branch that exists keeps its name, its commits and its worktree), `proof` (the project's `proof` command in the
worktree, `ok`/`red`), `sync_base` (first brings into play a home whose branch is ahead, §11; merges origin's default branch into the branch when it is behind, in the worktree, without pushing; `ok`, or `conflict` after `git merge --abort`, which the workflows send to `resolve`; it plays every repo in play, focus or not, §11), `push` (git push of the branch; it plays every repo in play, focus or not), `open_pull_request` (reuses an existing PR), `wait_ci`
(`ok`/`red`/waits for a `ci.*` fact; `conflict` on a conflicting PR, which the workflows send to the `resolve` node:
the developer merges the default branch into it, the safety net of a base that moved during the review and the CI; without any check after `[ci] grace_seconds`, `no_checks`, which
escalates,
unless the repo declares itself without CI with `ci_required = false`, or the project with `[ci] required = false`;
`unknown_mergeable` if GitHub does not say the mergeability; it plays every repo in play, focus or not), `merge` (nothing if already merged; the branch is first brought up to date if it is behind, then pushed; a HEAD an earlier try could not push, refused or cut by a crash, is pushed on the replay; `conflict` on a
PR conflicting with its base. **It merges a commit only once proved**: `wait_ci` notes in the repo's location, `proved`,
the PR's commit whose CI it read when it says `ok` (the `head` of the PR, read before the CI: never the worktree's HEAD, which GitHub may not show yet), and drops that note when it starts again. For any other commit, `merge` reads its own CI,
again during `[ci] grace_seconds` until the PR shows that commit (`head` of the PR, GitHub answers for the previous one
until then): running = `wait` for a `ci.*` fact, without going back through the `merge` gate; green = merge; red =
`ci_red`; no check, or a commit the PR never shows, = `no_checks`, which escalates (a repo without CI and without any
check merges at once). In a run with several repos, every PR still to merge is brought up to date and proved before the
first is merged; the result names the repo concerned in `repo`. If the base moves during the merge call, the branch is
updated and goes through the same checks; `base_modified` remains when nothing was brought in, or without a `proved`
note (a workflow without `wait_ci`, as `shape`: nothing to compare with, the merge follows the update at once)),
`publish_issues` (creates the `drafts` of the
context, with type, size, milestone (a release) and *Blocked by*, then, for a run attached to a mission, as a sub-issue of its Mission issue (`add_sub_issue`, ADR 0008); idempotent by title and by parent. A draft's `trust` goes in the `[fields] trust` field, only on an issue that has no
status yet; the status is written last, so that a `ready` issue is never seen without its size, trust and parent. An
unknown level, a renamed trust field that does not exist, or, outside an interactive shaping, a level looser than the
project's default creates no issue), `comment_report` (the last report
on the issue), `list_choices` (keeps the choices of the run's `worker_report` and `answer` events in the one comment of
the issue whose first line is `<!-- runwright:choices -->`: one line per choice, ending with `<!-- run:<run id> -->`; a
run replaces its own lines in place and keeps the others, an unchanged comment is not written. It lists the choices that
stand, one per question: a node's new `worker_report` replaces the choices of its previous one, per repo, and the last
choice on a question wins. It writes `gate_reasons.merge`: the choices that cannot be undone and that the director did
not make, with what each loses, sends or breaks, then the standing `holds` (those of the last report of each node and
repo: `Found by the reviewer: ...`), then the choices and holds since dropped that held the merge (a run never loosens its
gates), else the number of choices; with the link of the comment when there is one. A hold never enters the comment. A comment whose lines of the run are all gone is rewritten without
them, and `context.choices` is cleared; with no choice nor hold standing and
none dropped that held the merge, there is no `gate_reasons.merge`. The codeHost port gives for it: `comment` returns the comment's link, `issue_comments` carry their `id` and `url`,
`edit_comment(project, id, body)` rewrites one. A `rework` never takes this comment for the director's words. Without a
choice it writes no comment; a comment that cannot be written stops the run, `action.error`), `mark_verdict` (sets on the issue the label `verdict:<verdict>` of the last report, instead of any other
`verdict:*`; a verdict absent or outside `pursue`, `reshape`, `not yet`, `drop`, `director decides` raises an error:
the run escalates `action.error`), `mark_outcome` (the same for the label `outcome:<outcome>`; the `outcome` of the report is `confirmed`, `refuted` or `inconclusive`), `comment_source` (posts on the source of the Spike, `source` key of its block, `Spiked in #<spike>: <outcome> — <link to the branch>`, only once, without touching its labels or status; without a source, `skipped`; a source that is not an issue number raises an error: `action.error`), `close_issue` (closes the run's issue; replayed, no effect; without an issue, `skipped`), `cleanup` (removes the worktree, uncommitted files included; one already gone is not an error, and the local branch stays; one outside `~/.runwright/worktrees/` is never removed, whatever it holds: `ok`, with `kept` and the `reason` in the data; the same for one another live run uses; `red`, without removing it, if it holds commits on no remote and its
HEAD is not the last pushed one, noted in the repo's location, `pushed`: only the owner pushes them or
abandons them). A project adds an action as a command: config
`[actions.<name>] command = "..."` (exit code 0 → `ok`, else `red`).

**Branch names** (`runwright/branches.py`): `<prefix>/<issue>-<slug>`, the slug taken from the issue title (ASCII,
lowercase, 40 characters at most). The prefix of a building comes from the `[branches]` table, one prefix per issue type,
in layers like `[trust]` and merged key by key: `Feature` → `feat`, `Bug` → `fix`, `Task` → `chore`, `Spike` →
`spike`, `Opportunity`, `Idea` and `Need` → `shape`; `"*"` (`chore`) for an issue without a type or of an absent type. A
shaping (`family: shaping`, and `runwright workspace`) is always `shape/`. A branch already created keeps its name. A
prefix is made of letters, digits, `.`, `_`, `-` and inner `/`, and stays a git ref name (no `..`, no `/` or `.`
at the edges, no leading `-`): otherwise `worktree` escalates before creating anything, and `doctor` returns a failing
`branches` check with the key, the value and the layer.

**A GitHub rate limit is transient**: the adapter raises `RateLimited` (`until`, epoch), never `GitHubError`
(§13, codeHost port). `actions.registry(config)` wraps each action in a policy, `_patient`, in the run's process only
(`runwright publish`, which an agent waits on, plays `plain_registry(config)`: the limit fails there at once, with the
time it ends): when the end of the limit falls within `[github] rate_limit_wait_seconds` (900 by default: a run is never
deaf to its mailbox for more than fifteen minutes), the action journals `rate_limited` (`{action, until}`), sleeps until
`until` then replays once (GitHub refuses before acting, and the actions are replayable). A farther limit, or one that
comes back, goes through as is: the run escalates `action.error`, whose message says at what time to `retry`.

A role (config `[roles.<name>]`): `skill`, `cli` (`claude` by default), `model`, `results` (allowed list),
`writes` (scope, text for the prompt). `roles.prompt(role, state, node, instruction) -> str` says: the skill to
load, the item (issue/request), the node, what to read, the instruction, the
useful reports, and **how to report**:
`runwright report --result <r> --summary "..." [--data-file f.json]`, `runwright ask --to <role|owner> "question"`.
One `ask` waits at most 9 minutes (`cli.ASK_WAIT_SECONDS`, under the 10 minutes a worker's shell tool allows a command),
then says the question is pending; the same command run again waits for the same question (§7.2).

**The core and the method of a role** (`runwright/instructions.py`, ADR 0002). The **core** is the skill,
`skills/<skill>/SKILL.md`: what another node or the engine reads; no layer replaces it. The **method**,
`skills/<skill>/method.md`, is its way of working. The layers above the plugin, the machine
(`~/.runwright/roles/`) then the project (`<project>/.runwright/roles/`), hold files named after the **role**:
`<role>.override.md` replaces the method, `<role>.extend.md` adds to it, and `<role>.md` is read as an addition.
`role_files(role, skill, project_dir)` returns, in reading order: the core; a single method (the project's override,
else the machine's, else the plugin's; a skill without `method.md` has no plugin method);
then the additions, from machine to project, `<role>.md` before `<role>.extend.md`. Without a layer file, the prompt
only names the plugin method; otherwise it lists each file outside the core and says the precedence: the core, the
charters, the gates and trust always win, then the project, the machine, the plugin.

**The rules and skills a role is named** (`runwright/named.py`, ADR 0002, amendment of 2026-12-26). The config
names, per role, what it reads besides its role files: `[roles.<role>] rules` (files, or folders of markdown files,
subfolders included; a linked subfolder is not entered) and `skills` (a name, looked up in the folders of
`[skills] paths` in their order, or the path of a folder holding a `SKILL.md`). `~` is the home folder; a relative path
counts from the project's folder. The files live anywhere and say nothing of Runwright: a rule's id is its file name
without `.md`, and its text is written in the prompt as it is. The layers merge as for any setting: a list the project
gives replaces the machine's for that role and that key. `named.of(role, project_dir)` returns the skills, the rules
and the problems (`(finding, remedy)`: an entry not found, a folder without a rule, two files or two skills of one
name, of which the first named is read). `named.section` is what the turn is told, after its role files: the skills to
load before starting, each with its name and the path of its `SKILL.md` (a tool that has no skill of that name reads
the file), then each rule under `### Rule <id>`. The first line of a prompt names the role's own skill the same way,
`Load the skill /runwright:<skill> (<path>) and play the role <role>.`, so nothing relies on one agent tool.
The agents have the same keys: `[agents.captain]`, machine then project, and `[agents.first-mate]`, read from the
machine's config alone (it serves every project: a project's file never names anything for it, and a relative path is
a problem); both read them through `runwright instructions`.
An entry of either key may instead come from a Claude Code plugin (ADR 0013): `<plugin>:<what>`, or
`<plugin>@<marketplace>:<what>` when two installed plugins have one name. Any other entry is a path or a name as above,
so a relative path whose first folder holds a `:` is written `./<path>`. For a rule, `<what>` is a file or a folder
strictly inside the plugin's folder; for a skill, its name, read at `skills/<what>/SKILL.md`, and the turn is given
`<plugin>:<what>`. Such an entry waits for no project. The folder is the `installPath` of the plugin's `user` entry in
`<CLAUDE_CONFIG_DIR or ~/.claude>/plugins/installed_plugins.json` (version 2), read at each resolution and never cached
(`runwright/installed_plugins.py`), so the run after an upgrade reads the new version. Five cases give a problem and
nothing from the entry: the plugin is not installed (an absent list included), is installed for a project only, shares
its name with another, the list cannot be read, or the entry is not found in the plugin. `runwright doctor` warns of each problem (`rules and
skills`; a project says only what the machine did not already say, and a relative path of the machine's config is
checked with each project). A launch never refuses for one: `run_started` carries `unread`, one line per problem of
the run's roles, only when there is one, and `runwright launch` and `runwright next` print it from there.

**Runwright ships bare** (#281). The plugin holds no rule, value file or meditation about how software is built, and
no fixed list of sets: a `philosophy/` folder of a layer and `[philosophy] sets` are no longer read, and
`runwright doctor` says so when one is left (`philosophy`: no line when there is nothing to say). What the roles need
to work together is in their cores: the five values (*Values*), the numbering and the tag of the criteria (product,
developer), the preview's mechanics (*The preview*, product) and « nobody compares to the pixel » (developer,
reviewer).

## 6. Addresses and routing (`runwright/routing.py`)

Addresses: `run:<id>`, `first-mate`, `captain:<project>:<mission issue>`, `director` (the first-mate carries it).
`owner_of(store, code_host, project, issue, mission_id=None) -> str`: the captain of the active mission holding the issue, else
`first-mate`. A run without an issue (a shaping) goes to the captain if it is attached to the active mission (`mission_id`): that is the case
when the captain launched it (`runwright launch`), and its orders (allowed workflows, budget) then apply.
`address_for_fact(store, code_host, fact) -> str`: subject → issue → live run of the issue (`store.live_run_for_issue`) → else
`owner_of`; a machine or project fact → `first-mate`. A mailbox is its address: nothing opens it (§7.2).

## 7. The database (`adapters/sqlite_store.py`, file `~/.runwright/runwright.db`, env `RUNWRIGHT_DB` to change it; `SqliteStore(path).close()` closes the connection)

```sql
runs(id TEXT PRIMARY KEY, workflow TEXT, family TEXT, project TEXT, issue INTEGER, request TEXT,
     mission TEXT, owner TEXT, mode TEXT, node TEXT, status TEXT, state_json TEXT,   -- mode: the trust level
     pid INTEGER, terminal TEXT, started_at TEXT, updated_at TEXT,   -- terminal: the handle of its session, `tmux:<8 hex>`
     title TEXT)   -- the issue title read at launch (`context["title"]`); NULL for a request or an older run
events(id INTEGER PRIMARY KEY AUTOINCREMENT, run_id TEXT, at TEXT, kind TEXT, node TEXT, data_json TEXT)
messages(id TEXT PRIMARY KEY, run_id TEXT, at TEXT)          -- the messages already applied (deduplication)
missions(id TEXT PRIMARY KEY, project TEXT, milestone TEXT, captain TEXT, status TEXT, orders_json TEXT,
         budget_usd REAL, spent_usd REAL, report TEXT, started_at TEXT, updated_at TEXT,
         issues_json TEXT,   -- the items: [{number, title, state, blocked_by}]; NULL reads []
         issue INTEGER, title TEXT)   -- migration 6 (ADR 0008): the Mission issue and its title; `milestone` only for a legacy mission
costs(id INTEGER PRIMARY KEY AUTOINCREMENT, source TEXT, run_id TEXT, agent TEXT, unit TEXT, node TEXT, role TEXT,
      model TEXT, day TEXT, tokens_in INTEGER, tokens_out INTEGER, cache_read INTEGER, cache_write INTEGER,
      usd REAL, responses INTEGER, at TEXT)   -- one row per log (source), attribution, model and day
cost_sessions(path TEXT PRIMARY KEY, owner TEXT, mtime REAL)  -- each log seen: its owner, its instant
instruction_texts(hash TEXT PRIMARY KEY, content TEXT)  -- migration 5: each version of an instruction file, once
sleeps(id INTEGER PRIMARY KEY AUTOINCREMENT, started_at TEXT, ended_at TEXT)  -- migration 7: each sleep of the machine
agents(name TEXT PRIMARY KEY, terminal TEXT, status TEXT, model TEXT, updated_at TEXT)  -- first-mate, captains, monitor, dashboard; terminal: the handle of its session
schema_version(version INTEGER)
```

Event kinds: `run_started`, `node_started`, `node_result`, `worker_started`, `worker_report`, `question`,
`answer`, `action_done`, `gate`, `escalation`, `remedy`, `fact`, `decided_alone`, `rate_limited` (`{action, until}`, §5), `run_finished`, `dock` (the
transitions of the dock, §8.4, on the `machine` journal: `{state, by, park_gated, parked}`). A `worker_report` carries
`result`, `summary`, `repo` and, flat with them, the `data` of the report as is, for any role (the first
three win): the `rules_broken` of a reviewer's rejection is read there. An `answer` of a role carries its report's
`data` the same way, beside `answer` and `by`. The `choices` of either are a list of `{"question", "choice", "reason",
"refused", "spec", "irreversible"?, "effect"?, "by"}`, checked and signed by `runwright report` before it sends them
(`effect`, what is lost, sent or broken, is required with `irreversible`; `by`: `product`, `architect`, `director`, or
`first-mate` / `captain` when one of them answered for the director; a role the journal knows by its `worker_started`
cannot sign for another). `holds`, a loss a role found without choosing anything, is a list of `{"irreversible",
"effect", "by"}`, all three required, `by`: `reviewer` or `diagnoser`, under the same signature check. The dashboard only reads these
tables and, outside the database, two files next to it or in `~/.runwright/` (the quota, §7.1, and the dock); the
lane config is given to it by its caller (§8.5).

`missions.issues_json` (the `issues` field of the mission dict, the Mission issue's sub-issues in GitHub's order, `state`: `open` or `closed`) is
noted by `mission start` (a GitHub failure on this read refuses nothing: the list stays empty), by `mission
reload` and by the monitor probe `probe_missions` (each active mission that has a Mission issue, at most every `[monitor] mission_interval_seconds`,
300 by default; the query only reads `number`, `title`, `state`, `url` and the blockers; the mission is only
saved again if the list changed, no fact is sent; a GitHub error keeps the list). The dashboard draws from it
the programme of a mission: drafts, then sub-issues, then issues of building runs still absent.

`sleeps` (migration 7) is written by the monitor: at each round, the machine slept for the time the wall clock counted
since the previous round and `time.monotonic` did not; from 10 s up (below, an adjustment of the wall clock), it records
`[now - asleep, now]` (eventStore port: `record_sleep`, `sleeps`). A sleep while the monitor is stopped is not recorded,
and its position is only as exact as one round. No duration counts a sleep: the dashboard leaves out of each one the
part of the sleeps that falls in it (`dashboard/asleep.py`).

`runs.title` (migration 4) is written by `save_run` from `context["title"]`, which `launch` sets with the issue title
it already reads; the dashboard never reads GitHub. `runwright dashboard` opens the database once with `SqliteStore`
(which migrates it) before serving it in `mode=ro`.

**The instruction fingerprint** (`runwright/instructions.py`, ADR 0002): the `run_started` of a launched run or of an interactive shaping carries
`instructions = {hash, files: [{path, hash}]}`. `path` is `<layer>:<path in the layer>`, never an absolute
path: `plugin:skills/<skill>/SKILL.md` and `plugin:skills/<skill>/method.md` (the core and the method of each role),
`machine:roles/<file>`, `project:roles/<file>` (the overrides and the additions the prompt cites), `named:<role>/skills/<name>/SKILL.md` and `named:<role>/rules/<id>.md` (what the config names for each role,
§5: the role is part of the name, so a file two roles name is listed twice with one hash; an agent's are not in a
run's fingerprint), `project:AGENTS.md` (the home repo) and
`project:repos/<name>/AGENTS.md` (the others); an absent file is not there, nor a masked one (the method an
override replaces, the override a stronger layer replaces). `hash` is the sha256 of the content, that
of the set covers the sorted (`path`, `hash`) pairs. `instruction_texts` keeps each text under its hash
(eventStore port: `keep_instruction_text`, `instruction_text`).

`run_resumed` carries `{status, from: "parked"|"failed"}`; `run_abandoned` carries `{by, removed: [paths]}`.

### 7.1 Costs

The monitor measures them (probe `probe_costs`, `[costs] transcripts`) in the Claude Code logs; the engine does not
touch them. Each log written since the first run is filed once by its first prompt:
`run:<id>` (a worker: `--run <id> --unit <key>`, `play the role <role>`), an agent address (`first-mate`,
`captain:...`: steering, empty `run_id`), `shaping` (a `/runwright:shape` session: each run opened by
`runwright workspace` has its slice there, from the previous `publish` to its own) or empty (foreign, never read
again). A log whose write instant changes is priced again: its rows are replaced as a block (`replace_costs`). The
subagents of a session count with it. The dollar is an equivalent at the API rate (`pricing.PRICES`); a model without
a price keeps its tokens and an empty `usd`. Once a version of Runwright knows its price, the monitor's next round
reads again, once, the logs that hold such a row (`unpriced_costs`); a log deleted since keeps its row as it is.
`runwright doctor` names the models used in the last 7 days without a known price.

The budget of a mission (`budget_usd` of its orders): the probe `probe_budgets` keeps `spent_usd` (its runs and its
captain, `mission_spent`) and sends the captain `mission.budget_warning` at 80 %, then `mission.budget_spent`, once
each; a spent budget makes `runwright launch` refuse any new run of the mission.

The Claude quota is not a cost: global to the account, it is attributed to no run. `runwright statusline` notes it, the
dashboard makes a gauge of it (stale beyond 45 minutes without a runwright session).

### 7.2 The mail (`adapters/sqlite_mail.py`, file `~/.runwright/mail.db`)

The mail between the runs, their workers, the first-mate and the captains has its own file and its own schema
(ADR 0010): `PRAGMA user_version` holds the schema version, WAL mode lets several processes read and write.

```sql
messages(seq INTEGER PRIMARY KEY AUTOINCREMENT, id TEXT UNIQUE, recipient TEXT, sender TEXT, kind TEXT, body_json TEXT,
         at TEXT, acked_at TEXT)            -- seq: the order of arrival; acked_at NULL: unread
questions(ask_id TEXT PRIMARY KEY, run TEXT, unit TEXT, addressee TEXT, question TEXT, asked_at TEXT,
          answer TEXT, answered_at TEXT,    -- NULL: no answer yet
          delivered_at TEXT)                -- NULL: open, no `ask` returned its answer yet
-- partial indexes: the unread messages of an address; one open question per (run, unit, addressee, question)
```

- **Address**: a mailbox is its address (§6). It needs no opening, exists as soon as someone writes to it, and whoever
  reads for that address reads it, from any terminal. `close_box` deletes its mail.
- **Order**: `check` returns the messages not yet acknowledged, in the order they were written, without consuming them;
  `ack` stamps one message, which never comes back. Acknowledged rows are kept, nothing prunes them.
- **Polling**: a reader that waits reads again every second, until a message or its deadline (`timeout=0`: none).
- **Question**: `ask` files the question and its message to the run together, then waits for the answer `answer`
  writes on it (the first one stays), returns it and closes the question. While it is open, the same question asked
  again by the same unit joins it instead of filing a second one; the run gets its message again, under the first
  `ask_id`, only if it read the last one and the question has no answer yet: it may have dropped it (a park and a
  resume, a `reask`). An answer withdraws the question still unread. Once delivered, the same words are a new question.
- One connection per call (the dashboard writes from several threads). A read never creates the file: without it, the
  mail is empty.

## 8. The CLI (`bin/runwright` → `runwright/cli.py`)

| Command | Who | Does |
|---|---|---|
| `runwright launch <workflow> --project <p> [--issue N [M ...] \| --request "..."] [--trust t] [--gate g=p ...] [--caller c]` | first-mate, captain | several issues only for an `issue_or_request` workflow (the run's issue is the first); checks the capacity of the workflow's family (§8.5) and the owner, freezes trust and gates (§4.1), creates the run, opens it (`runwright run <id>`) in a tmux window of its project's session, on Runwright's own tmux server; refuses in English with the reason, among others without a free lane (`<project> has no free <family> lane: … is N (<layer>)`, `the machine has no free <family> lane: …`), when the lane config is in error (`machine_lanes` outside the machine, `lanes` above it), when an agent tool of the roles does not trust a repository of the project yet (`runwright trust`, naming it; what cannot be read refuses nothing), and when the last run of the issue is parked and can be resumed. Refused to the session of a worker (`RUNWRIGHT_WORKER` set), whatever `--caller` says, before anything is created: a role inside a run never launches nor resumes a run. |
| `runwright file-issue (--runwright \| --project <p>) --type Bug\|Task\|Feature\|Opportunity\|Idea\|Need\|Spike --title t [--body t \| --body-file f] [--status proposed\|ready\|none] [--size tiny\|small\|medium\|large] [--milestone m] [--label l ...] [--trust t]` | first-mate, captain, product, director | files an ordinary issue (`--milestone` is a release, never a mission: the captain then runs `mission add`): the text as is then `## Context` (a text already ending with a `## Context` section gets its lines there, no second heading), label `filed-by:<caller>`, `proposed` by default, no status for an Idea or a Need, the `--label`s given at creation (an unknown one files nothing), no signature nor deduplication (`runwright/filing.py`) |
| `runwright file-issue (--runwright \| --project <p>) --type Bug\|Task --title t --observation-file f --recommendation-file f [--run r] [--signature s] [--trust t] [--repos ...]` | first-mate, captain | files a defect (§8.2) |
| `runwright feedback --kind defect\|idea\|question --title t --seen-file f --expected-file f [--reproduce-file f] [--run r] [--confirm <code>]` | first-mate, captain, director | shows the exact public text and its code; with `--confirm <code>`, sends that text to `[defects] home` (§8.2.1) |
| `runwright rework --project <p> --issue N [--anyway] [--caller c]` | director, first-mate, captain | sets the status `rework` on the issue (the monitor relaunches its last workflow, the command launches nothing); refuses while a live `spike` names it as `source` (`rework.running_spikes`), one line per spike, unless `--anyway` |
| `runwright migrate-fields --project <p> [--status-from "Runwright status"] [--mode-from Mode]` | director | copies the old fields and `size`/`trust`/`mode` of the block into the `[fields]` fields (`review` → `to-approve`, S/M/L → small/medium/large), open and closed issues, without overwriting, then lightens the block; only when docked and without a live run, and refused if a field renamed in `[fields]` does not exist |
| `runwright run <id>` | the run's terminal | plays the run to its end; on a `failed` run, first puts it back on its last state (the node where it was, without replaying the past nodes) and sends its escalation again if it was at a gate; before it plays, stops each worker the journal says it started and its state no longer awaits (its process died before noting it): the one it awaits is kept, no second one starts beside it |
| `runwright resume <id> [--instruction t]` | first-mate, captain | resumes a `parked` or `failed` run on its node (`runwright run <id>`) in a new tmux window of its project's session, once that of its former attempt is closed: same id, worktrees, branches and PR; refused when docked, during an upgrade, on an abandoned run, one whose node is no longer in its workflow or parked by a `park` transition of it, on a repository an agent tool does not trust (as `launch`), when the issue already has a live run or without a free lane. A slot taken in the meantime is replaced; a `park` gate is tightened to `ask`; `--instruction` (preceded, for a parked run, by the resume instruction) goes to the worker of the resumed node. Refused to the session of a worker (`RUNWRIGHT_WORKER` set), whatever `--caller` says, before anything is created: a role inside a run never launches nor resumes a run. |
| `runwright abandon <id> [--caller c]` | director, first-mate, captain | gives up on a `parked` or `failed` run, or an open interactive shaping: stops every worker the run started (one that does not stop is named), then removes the worktrees of its repos (one already gone is not an error; one outside `~/.runwright/worktrees/`, or that another run neither done nor abandoned uses, is kept, and the report says why), closes its window, sets `context.abandoned` (`by`, `at`; a `running` shaping becomes `parked`, otherwise the status does not change; `publish` refuses an abandoned run); the kept branches are named; the remote branch and the PR stay, the open PRs are named |
| `runwright setup` | director (via `/runwright:setup`) | creates `~/.runwright/`, writes `~/.runwright/config.toml` if missing, every setting commented out (never rewritten), prints `roles: bare (…)` after it when no role of that file names a rule or a skill (the skill then offers the example harness), installs the launcher (`~/.local/bin/runwright`), opens the first-mate, the monitor and the dashboard in `~/.runwright/`, three windows of the tmux session `machine` (unless they are alive; they belong to the machine, not to a project) and registers them in the database; once that report is printed, the bridge opens (as `runwright bridge --open`). `[bridge] terminal`, the application it opens in, is asked once, when the machine's file does not give it: `--terminal <name>` writes it, else a question in a terminal, else (the skill) a line that lists the applications to choose from, and nothing opens; safe to run again |
| `runwright attach [<project>]` | director | shows on their terminal the windows of the project's agents (its runs, their workers, its captain), without argument those of the machine (`machine`: first-mate, monitor, dashboard); leaving, or closing the terminal, stops nothing; refused outside a terminal, and when no such session is open, naming those that are |
| `runwright bridge` | director | shows on their terminal every open session: on the left the list by project (the machine's first), on the right the one shown, first the first-mate. Each line starts with the mark of its agent tool (`✻` Claude Code, `◆` Codex, `▪` no agent) and an agent's model follows, dimmed; the session shown is outlined in the list and named in a header above it. A click, or F12 then the arrows and Enter, shows a session's own agent pane and gives it the keyboard; the list follows the sessions within a second, and the first-mate comes back when the one shown closes. A window whose agent ended, or whose agent's pane the director closed beside another, stays listed until it is closed; a window the director opened by hand is not listed. Closing it (`q`, or the terminal) stops nothing; opening it again shows the same view. A question or a menu tmux had open in the session left is dropped, never answered. Opening it again also brings back a pane that ended. Refused outside a terminal, in one of less than 77 columns, inside a session of the factory, when nothing is open, and with `RUNWRIGHT_FAKE` |
| `runwright bridge --open` | director, first-mate, `setup`, `upgrade` | opens `~/.local/bin/runwright bridge` in a new window of `[bridge] terminal` (machine only; empty, the system's own), on the first-mate; the command goes through the director's own shell, which gives it their `PATH`. Nothing opens, and the line says what to type, without a screen (over SSH: `SSH_CONNECTION`, `SSH_CLIENT` or `SSH_TTY` set; elsewhere than on a Mac; when `launchctl print gui/<uid>` does not show the session `Aqua`: nobody is logged in on the screen under this user), for an application it does not know or that is not installed, or when the application fails or does not answer within 30 seconds (exit code 1: macOS may be asking to allow its control). A bridge shown in a terminal is not opened twice; one nobody looks at is closed first. It can be run from inside a session of the factory, unlike `runwright bridge`: the window receives nothing of the session's identity. A tmux pane keeps the SSH variables it was started with: one started over SSH opens nothing, even seen later on the Mac; one started on the Mac opens the window on the Mac's screen, even seen over SSH, but not a window of tmux created after its session was last attached over SSH |
| `runwright sidebar <pane>` | the bridge | the list, in the bridge's left pane; `<pane>` is its right one |
| `runwright trust [--project <p>]` | director, `/runwright:init-project`, `/runwright:setup` | on each repo of the project (default: the current folder's), opens each agent tool of its roles alone in a session of the project where it does not trust the repo yet, says to answer its question through `runwright attach`, waits at most 10 minutes each, closes the session and says the outcome; Runwright never writes the trust. A tool whose trust cannot be read is waited for until the director leaves it |
| `runwright upgrade [--restart-sessions]` | director (via `/runwright:upgrade`), never an agent | moves the machine to the version of the plugin being run (§8.1) |
| `runwright dock [--park-gated] [--caller c]` | director, first-mate (never a captain) | docks the machine (§8.4) |
| `runwright sail [--caller c]` | director, first-mate (never a captain) | puts it back to sea and relaunches the runs parked by the dock (§8.4) |
| `runwright doctor [--project <alias\|owner/repo>]` | all | read-only: the machine (tools: git, python3, gh, claude and tmux, 3.8 at least, `gh auth`, launcher, version, the terminal application of the bridge (`failing` when Runwright cannot open it), its workflows when `~/.runwright/workflows/` exists, terminals, mailboxes read without acknowledging, captains, the models used in the last 7 days without a known price (a warning, §7.1)) and each registered project (registry, config, its own workflows, repos, the trust of each agent tool on each repo (`failing` when untrusted, `ok` when it cannot be read), queue fields, issue types (a warning naming each type of `filing.TYPES` the repo lacks), lanes (§8.5), `[branches]` table (§5), CI secrets), and, for the machine as for each project, the role files (suffixes, duplicates, redefined core sections: the structure, never the prose), the rules and skills the config names and cannot read (§5, `rules and skills`) and what is left of a philosophy (§5: a `philosophy/` folder, a `[philosophy]` table, no longer read), one `ok`/`warning`/`failing` line per check; code 1 if there is a `failing`; `setup` and `upgrade` print it at their end without changing their code (`runwright/doctor.py`). Without `--project` (and at the end of `setup` and `upgrade`), the checks are noted in `~/.runwright/doctor.json` (`{captured_at, checks:[{status, scope, name, detail, fix}]}`, `runwright/doctor_report.py`): the runwright folder is never created for it |
| `runwright report ...`, `runwright ask ...` | a worker | sends its report / its question to its run |
| `runwright remedy <run> <remedy> [--node n] [--instruction t] [--role r] [--answer a] [--decided-alone] [--caller c]` | first-mate, captain | sends a remedy |
| `runwright check [--as <address>]` | first-mate, captain | reads and acknowledges its mailbox (`first-mate` or `captain:<project>:<mission issue>`) |
| `runwright status [--project p]` | all | the dock state (`Machine: ...`), live runs, open escalations, parked runs that `resume` would accept (`Parked runs:`, judged with the config of their project), active missions |
| `runwright journal <run> [--node n] [--kind k] [--last N] [--full]` | all | read-only: the events of a run (or of a journal like `defects:<project>`), one line each; `--full` adds their whole data (`runwright/journal.py`) |
| `runwright mission add --project p --issue N [M ...] [--from-milestone m]` | first-mate, captain | makes each issue `M` (and each open issue of milestone `m`, to migrate a legacy mission) a sub-issue of Mission issue `N` (codeHost `add_sub_issue`, never replacing another parent); prints `added #M` or `#M: <error>` per issue and exits 1 if one failed; refuses an issue `N` that is missing or not a Mission; on an active mission it notes the items again |
| `runwright mission start\|report\|close\|reload --project p --issue N` | first-mate, captain | a mission is a Mission issue (ADR 0008; id `<project>#<n>`, orders in a ```` ```toml # runwright ```` block of its body; `start` refuses an issue that is missing, closed, of another type, or without a valid block with an `objective`); `reload` reads the orders again into the active mission (status, spend and report kept) and sends `mission.orders_reloaded` (`mission`, `changed`, `by`) to its captain, unless nothing changed or the captain is the caller; the live runs keep what they froze. `report` and `close` without `--issue` take the project's active mission: this is how a legacy (milestone) mission, stored without `issue`, is closed. `doctor` warns about it (`mission <id>: is a milestone mission`, with the path: Mission issue, `mission add --from-milestone`, `close`, `start`), the monitor does not read it and `upgrade --restart-sessions` does not restart its captain The orders may carry `charter = ["..."]`, lines added to the mission's `[charters.captain] never` (the orders' `[config]` included), never in its place |
| `runwright tell <address> "<text>" [--as <sender>]` | director, first-mate, captain | drops a free note (fact `note`, `detail.text`) in the mailbox of the `first-mate` or of a registered `running` `captain:<project>:<mission issue>`; refuses any other recipient and an empty text |
| `runwright monitor` | the monitor's terminal | the loop |
| `runwright statusline` | Claude Code (`--settings` of the first-mate and the captains) | notes the Claude quota in `~/.runwright/capacity/claude.json`, chains the user's statusline; never raises |
| `runwright dashboard [--port 7800]` | director | the page; it gives the server the lanes (`lanes` provider, `capacity.view`, §8.5), the registry aliases (`aliases`) and, mission by mission, what its captain never does (`charter`, `config.captain_never`, ADR 0003); the Shipyard (menu between Missions and Costs, tabs Workflows, Building blocks and Commands) reads the workflow files, the building blocks and the director's commands through the `shipyard` provider (`shipyard.workflows`, `shipyard.workflow`, `shipyard.blocks`, `commands.view`), without playing them nor calling GitHub; its editor (*New workflow*, *Duplicate*, *Edit*) validates the text while typing (`shipyard.check`) and saves it (`shipyard.save`, wired by `cli._shipyard_save`) in the machine or project layer, never committing |
| `runwright config --effective [--project p] [--issue N]` | all | read-only: each effective value, its layer (plugin, machine, project, mission, derived) and the covered values; with `--issue` (and `--project`), the workflow, trust and gates a launch would resolve and why, or what the live run froze (`runwright/effective.py`) |
| `runwright config --complete [--machine] [--project p]` | director, `/runwright:init-project` | adds to the project's `.runwright/config.toml` (with `--machine`, to `~/.runwright/config.toml`, created if missing) each setting of `config/default.toml` it lacks, as a comment, with its default and explanation, or, for a role's `rules` and `skills`, with the value `config/example.toml` gives (the example harness attached to each role: uncommenting the role's header and the two lines is enough, and nothing is read meanwhile) (a setting whose key is already commented in its table, whatever its value, is not missing). A setting goes into its table when the file has it: an active table first, else under its commented header, after its last commented setting; a table the file lacks is added at the end; no existing line or value changes, safe to run again. A project receives everything but the machine-only settings (`config_file.MACHINE_ONLY`) (`runwright/config_file.py`) |
| `runwright config --attach-example` | director (via `/runwright:setup`, on a yes) | writes the machine's file only, with no database: for each role of `config/example.toml`, makes its `rules` and `skills` active (the active line replaced, else the commented line that gives the example's value uncommented, else a new line under the role's header), all the roles or nothing. Refused, the file unchanged: with `--project`, `--issue` or `--machine`; an unreadable file; a role that already names a rule or a skill; a rule or a skill of the example that cannot be read; a form with no place for a line; a read-only file (`runwright/config_file.py`) |
| `runwright instructions --role <role\|first-mate\|captain> [--project <alias\|owner/repo>]` | all | read-only: what a turn of this role reads, resolved as in its prompt (§5): the skill of its core, the method, the layer files and the precedence, then the skills and the rules its config names, then the Specs line, or why shaping stops (§12). The project layer only exists if the folder holds `.runwright/config.toml` (that of `--project`, else the current one) and that `.runwright/` is not the machine's; an unknown role is refused. The first-mate (the project of the message it handles, none otherwise), the captain and `/runwright:shape` run it (`runwright/instructions.py`) |
| `runwright drafts --repo <owner/name> --drafts <file>` | the shape light skill (§14) | read-only, without database, port or GitHub: the file is a JSON of drafts or the description of a specs pull request (its ```` ```json # runwright-drafts ```` block); prints a JSON object, `{"runwright", "issues": [{key, title, body, type, milestone, blocked_by, status, size}]}`, the issues in dependency order, `status` and `size` as `{field, value}` (`[fields]`, and `[queue] proposed`, never `publish_as`); without `.runwright/config.toml` in the current folder, `runwright` is false and `type`, `milestone`, `status`, `size` are null (`runwright/drafts.py`) |
| `runwright workflows` | all | lists and validates the workflows of each layer (§2), one per file, with its layer (`[machine, overrides plugin]`, `[plugin, overridden by machine]`); an invalid file says `INVALID`, its path and its line, code 1; the machine's are validated with the machine config |

An escalation whose send fails (the owner could not be read on GitHub, the mail could not be written) does not kill the
run: it stays `escalated` and the `escalation` event carries `undelivered: true` and `error`. At each round, the monitor redelivers
the escalation of `escalated` runs as soon as the send passes, only once, and journals `escalation_delivered`
(`runwright/escalations.py`). If the owner could not be read (GitHub), the event carries `to: null`: the redelivery
resolves it again from the saved run.

**The monitor has two cadences** (`runwright/monitor.py`). Each round (`[monitor] interval_seconds`, 30 s): wake the
agents that have unread mail, redeliver the escalations and the `run.done`, notice the dead runs, and the probes
`probe_dock`, `probe_costs`, `probe_budgets`. A GitHub round, every `[monitor] github_interval_seconds` (120 s, and at
the first round): the PR and CI of a waiting run, the merge decision, the queue status of the issue, and the probes of
`GITHUB_PROBES` (`probe_issues`, `probe_unblocked`, `probe_missions`, `probe_defects`, `probe_doctor`: the doctor
replayed when `doctor.json` is `[monitor] doctor_interval_seconds` old, 600 s); the
loop (`main`) decides, `tick(..., github=True)` plays. The `ci.*`, `pr.*`, `approved` facts and the reviews therefore
arrive at most 120 s late. **Back-off**: while `codeHost.rate_limited_until()` returns an instant, a GitHub round
does not happen (one line `GitHub is rate limited until HH:MM:SS UTC: GitHub checks paused`), the rest of the round
runs; each round gets a new `RoundCache`, which makes the code host reads only once (§13). An agent that cannot be typed to
(its session is starting, waits on its CLI's trust question, or tmux does not answer) is said and tried again at the next
round: its question is the director's to answer (`runwright attach`).

**The snapshot of the waiting issues** (ADR 0007): `probe_issues` notes in `~/.runwright/waiting.json`
`{"captured_at", "waiting": [{project, issue, title, url, workflow, family, trust, blockers}]}` the `ready` issues without a
live run, blocked or not, `blockers` being the open issues that block each, `{issue, title, not_ready}`
(`building.waiting_rows`; `not_ready`: only the director can move it), registry projects in its order then the others,
within a project in blocking order (`blocking_order.py`), with the lists already read for `issue.triggered`. `trust` is the level the run is expected to start with, `{level, source}`, `source` being
`issue`, `mission`, `default` or `run` (a parked run that resumes keeps its own); `null` when that level does not exist. It writes it when docked too. An unreadable project or a rate limit: the last snapshot stays.


### 8.1 The launcher and the upgrade

The CLI and the skills have a single source: the plugin Claude Code installs (`/plugin install|update`), copied per
version into `<CLAUDE_CONFIG_DIR or ~/.claude>/plugins/cache/<marketplace>/runwright/<X.Y.Z>/`. The **launcher**
(`bin/runwright-launcher`, copied to `~/.local/bin/runwright` by `setup` and `upgrade`) keeps the folders whose name
is an `X.Y.Z` version, takes the highest (numeric order) and `execv`s its `bin/runwright`; no plugin →
code 1 and the install command. It never depends on the marketplace name. Its second line, `# runwright-launcher`,
is its marker: `install_launcher` only replaces a symbolic link or a file carrying it, otherwise it touches
nothing and says so; it warns if `~/.local/bin` is not in the `PATH`.

`runwright upgrade` (`runwright/upgrade.py`), in this order; before the guards pass, only the dock of point 2 is set:

1. refusal if `RUNWRIGHT_CALLER` is set (an agent would cut the branch it sits on);
2. if there is a live run (`running`, `waiting`, `escalated`) played by an engine (an interactive shaping does not count): the machine docks (`runwright dock`, §8.4; an
   already set `--park-gated` is kept) then refusal, with their ids and when to run it again, without `--force`: the launcher resolves the
   version at each call, a worker launched before the upgrade would report to code newer than that of its run;
3. lock `~/.runwright/upgrade.lock` (`launch` and `resume` refuse while it exists), removed even on error;
4. version: that of the code being run (the plugin's `.claude-plugin/plugin.json`), the previous one in `~/.runwright/version`
   (absent = unknown), written at the end; identical → `already on X`, launcher refreshed, configs completed and bridge reopened, nothing else;
5. reinstalls the launcher, then completes (`config_file.add_missing`, as comments only) `~/.runwright/config.toml`
   and the `.runwright/config.toml` of each registered project; the report lists the settings added per file, or says in
   one line that there is nothing new. A project without a `path`, with a missing file (never created) or one that
   cannot be completed is named and skipped: the upgrade does not fail;
6. notifies without restarting: fact `runwright.upgraded` to the first-mate and the captains registered `running`,
   `detail` =
   `{from, to, notes, reload: ["skill", "charter"], skills}` (`skills`: the skills folder of the new version);
   the monitor wakes them. With `--restart-sessions`, instead of notifying: closes their terminal (`close_terminal`) and
   opens a new one with the command of the first launch (new session, conversation lost);
7. restarts the dashboard then the monitor in their windows (`restart_in_terminal`: tmux `respawn-pane`); a
   dead or absent terminal is recreated as by `setup`;
8. report, one line per step, then the release notes (the `## X.Y.Z` sections of `release.md` between the two versions);
9. once the lock is lifted, the docked machine sails again (`sail`, §8.4), even if the version did not change;
10. once this report is printed (the application may keep it waiting), the open bridge is closed, whoever looks at it (its list runs the former code), and the bridge opens again as by
   `runwright bridge --open`; one that cannot open is said and does not fail the upgrade.

The Sessions port carries for this `restart_in_terminal(terminal, command)` and `close_terminal(terminal)`.

### 8.2 Defects (`runwright/defects.py`)

The first-mate and the captains never fix a defect themselves: they file it. `runwright file-issue`:

1. **Signature** `<cause>@<workflow>.<node>`: `--signature`, else the last escalation of the run `--run`. For
   `action.error` and `question`, the cause also carries the first six words of the message (the action included, or
   the text of the question, without the leading `<role> asks <to>: `), without digits or paths:
   `action.error:merge-graphql-base-branch-was-modified@build.merge`,
   `question:can-criterion-c-be-rewritten-against@build.code`.
2. **Deduplication** among the issues of the label `runwright:defect` (open and closed, port
   `issues_with_label`) that carry the signature in their block: open → a "seen again" comment; closed →
   reopened (`reopen_issue`) with "Recurred", unless the plugin's release notes cite `#<n>` in a version
   newer than that of the run (`fixed_in`): a comment that advises the upgrade.
3. **Fixed template**, in English: Observation, Recommendation, Context (filed by, plugin version, run, node,
   escalation, last journal events) and the ```` ```toml # runwright ```` block (`signature`, `run`, `trust`,
   `repos`); labels `runwright:defect` and `filed-by:<first-mate|captain>`.
   `--trust` cannot be looser than the project's default level.
4. **Queue**: `[queue] file_as` of the targeted project, `proposed` by default for everything (the director validates);
   a project that trusts its `heal` sets `Bug = "ready"` (Runwright does so in its `.runwright/config.toml`). Beyond
   `[defects] daily_ready` `ready` Bugs filed the same day in the project, the next one arrives `proposed`
   (circuit breaker; journal `defects:<project>`, event `issue_filed`). The `Trust` field is set before the status, here
   as for an ordinary issue; if it cannot be (refusal, or a renamed field that is absent), an issue meant to be `ready`
   stays `proposed`.

`--runwright` files in `[defects] home` (Runwright's repo). The monitor probe `probe_defects` reads again the
signatures of the closed defects of that repo every `[defects] recheck_minutes`; a new escalation carrying
one of them, seen on a version that contains the fix (or whose fix is unknown), sends
`defect.recurred` to the first-mate, once per issue and per run: it files it again, which reopens it.

#### 8.2.1 Feedback (`runwright/feedback.py`)

A **feedback** is what a machine sends to Runwright's repo when its GitHub account cannot write there (an **outside
machine**). It is public, and it enters no queue.

- **Who goes through it**: when the target of `file-issue` is `[defects] home`, named by `--runwright` or by
  `--project`, the command first reads `codeHost.permission(project)` (`read`, `triage`, `write`, `maintain` or
  `admin`). `write` and above files as in §8.2; below, nothing is filed and the refusal names `runwright feedback`. When
  the permission cannot be read, nothing is filed either. `runwright feedback` itself asks for no permission.
- **Format**: title `[feedback] <one sentence>`; body `Kind`, `Seen`, `Expected`, `To reproduce` (when given), `Context`
  (version, then with `--run` the workflow, the node and the cause of the last escalation) and the
  ```` ```toml # runwright ```` block, which holds `signature` only. Never the run's id, its project, its issue, the
  context of its escalation nor its journal. Without Seen or Expected, refused.
- **Private details** (`runwright/private_details.py`): refused, with the place of each one, when the title, a section, a
  value of the context or the signature holds the name of a registered project (alias, `owner/repo` or repo; the names
  of `[defects] home` excepted) or of the run's project, the path of a folder, or an email address.
- **Duplicates**: the open issues of the home (`open_issues`) whose block holds the same signature, whatever their
  labels. One found: the same text is proposed as a comment on it, the lowest number first. A closed one does not count.
- **Preview, then confirmation**: without `--confirm`, the command prints the target, the exact text and a code, the
  fingerprint of both, and sends nothing. `--confirm <code>` builds the text again and sends it only if the code is still
  the same: otherwise (a file edited, a duplicate filed meanwhile) it sends nothing and shows the new preview.
- **Sending**: `create_issue` with no label, type nor field, or `comment`; the command prints the link. Without a
  signature, `--confirm` first reads the open issues of the home: one with the same title and body (line endings and
  outer blanks aside) means it is already filed, so nothing is created and the command gives its link. When they cannot
  be read, nothing is sent. The preview does not look for it.

### 8.3 The release on merge (`tools/release.py`, `bin/release`, `.github/workflows/release.yml`)

A PR never writes the version: it adds `changes/<fix|feat>-<issue>-<slug>.md` (its note, in English). On merge
to `main`, the GitHub workflow `release` runs the tests then `bin/release`: version bumped (minor if there is a
`feat`, else patch), both written in `plugins/runwright/`: `.claude-plugin/plugin.json` and the `## X.Y.Z` section at
the top of `release.md` (Features then Fixes, each note followed by
`(#<issue>)`), fragments removed; the workflow commits `chore: release X.Y.Z`, tags `vX.Y.Z` and publishes the GitHub
release. Without a fragment, nothing. The machines only move at the director's `/runwright:upgrade`.

### 8.4 The dock (`runwright/dock.py`)

The state lives in `~/.runwright/dock.json` (absent: `sailing`): `{"state": "docking"|"docked", "by", "at",
"park_gated",
"parked": [{"run", "owner"}]}`, written as a block. `dock`, `sail` and the monitor's round play one at a time (lock
`~/.runwright/dock.lock`).

- **`dock`**: `docking`. `launch` and `resume` (therefore `next` and the captains) refuse (`docking: upgrade pending
  ...`); the live runs go on, the missions stay active. Run again, it keeps `at` and `by`. A captain can neither
  `dock` nor `sail`. Without `--caller` or `RUNWRIGHT_CALLER`, `dock` and `sail` are the director's (the agents always
  have the variable): the first-mate is told.
- **`--park-gated`**: sends `park` to each run waiting at a gate (`gate.<name>`), now or while docked, and
  marks it in `parked`.
- **`docked`**: the monitor (`probe_dock`) notices it when no run played by an engine is alive any more (an open interactive shaping does not hold the dock).
- **`sail`**: removes the file, relaunches each marked run in the folder of its project (`launch.relaunch_parked`: the
  run replays its gate, which escalates again), through the same path as `resume`, lanes and slot included; a run that
  cannot be is reported, without stopping the others.
- **Dashboard**: a banner (Sailing, Docking, Docked) and the Dock and Set sail buttons, through `POST /api/dock` and
  `POST /api/sail` (local `Host` and `Origin`, JSON body), which play the same code as the CLI.

### 8.5 Capacity per family (`runwright/capacity.py`)

Each family of workflows (`family:` of the YAML: `building`, `shaping`) has its lanes:

```toml
[capacity.building]            # same for [capacity.shaping]
lanes = 2                      # live runs of the family per project
machine_lanes = 10             # all projects together; reserved to the plugin and ~/.runwright/config.toml
```

- Layers: plugin < machine < project < `[config]` of the mission orders. The orders raise (or lower) the `lanes`
  of the project, a single pool for all its runs, never above `machine_lanes`.
- The old flat `[capacity]` (`lanes`, `machine_lanes`) counts as `capacity.building`, layer by layer
  (`config.migrated_capacity`); the files are not rewritten.
- A live run (`running`, `waiting`, `escalated`) holds a lane of its family; the space of a live shaping
  (trust `interactive`) holds none.
- In error: `machine_lanes` in the config of a project or of the orders (refusal of every `launch` and `resume`, of
  `mission start` and `reload`), `lanes` above `machine_lanes`. `doctor` says them `failing`, and warns when
  `lanes` reaches half of `machine_lanes`.
- Dashboard: `make_server(..., lanes=fn)`; `fn()` returns `{machine: {family: n}, projects: {project: {mission,
  building: {lanes, layer}, shaping: {lanes, layer}}}, findings: [{status, project, detail}]}`. `/api/overview` adds it
  under `capacity` with `used: {project: {family: live runs}}`, read from the database; `null` without a provider. The
  page shows the lanes in the sidebar and in Clinic > Capacity.
- The Clinic has a second tab, Doctor report: `make_server(..., doctor_path=..., aliases=fn)`; `/api/overview` returns
  `waiting` (`waiting.json` minus the issues with a live run, each row with `lanes_taken`: the lanes of its family are all
  taken for its project; `null` without it, the queue is unknown; its `captured_at` enters the version), `doctor` (`doctor.json` as is, `null` without it) and `aliases` (`{owner/repo: alias}`, from the
  registry; `null` without a provider). The server never runs the doctor. A problem (`warning` or `failing`) shows on
  the Clinic menu entry, on the status line at the foot of the sidebar and on the project it concerns.

## 9. The seven built-in workflows

| File | Family | What it does |
|---|---|---|
| `shape.yaml` | shaping | a request, or backlog issues (Ideas, Needs, a qualified Opportunity) → a ready feature (product, architect advice: size tiny/small/medium/large and technical points) → gate `ready` → `publish_issues` |
| `build.yaml` | building | an issue → `worktree` → plan (architect) → gate `plan` → code (developer) → `sync_base` → `proof` → `push` + `open_pull_request` → review (reviewer) → `wait_ci` → `list_choices` → gate `merge` → `merge` → `cleanup` |
| `quick.yaml` | building | an issue → `worktree` → code (developer) → `sync_base` → `proof` → `push` + `open_pull_request` → `wait_ci` → `list_choices` → gate `merge` → `merge` → `cleanup` |
| `strict-quick.yaml` | building | an issue → `worktree` → code (developer) → `sync_base` → `proof` → validate (reviewer) → `push` + `open_pull_request` → `comment_report` → `wait_ci` → `list_choices` → gate `merge` → `merge` → `cleanup` |
| `heal.yaml` | building | a Bug → `worktree` → diagnose (diagnoser: qualifies, reproduces by a test committed red, cause, remedy) → `comment_report` → gate `diagnosis` → remedy (developer) → `sync_base` → `proof` → validate (reviewer: replays the repro) → `push` + `open_pull_request` → `comment_report` → `wait_ci` → `list_choices` → gate `merge` → `merge` → `cleanup`; `not_reproduced`/`not_a_bug`: the report on the issue and its choices, the issue stays open |
| `qualify.yaml` | shaping | a `proposed` Opportunity → draft (product) → advice (architect) → verdict (product, a single rework of the advice) → `mark_verdict` (label `verdict:<verdict>`, only one; with `not yet`, an Opportunity becomes an `Idea` through `set_issue_type`; verdict absent or unknown: escalation, nothing set) → `comment_report` → `mark_qualified` (status `qualified`, never `ready` nor closing); no worktree, no gate |
| `spike.yaml` | building | a `ready` Spike → `worktree` → spike (architect alone: the least throwaway code that settles the hypothesis, committed on the run's branch, never pushed by it; `done` or `blocked`) → `push` (the branch, without PR nor merge) → `mark_outcome` (label `outcome:<outcome>`, only one; absent or unknown: escalation, nothing set) → `comment_source` (node `source`, per repo: `Spiked in #<spike>: <outcome> — <link to the branch>` on the source, skipped without a source) → `comment_report` (`Outcome:` on the first line) → `close_issue` → `cleanup`; no proof, no review, no gate; one repo per spike (the report is that of the last architect if there are two) |

In `build`, `heal`, `quick` and `strict-quick`, a `wait_ci` in `conflict` (PR in conflict with its base)
leads to `resolve` (developer: merges the default branch, only once) → `proof`, then the rest of the workflow.
The same `resolve` takes the `conflict` of `sync_base`, the mechanical merge of the default branch played before the `proof`
(no push: `push` publishes after a green proof).

A `merge` in `ci_red` (the CI of the commit it pushed failed) goes back to `wait_ci` in these four workflows, which
names the red repo and sends it to the code; the `merge` gate is then asked again, the code having changed. No `max` on
this transition: it would focus the run on the repo being merged rather than the red one, and `wait_ci.red` bounds the
loop. A project workflow that does not list `ci_red` or `no_checks` escalates `merge.ci_red` or `merge.no_checks`. Each
time the default branch moves, `merge` waits for one more CI, with no bound.

A `merge` in `base_modified` ("Base branch was modified") goes back to `wait_ci` in these four workflows; `shape`,
without CI, replays `merge`. Two returns at most, then the run escalates `merge.loop`; a project workflow that
does not list this result escalates `merge.base_modified`. After `base_modified`, the run goes through `wait_ci` and
`merge_gate` again: under `ask`, the director approves again.

The `merge` gate waits according to the run's trust. While it waits (`gate.merge`), the monitor moves the issue to the
`to-approve` value of the queue (once); as soon as all the run's PRs are merged on GitHub (the director's gesture), it
sends the remedy `approve` to the run (once); the `merge` action sees the PR already merged and passes.
Otherwise, a submitted review "Request changes" (or a "Comment" from the PR author, starting with `/revise`) sends the
run a single `revise` with its body and its inline comments, each review once (`codeHost.change_requests`).

Only the words of those who can write to the repository reach a worker (#367), here, in a rework and in a shaping
request: `codeHost.can_write(project, login)` (`admin` or `write` on GitHub, which maps maintain to `write` and triage
to `read`), asked once per author within one read and never cached. `runwright/writers.py` splits reviews and comments;
each one left out is journaled (`left_out`: `author`, `url`, `reason`, never its text), once per run and reason. A
permission that cannot be read leaves the text out too, and such a review stays unhandled: it leaves once the code host
answers.

## 10. Environment and caller

| Variable | Role |
|---|---|
| `RUNWRIGHT_CALLER` | who speaks for `launch`, `remedy`, `check` (default `first-mate`); `--caller` / `--as` replaces it. `launch` refuses a caller who is not the owner of the issue. When it is set, `publish` refuses a level looser than the project's default |
| `RUNWRIGHT_FAKE` | if set, `bin/runwright` plugs `FakeCodeHost`, `FakeMail`, `FakeWorktrees`, `FakeSessions` and a SQLite store (`RUNWRIGHT_DB`, else `:memory:`): no call to GitHub nor tmux |
| `RUNWRIGHT_HOME` | the machine's folder (default `~/.runwright`: `config.toml`, `runwright.db`, `mail.db`, `worktrees/`, `sessions/`: the prompts of the workers at work) |
| `RUNWRIGHT_DB` | the path of the database |
| `RUNWRIGHT_WORKER` | the identity of a worker for `report` and `ask` (the handle of its session), set by the adapter that starts it; `launch`, `next` and `resume` refuse when it is set, and `publish` a level looser than the project's default |
| `RUNWRIGHT_SESSION` | the handle of the session an agent runs in, `tmux:<8 hex>`, set by the adapter that opens it: `runwright run` notes it and closes it only from inside; a worker opens beside the run that carries it |
| `--project-dir` | the project's folder (default: the one the machine registry records for `--project`, else the current folder): project config and `.runwright/workflows/` |

### 10.1 The parallel runs of a project: slot and ports

`launch` gives each run the smallest `slot` (≥ 0) no live run of the project holds, and the port range
`port_base = [runs] port_base + slot × [runs] ports_per_run` (defaults 20000 and 20). The run keeps them until its end,
resume included; a finished run (`done`, `parked`, `failed`) frees its slot.

| Variable | Role |
|---|---|
| `RUNWRIGHT_RUN_SLOT` | the run's slot |
| `RUNWRIGHT_PORT_BASE` | the first port of its range |
| `RUNWRIGHT_PORTS_PER_RUN` | the size of the range |

The proof (`proof`) gets them in its environment; a worker reads them in its prompt and exports them before any
server or e2e (the session's environment carries only the worker's identity). Project actions (`[actions.<name>]`) do not
receive them. The project maps its own ports onto them (e.g. `E2E_PORT=$RUNWRIGHT_PORT_BASE`). Limits: the slot is
specific to a project (two projects of the same machine have the same ranges, unless each is given its `port_base`);
two launches at the same instant can take the same slot; a resumed `failed` run keeps its slot, even if another
run took it in the meantime.

## 11. Multi-repo (`runwright/scope.py`)

A project has one or more `[[repos]]` entries in its config: `name`, `path`, and optionally `role = "home"`
(the working folder of shaping and of the plan, e.g. specs), `proof`, `ci_required`, `project` (the GitHub repo
`owner/repo` where to open the PR, default: the run's project) and `url`. Without `repos`: a single repo, the project's
folder, named like the GitHub repo of `project` (like the folder if `project` is empty).

- **Repos in play** (`context["in_play"]`, names in config order), resolved at the first `for_each` node: the
  `repos = [...]` block of the issue; corrected by the architect's report (`data.repos`); else the only code repo;
  else escalation `repos.unknown`. The `home` repo is never a code repo unless the issue names it, or it is the
  only repo of the project. It joins the repos in play at `sync_base` when its worktree already holds commits over
  its default branch (an earlier run of the issue committed there, or an unreported commit of this run): the other
  repos' CI may read them. That is after the diagnosis and the code, before the proof, and it is brought up to date
  with its default branch then; it never takes the diagnosis or a first code turn. A count git does not give adds
  nothing.
- **One state per repo**: `context["repos"][<name>] = {branch, worktree, pr, pr_url, project, url}`; the branch is
  the same in each repo (`<prefix>/<issue>-<slug>`): a repo entering play after the others takes theirs.
  A `for_each` role works in the worktree of its repo; a role outside
  `for_each` (plan, shaping) in the `home` repo, else the first. The actions read the location of `ctx.repo`.
- **`for_each: repos`** plays the repos in play, in sequence, and stops at the first failure; if all succeed it returns
  the common result (`done`, `approved`, `ok`). `build`, `quick` and `strict-quick` apply it to
  `worktree`, `code`, `proof`, `publish`, `validate`, `review`, `wait_ci`, `merge`, `cleanup`; the plan is played
  once (before the worktrees: the architect can correct `repos`). In `build`, the plan works in the worktree of the home
  repo, opened by `home_worktree` (action `worktree` outside `for_each`) and removed by `home_cleanup`: never in the
  repo's folder. When the architect commits there (an ADR, a contract read by the other repos), they add the home to
  `data.repos`; the home then plays the whole `for_each` cycle in config order (its `worktree` is reused), so it merges
  before the code repos. The home also enters play when an architect consulted during building commits there: the
  `data.repos` of their report (relayed through a developer's `ask`, or the answer to a first-mate's `consult`) adds, to the repos in play, those that already have a worktree in the run
  (`scope.widened_in_play`; `quick`, `strict-quick` and `heal`, which have no plan, also open the home's worktree up front
  with `home_worktree`, and `home_cleanup` escalates if it holds a commit made
  after `sync_base` that nobody reported), never removing any; the units of the current node do not change, the following `for_each`
  nodes play it. A home entering play after `publish` has no PR: `wait_ci` escalates `action.error` and the remedy is
  `send_back` to `proof`; going back to `publish` automatically is out of scope. A
  monorepo (a single repo, `home` or not) is its own code repo: the plan and the code share the worktree and
  go out in a single PR.
  A pull request new to the run on a later pass of its node (`open_pull_request`, the home entering play after a first
  `publish`) reruns the red checks of the other repos' pull requests: they ran without its branch.
- **Contracts between repos**: the engine knows nothing about them. The architect writes the contract in the home; each
  code repo has its sync command (in its `AGENTS.md`), run by the developer as a task of the plan, which reads in the
  clone of the home the branch of the same name as its own, else `origin/main`; its CI checks the copy the same way.
- **Replay only the faulty repo**: when a `for_each` node fails on X and its transition goes backwards
  (`next` + `max`), `context["focus"] = [X]`; while it is not empty, a `for_each` node only plays these repos and
  those that have not passed it (`context["not_passed"][<node>]`: failed or not reached the last time it was played),
  so that no repo goes past a node because another one failed there;
  an action marked `plays_all_in_play` (`sync_base`, `push`, `wait_ci`) still plays
  all the repos in play (`publish` therefore also pushes a repo outside the focus that moved forward, for instance
  through the commit of a consulted role, without its proof having been replayed), and the focus follows the repo where
  the faulty node fails in turn, even when that failure exceeds the `max` of the transition and escalates;
  it empties when the faulty node (`context["focus_node"]`) succeeds again. `sync_base` widens a focus: a repo where
  it merged the default branch joins it (its proof and review are played again), and on a conflict every repo in play
  does, so that `resolve` also brings the default branch into the repos the node did not reach. The remedies `retry` and `send_back`
  carry `repo` (`runwright remedy ... --repo X`): that repo replaces the focus already set, the escalated node becoming
  the faulty node: `retry --repo X` plays X and the repos that have not passed that node, in the config's order. The
  unit keys (`<run>:<node>:<pass>:<repo>`) include the repo.
- `publish_issues` writes in the body of each issue the block with the draft's `repos`; the size goes in the `[fields] size` field. `launch` reads
  `gates` in that block; trust and size come only from the fields (§4.1).
- The `source` key of a Spike's block (an issue number of the same project) names the issue it serves: at the end of its
  run, `comment_source` posts there `Spiked in #<spike>: <outcome> — <link to the branch>` (ADR 0006). The first-mate or
  the captain writes it in the body they file; no option of `file-issue` sets it.

## 12. Shaping in a worktree

Shaping works like building: never in place on the default branch of the home repo. `shape` plays
`worktree` (home repo) → roles (product, architect) in this worktree → `push` + `open_pull_request` (the specs PR) →
gate `ready` (the owner's review is the PR) → `merge` → `publish_issues` → `cleanup`. The nodes have no
`for_each`: an action outside `for_each` plays the home repo, and `scope.resolve_in_play(..., family="shaping")` returns
`[home]` (else the first repo), without issue or block.

- **Branch**: `shape/<issue or short run id>-<slug>` (without an issue: the slug of the request), whatever the issue type. The PR closes nothing.
- **Where the specs go**: a shaping run keeps `[specs] dir` in `context["specs"]`, and the prompt of its roles carries
  the Specs line; `runwright workspace` and `runwright instructions` print it. A home folder with `features/` or
  `capabilities/` at its root, no `specs/` and no `[specs] dir` above the plugin layer stops the shaping: `launch` and
  `workspace` refuse before creating anything, `instructions` says it and exits 0.
- **Commits**: the roles commit their specs in the worktree (one commit per feature), never push.
- **No invented numbers**: one item = one issue. A feature's file is `<specs>/features/<slug>.md` and a capability's
  `<specs>/capabilities/<slug>.md`, `<specs>` being `[specs] dir` (`runwright/specs.py`); the draft carries
  `spec` (the feature's path). `publish_issues` puts in the issue body `Spec: https://github.com/<project>/blob/main/<spec>`
  before the block, and keeps `context["published"]` (key → issue number), which the `run.done` fact reads.
- **Conflicts at merge**: `merge` first updates the branch: `git fetch`, and if `origin/<default>` is not an
  ancestor of the branch, `git merge --no-edit origin/<default>` then `git push` (without force: the resolution of a
  conflict, committed in a merge and pushed, is kept); a merge conflict → `git merge --abort` and result `conflict`.
  In `shape`, `build`, `quick` and `strict-quick`, `conflict` → `escalate` (cause `merge.conflict`). The CI of the
  pushed commit is then awaited as §5 says; `shape` has no `wait_ci` and merges at once.
- **Shared index files** (e.g. `<specs>/features/README.md`): nothing coded for them. A project regenerates them with an action
  (`[actions.reindex] command = "..."`, which commits the result) that it places in its own workflow
  (`.runwright/workflows/shape.yaml`) before `merge`; otherwise it does not commit them in the specs branches.

## 13. From shaping to building

The monitor observes and sends facts; the first-mate (or the captain) launches; `launch` guards the capacity.

- **The backlog**: the backlog lives in issues, one type each (`filing.TYPES`: `Bug`, `Task`, `Feature`, `Opportunity`, `Idea`, `Need`, `Spike`; a `Slice` is published by a shaping and a `Mission` is a mission's issue, ADR 0008). An `Idea` and a `Need` (`filing.UNQUEUED`) are filed with no Runwright status and trigger nothing; the shipped `[triggers]` table starts `qualify` on a `proposed` Opportunity, `heal` on a `ready` Bug, `spike` on a `ready` Spike and `strict-quick` or `build` (by Size) on any other `ready` issue (see *The trigger table* below). The product and the first-mate file them with `file-issue` (§8) and `/runwright:need` (§14). A shaping started from issues closes those it answers (*Issues answered, closed* below). Its labels are the *Backlog labels* bullet below.
- **`run.done`**: at its end (`done`, `parked`, `failed`), a run sends its owner (`routing.owner_of`) the fact `run.done`: `{run, workflow, family, status, project, issue, published}` (`published`: key -> number, set by `publish_issues`). A send that fails is journaled (`run_done_undelivered`, with its `body`, and `to` when the owner was known), the run keeps its outcome (`runwright/finish.py`); the monitor delivers it again once to the finished runs and journals `run_done_delivered`.
- **The trigger table** (`runwright/triggers.py`, ADR 0001): `[triggers]`, in layers like `[trust]` (plugin < machine < project < `[config]` of the mission orders). A cell is `"<status>.<Type>.<size>" = "<workflow>"`, `*` for any; the layers are merged first, then the most precise cell wins: `status.Type.size`, `status.Type`, `status.*.size`, `status.*`. The first cell present decides, even empty: `""` starts nothing and stops the search (it masks a weaker layer and the less precise cells); a director status without a cell starts nothing. Without a type, or with a size outside `tiny, small, medium, large`, the cells that name them are skipped. Shipped table: `proposed.Opportunity` → `qualify`, `ready.Bug` → `heal`, `ready.Spike` → `spike`, `ready.Idea` and `ready.Need` → `""` (an Idea or a Need triggers nothing: without these cells the catch-all `ready.*` would build it; it waits for a shaping), `ready.*.tiny` and `ready.*.small` → `strict-quick`, `ready.*.medium` and `ready.*.large` → `build`, `ready.*` → `build`, `rework.*` → `last`. **`last`** is the reserved value of a cell (`workflow.LAST`: no workflow is called `last`, `workflow._check_header` refuses it): it replays the workflow of the last run of the issue, even ahead of the `workflow` of the block (the block says how to build the issue, a rework replays what was played); a project cell that names a workflow (`"rework.Task" = "build"`) or `""` replaces it, and `last` is never an unknown workflow for the checks. `building._route_of` resolves it through `rework.replayed` into `Route(<workflow of the last run>, "rework of <run>; <cell>")` (the family, the `issue.triggered` fact and the `next` line see the real workflow); without a previous run it stays `last` and `next` says `waiting: rework on #<n>: no previous run to rework`. `triggers.route_for(issue, config, layers)` reads the table first, the block next: without a cell, or with an empty cell, nothing starts whatever the block says; the `workflow` of the ```` ```toml # runwright ```` block only replaces the workflow a cell names. It returns `Route(workflow, reason, fallback)`: `reason` says the cell and its layer (`triggers ready.Task.large, project`, shown by `config --effective --issue`), `fallback` only exists when the catch-all `status.*` decided for an issue without a known Size (`no type nor Size`, `no Size`, `unknown Size '<value>'`). `routing.mission_of(store, project, issue)` returns the active mission when the issue's parent is its Mission issue (`routing.in_mission`, ADR 0008), without reading GitHub. **Checks** (`triggers.errors`, one pass per layer to name it): malformed cell, unknown size, unknown workflow (`improve was removed, use build` when it was removed: `workflow.REMOVED`), cell on an internal status (`'qualified' is an internal status, set by the runs; only director statuses trigger (proposed, ready)`) or, in the project and mission layers only, on a status that neither `proposed`, `ready` nor `[queue] director` names (`'to-spike' is not a director status; …: add it to [queue] director`; the plugin and the machine, shared by all projects, may name a status a project renames or does not list: the cell then has no effect for it), a `[queue] director` that is not a list of plain statuses (non-empty, without `.` or `*`), that names an internal status, or that a mission layer writes (`only the plugin, the machine and the project add director statuses`), and any remainder of `[launch.by_type]` or `[launch.by_size]` (refused with the cells to write). `launch`, `resume`, `relaunch_parked`, `next` and `config --effective --issue` refuse; `doctor` returns a `triggers` check per project (`upgrade` shows it through its doctor) and a `director statuses` warning per director status the status field does not offer (`status 'to-spike' is in [queue] director but not an option of the field 'Runwright Status': add it in the field's settings`); the monitor probe says `error on <project>: …` and moves on to the others; a worker's commands (`report`, `ask`, `progress`) never check: a wrong cell does not break a live run. A run of a removed workflow (`improve`), parked or `failed`, is refused on resume (`run <id> plays improve, which was removed: launch build on #<n>`), its worktree stays.
- **The queue**: the `[fields] status` field (`Runwright Status`) and its `[queue]` values (`proposed`, `qualified`, `ready`, `publish_as = "proposed"`, `in_progress = "running"`, `to_approve = "to-approve"`, `approved`, `blocked`, `file_as`). The monitor says who acts, for building runs: `to-approve` when a gate waits, `blocked` on another escalation, `running` once answered; `approved`, set by the director, approves the gate. **`rework`** is a director status the plugin adds (`[queue] director = ["rework"]` in `config/default.toml`, an option of the `Runwright Status` field, which `doctor` asks for): the issue goes again with the workflow that played it last (`rework.*` → `last`), and the comments posted on the issue after the end (`run_finished`) of the last run, by those who can write to the repository (§9), are the instruction of the first worker of the workflow (`launch(instruction=)`, `rework.instruction`); time then the author's permission pick the comments: the permission decides, never the name (Runwright and the director may share an account); instants compare as dates (the store writes milliseconds, GitHub does not). A parked run is resumed with this instruction. When a live run **waits** (open escalation, of building as of shaping) and the issue moves to `rework`, the monitor answers with the comments of those who can write, posted after the wait began (`rework.remedy_for`): `revise` for a `gate.*`, `answer` for `question`, `retry` for any other blockage; only once per wait (fact `reworked@<event>`, then the issue moves to `in_progress`). Setting a value never stops anything: a field that refuses it is reported. The GitHub adapter creates the fields with the default names (single select, all the options) on the repo's owner the first time it sets an absent one (`createIssueField`); another absent field becomes a label `<field>:<value>`. Statuses fall in two groups: the **director statuses** (`config.director_statuses`) are those they set and the monitor probes: `proposed` and `ready` (always, whatever the renamed `[queue]` values), plus `[queue] director = [...]`, a list each layer (plugin, machine, project) adds to the others without ever replacing them, and that a mission does not write; the **internal statuses** (`config.internal_statuses`: `qualified`, `in_progress`, `to_approve`, `approved`, `blocked`, with their renames) are set by the runs and never carry a trigger. **The director status the `[triggers]` table links to a workflow triggers the issue** (`proposed` for an Opportunity, `ready` for building, or a status the project adds in `[queue] director`). `publish_issues` sets `publish_as` (`proposed` by default, `ready` if the run context or the config says so) on each issue it creates; the director moves them to `ready` on GitHub; a hand-written issue moved to `ready` starts too. When docked, `issue.triggered` is not sent. codeHost port: `set_issue_type(project, number, type)` (`gh issue edit --type`), `issue_types(project) -> list[str]` (the repo's issue types, read by `doctor`), `remove_label(project, number, label)` (removes a label from the issue), `labels(project)` (every label of the repo) and `create_label(project, label)` (idempotent: `gh label create --force`), `issue_comments(project, number) -> list[IssueComment]` (all the comments of the issue, oldest first, unfiltered: time is filtered in `rework.py`, the authors in `writers.py`), `can_write(project, login)` (§9), `open_issues(project)` (all open issues, all pages), `issues_with_field(project, field, value)` (those of `open_issues` that `has_field_value` keeps: the field, or the label `<field>:<value>`), `rate_limited_until() -> float | None` (the end of the current rate limit) and the error `RateLimited(until)`: the GitHub adapter sends all its `gh` calls through a single path, which classifies any failure whose text contains `rate limit`, reads the end in `gh api rate_limit` (the latest of the exhausted resources, else 60 s) and, until then, refuses each call without running `gh`; it never sleeps.
- **`runwright next --project <p> [--issue N ...]`**: launches what the **current status** of the issue triggers. Without `--issue`, the issues of `building.triggered_issues` (see `issue.triggered`); with `--issue N`, an issue whose status has no cell, or a `""` cell, waits: `waiting: <p>#<n> is '<status>': no trigger starts a workflow (<reason>)`. It therefore also launches `qualify` on a `proposed` Opportunity: the owner no longer launches it by hand. When the last run of the issue is parked and can be resumed, `next` resumes it instead of launching one (`resumed <run> at <node>`), under the guards of `launch` on the issue: closed, or with an owner other than the caller, it waits and the run stays parked; every launched issue moves to `in_progress` if the config defines it (`qualify` included); one line per issue, `launched <run> (<workflow>: <reason>[; <fallback>])` or `waiting: <refusal reason of launch>`. When the catch-all decided for an issue without a known Size, the run's journal gets `workflow_defaulted` (`{workflow, reason}`, right after `run_started`); with `[launch] fallback = "refuse"` (default `"launch"`; the `[config]` of a mission applies to its captain), the issue waits (`waiting: ...`) without a run or `in_progress`; any other value makes it wait too. In an active mission, the captain only gets the sub-issues of its Mission issue, and its orders limit the workflows (`runwright/building.py`). Refused to the session of a worker (`RUNWRIGHT_WORKER` set), whatever `--caller` says, before anything is created: a role inside a run never launches nor resumes a run.
- **`issue.triggered`**: monitor probe `probe_issues`, which replaces `issue.ready` and `issue.to_qualify`; for each known project (runs in the database, plus the `[projects.<alias>]` registry of the machine config), a single list of open issues per project and per GitHub round, shared by the probes (`RoundCache`: memoised `open_issues`, `issues_with_field` filters it, `get_issue` returns the issue from this list when it is there, else one read per issue and per round; writes go through as is), with the queue (`[queue]`) and the `[triggers]` table of the project config read in its folder. `building.triggered_issues(ports, config, project)` returns the open issues in a director status whose route names a workflow, without a live run (nothing else hides them: an issue that comes back to a director status, a finished run or the director sending it back, is a new entry, reported only once by the key below); with `in_progress = ""`, or when writing it fails, the issue stays in its director status during and after its run, and each finished run is a new entry (accepted limit, ADR 0001, decision 3); it never raises for an issue (an unknown workflow or an unreadable block keep it, family `building`, `next` will say why). The fact goes to its owner (`{project, issue, title, status, workflow}`), once per key `issue.triggered:<project>#<n>:<status>:<runs of the issue>` (journal `issue:<project>#<n>`), so reported again if the issue becomes triggered again; a `shaping` family is only reported if a shaping lane is free (§8.5) and adds to its key the number of finished shapings, to be reported again when a shaping ends; the fact already sent is recognised before the owner is read (no GitHub read to say it again, as for `run.dead`). When docked (`docking`, `docked`), nothing is sent or noted: the fact leaves after `sail`. `qualify` is a shaping: it takes a shaping lane.
- **Backlog labels**: `[backlog] label_prefixes` (default empty) lists the label prefixes the project's backlog issues are filed under (e.g. `journey:`, `capability:`). `runwright instructions` prints a `Backlog labels` line when it is not empty: agents use only existing labels with these prefixes and never create one (`file-issue --label` refuses an unknown label). With `capability:` declared, `publish_issues` first creates `capability:<slug>` for each `<specs>/capabilities/<slug>.md` of the home worktree that the repo lacks (replay-safe); `runwright drafts` prints the same `labels` for shape light, whose Publish step creates them over REST. A backlog issue's milestone is set only on the director's word (cores of the product and the first-mate), not enforced in code.
- **Issues answered, closed**: `publish_issues` comments each issue a draft answers and closes it (port `close_issue`), once (`context["closed_sources"]`): `Shaped into #N, #M` for an Idea, a Need or an Opportunity (`actions.CLOSING_VERBS`); another type stays open. A draft answers its `answers` (`drafts.answered`), else the run's issue; `"answers": []` answers nothing.
- **`issue.unblocked`**: same probe, on these same triggered issues; when the blockers, open at the previous round, are all closed, one fact to the owner, only once (deduplicated in the database on the publishing run).

## 14. Interactive shaping (outside the engine)

`/runwright:shape` (skill `shape`) frames live in the director's session, without a played run or an engine. Two commands, two small modules:

- **`runwright workspace "<subject>"`** (`runwright/workspace.py`): `actions.worktree` on the home repo (branch `shape/<short id>-<slug>`), then records in the database a `shape` run of level `interactive`, `running`, without pid or terminal (so the monitor does not judge it dead), with its events `run_started` (which carries `instructions`, §7), `node_started`, `action_done`, `node_result`; prints the id and the path of the worktree, under `~/.runwright/worktrees/`. One workspace per subject, as many as wanted in parallel.
- **`runwright publish <id> --drafts <file> [--as ready|proposed] [--trust <level>]`** (`runwright/publish.py`): on the run's state, plays `push`, `open_pull_request`, `merge`, `publish_issues`, `cleanup` (the actions of §5), each journaled as by a run and noted by `action_done` (key `<run>:<action>:1`): run again after an error, it resumes where it stopped, without pushing again nor reopening the PR. An action that fails (conflict, PR, merge) stops the publication with the reason in English and sets the run `failed`; success sets it `done`. The issues are published as `publish_issues` does; the architect's advice comes from a subagent of the session, never from the run.

`--trust` is the level of every issue of the batch, a draft's `trust` key replacing it; without either, nothing is written and the issues take the project's default. A level looser than that default is accepted only when the director is present: the run is an interactive shaping and the process carries neither `RUNWRIGHT_CALLER` nor `RUNWRIGHT_WORKER` (so not the first-mate's session; tightening works there). This does not prove the director named the level: the `shape` skill carries that. Every level is checked before the run's state changes and before the push: a refusal publishes nothing and leaves the run open. A replay keeps the batch's level and checks it again.

`/runwright:need "<idea>"` (skill `need`) files one need in the director's session, with no run, no workspace and no engine. The skill loads the product role; its judgment (the type table, the backlog labels, the body and its context section) is the section `Filing a need (outside any run)` of the product core. It files with `runwright file-issue --status none --caller product`, nothing in the specs, no commit; a duplicate or a close neighbour among the open issues gets a comment (`gh issue comment`) instead of a second issue.

**Shape light** (`/runwright-shape:shape-light`, `plugins/runwright-shape/`) is the cloud version of `/runwright:shape`, for a Claude session without a machine and without a launcher: the same steps (framing with the product role, the architect's advice through a subagent), on the session's branch, without `runwright workspace`, one commit per feature and per ADR. Its two commands are the resolver, `RUNWRIGHT_HOME="$(mktemp -d)" python3 "<plugin root>/cli/runwright" instructions --role <role>`, and `drafts` (§8), run the same way: the empty `RUNWRIGHT_HOME` sets aside any machine layer, the project layers apply above the plugin's. The plugin's `runwright/` and `bin/runwright` stay runnable under Python 3.11.

**Screens.** For a feature with a screen, between the framing and the technical advice, shape light has screenshots judged (phone 390 x 664 and desktop, the session's headless Chrome): low-fidelity mockup then preview for a new screen, preview only for a change; an application that does not run is said, and the feature can become ready without a preview. In every shaping (rule `ux` §4), the preview (code, mockup, screenshots) lives on the branch `preview/<spec slug>`, started from the default branch, pushed, never merged nor deleted by an agent; the draft body points to it under `## Preview`, or says `Preview: skipped`. The director may ask for a temporary deployment of the preview on a Claude artifact, a working copy: the branch stays the reference. The reviewer judges the criteria, never the likeness (`R-preview-not-compared`).

Publishing happens in three steps, through the REST calls the skill carries (`gh api`: GraphQL is blocked in a cloud session). At the director's **go**, the session pushes its branch and opens the specs pull request, the drafts in its description (never a committed file), without creating an issue. The director **merges** it, then says so. The session then **publishes**: it checks the merge on GitHub (nothing on an open PR or one closed without merging), asks `runwright drafts` for the issues, and creates them `proposed` in order: resume by exact title, type, milestone, *Blocked by* of a new issue, status only if empty, size. What it could not set is listed, issue by issue, for the director.
