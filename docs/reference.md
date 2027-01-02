# Reference

The backlog, which workflow an issue starts, the launcher, upgrading, every command and the configuration. To install
Runwright, see the [README](../README.md#installation); for the command by need, [Running Runwright day to
day](operating.md).

## The backlog

The backlog lives in GitHub issues; an issue's type says what it is and what its status may start.

| Type | What it is | What its status triggers |
|---|---|---|
| `Idea` | a thought with no evidence yet | nothing (filed with no Runwright status) |
| `Need` | backed by evidence, or by a director's decision | nothing (filed with no Runwright status) |
| `Opportunity` | a bet to prove | `proposed` starts `qualify`; a verdict `not yet` turns it back into an `Idea` |
| `Bug` | a delivered feature breaking its criteria | `ready` starts `heal` |
| `Task` | technical debt, an improvement | `ready` starts `strict-quick` or `build`, by Size |
| `Feature`, `Slice` | what a shaping publishes (a slice is a part of a feature) | `ready` starts `strict-quick` or `build`, by Size |
| `Spike` | a hypothesis the architect checks with throwaway code | `ready` starts `spike` |
| `Mission` | a mission's orders; its items are its sub-issues | nothing |

There is no `Capability` type: a capability is the file `<specs>/capabilities/<slug>.md`, shaped by `shape`.

A project groups its backlog with labels: `[backlog] label_prefixes` in `.runwright/config.toml` (for example
`["journey:", "capability:"]`) lists the prefixes. Agents use only the existing labels with these prefixes and never
create one (`file-issue --label` refuses an unknown label); with `capability:` declared, a shaping creates
`capability:<slug>` for each capability spec.

A milestone is a release (MVP, V2...), set on a backlog issue only on the director's word; it is never a mission.

The product files a need outside any run: `/runwright:need "<idea>"` in your session. It restates and challenges the
need, comments a duplicate instead of filing it twice, picks the type (the order of the product's skill) and the backlog
labels, and, on your yes, files it with `file-issue --status none`, labelled `filed-by:product`. The first-mate files what
you tell it (`filed-by:first-mate`); a defect an agent saw goes through `file-issue --observation-file`.

A shaping can start from issues: their titles, bodies and comments are the request, and each draft names the issues it
`answers`. At publication, a `Shaped into #N` comment goes on each answered Idea, Need or Opportunity, which is closed;
an issue no draft answers stays open.

## Which workflow an issue starts: `[triggers]`

A table, in layers like `[trust]` (plugin < machine `~/.runwright/config.toml` < project `.runwright/config.toml` <
mission orders). A cell `"<status>.<Type>.<size>" = "<workflow>"`; `*` matches any; the most precise cell
wins (`status.Type.size`, `status.Type`, `status.*.size`, `status.*`); `""` starts nothing.

```toml
[triggers]
"ready.*.small"        = "quick"         # the bare quick for small issues
"proposed.Opportunity" = ""              # this project does not qualify its Opportunities
```

`runwright config --effective --project p --issue N` says which cell decided, and from which layer. An old
`[launch.by_type]` / `[launch.by_size]` is refused (the message gives the cells to write); `improve` no longer exists:
use `build`.

## The launcher

`~/.local/bin/runwright` holds no logic: it looks in the Claude Code cache
(`~/.claude/plugins/cache/*/runwright/<X.Y.Z>/`, or under `CLAUDE_CONFIG_DIR`) for the highest version of the plugin
and hands over to it. So the CLI and the skills always come from the same copy, the one Claude Code installed, whatever
the marketplace. With no plugin installed, it says so and exits with 1. It never replaces a `runwright` file
that is not its own.

## Upgrading

From **your** Claude Code session (never the first-mate's or a captain's): **`/runwright:upgrade`**. Or by
hand:

```
claude plugin marketplace update bdridi                  # rereads the marketplace on GitHub
claude plugin update runwright@bdridi                    # or `/plugin update runwright@bdridi`
runwright upgrade
```

Claude Code files each version in its own cache folder: without a new version in
`plugins/runwright/.claude-plugin/plugin.json`, nothing changes. `runwright upgrade` then does, in order:

1. **refuses** from an agent session (`RUNWRIGHT_CALLER` set);
2. **refuses** while a run is live (`running`, `waiting`, `escalated`), giving their ids: the launcher takes the
   new version at each call, and a worker launched before the upgrade would report to code newer than that of
   its run. This refusal **docks the machine** (`docking`: nothing new leaves, the live runs finish); run the
   upgrade again when the first-mate announces `machine docked`. `runwright dock --park-gated` parks the runs waiting
   on a director's gate, `runwright sail` gives up; there is no `--force`;
3. sets `~/.runwright/upgrade.lock`: `runwright launch` refuses while it exists (removed at the end, even on
   error);
4. reinstalls the launcher;
5. **completes the config files**, the machine's and the `.runwright/config.toml` of each registered project: a
   new setting arrives there **as a comment** only, nothing changes at run time; the report lists the additions per
   file, and names a project whose file is missing or cannot be completed. A modified project file remains to be
   committed;
6. **warns without restarting** the first-mate and the active captains (`runwright.upgraded` fact, with the release
   notes): the monitor wakes them, they reload their skill and their charter and tell you in one line;
7. restarts the **dashboard** then the **monitor** in their terminals (their Python code stays loaded until they are
   restarted); a dead terminal is recreated;
8. notes the version in `~/.runwright/version` and prints the report, one line per step, then the release notes
   between the old and the new version;
9. **sets sail** again on a docked machine (`sail`): the runs parked by the dock are relaunched.

On the same version, it says `already on X`, refreshes the launcher, completes the config files and warns
nobody.

**`runwright upgrade --restart-sessions`**: when a notification is not enough (a renamed skill, a changed launch
prompt, a session keeping the old skill), instead of warning, it closes the terminal of the first-mate and of
each active captain and opens a new one, with the same command as at the first launch. The sessions start from
scratch: their conversation is lost, their mailbox and charter put them back to work.

## Commands

By need, with examples: [Running Runwright day to day](operating.md).

| Command | Does |
|---|---|
| `runwright launch <workflow> --project owner/repo [--issue N \| --request "..."] [--trust <level>] [--gate <gate>=ask]` | checks capacity, owner and *Blocked by*, freezes trust and gates, creates the run, opens it in a tmux window |
| `runwright next --project p [--issue N ...]` | launches what the status of each issue triggers, through the `[triggers]` table (the issue's block only replaces the workflow of a cell) |
| `runwright rework --project owner/repo --issue N [--anyway]` | moves the issue to `rework`; refused while a spike naming it as source is still running, unless `--anyway` |
| `runwright file-issue (--runwright \| --project p) --type Bug\|Task\|Feature\|Opportunity\|Idea\|Need\|Spike ...` | files an issue (`--status none`, repeatable `--label`; no status by default for an Idea or a Need); with `--observation-file`, a defect seen by an agent, deduplicated by its signature |
| `runwright feedback --kind defect\|idea\|question --title t --seen-file f --expected-file f [--reproduce-file f] [--run r] [--confirm code]` | from a machine whose GitHub account cannot write to Runwright's repo: shows the exact public text and sends nothing; with `--confirm <code>`, sends it (a new issue, or a comment on the open one with the same signature). `/runwright:feedback "<words>"` writes it with you; there, `file-issue` on that repo refuses |
| `runwright migrate-fields --project p [--status-from "<field>"]` | docked: copies the old fields (status, `Size`, `Trust`, `Mode`) and the block into the `Runwright …` fields |
| `runwright run <id>` · `runwright resume <id> [--instruction t]` | plays a run (its terminal); resumes a `parked` or `failed` run on its node in a new terminal |
| `runwright abandon <id>` | gives up on a `parked` or `failed` run, or an open interactive shaping: removes its worktrees, leaves the branches (named) and the PR |
| `runwright status [--project p]` | live runs, awaited workers, open escalations, parked runs that can resume, active missions |
| `runwright journal <run> [--node n] [--kind k] [--last N] [--full]` | the events of a run, one readable line each; `--full` shows their whole data (read-only) |
| `runwright attach [<project>]` | shows the windows of a project's agents, or those of the first-mate, the monitor and the dashboard; leaving stops nothing |
| `runwright bridge [--open]` | shows every open session in one view, the list on the left; closing it stops nothing; `--open` opens it in a new window of your terminal application |
| `runwright trust [--project p]` | has each agent tool ask once whether it trusts each repository of the project; you answer in `runwright attach <project>` |
| `runwright doctor [--project p]` | checks the machine and each registered project, with the fix of what fails (read-only) |
| `runwright tell <address> "<text>"` | drops a note in the mailbox of the first-mate or of a captain |
| `runwright check [--as <address>]` | reads and acknowledges an agent's mailbox |
| `runwright remedy <run> <remedy> [--node --instruction --role --answer --repo --decided-alone]` | answers an escalation |
| `runwright mission start\|reload\|report\|close --project p --issue N` | a mission (a `Mission` issue) |
| `runwright mission add --project p --issue N [M ...] [--from-milestone m]` | makes issues the sub-issues (the items) of Mission issue `N` |
| `runwright workspace "<subject>"` · `runwright publish <id> --drafts f.json [--as ready] [--trust <level>]` | interactive shaping (`/runwright:shape`); `--trust` gives the issues their level, looser than the project's default only from the director's own session |
| `runwright file-issue --project p --type Need --title t --status none --caller product` | the product files a need outside any run (`/runwright:need "<idea>"`) |
| `runwright setup [--terminal <name>]` · `runwright upgrade [--restart-sessions]` | install the machine (`--terminal`: the application the bridge opens in); move to the installed version |
| `runwright config --effective [--project p] [--issue N]` | each effective value and its layer; what a launch would resolve |
| `runwright config --complete [--machine]` | adds to the config file (of the project, or of the machine) the settings it lacks, as comments |
| `runwright config --attach-example` | makes the example harness's rules and skills of the five roles active in the machine's file, when no role names any (needs its plugin installed) |
| `runwright dock [--park-gated]` · `runwright sail` | dock the machine before an upgrade; set sail again (never a captain) |
| `runwright monitor` · `runwright dashboard [--port 7800]` | the monitor loop; the page, on 127.0.0.1 |
| `runwright workflows` | lists and validates the workflows (built-in and the project's) |
| `runwright report`, `runwright ask`, `runwright progress` | for the workers: report, question, progress note |
| `runwright statusline` | the statusline of agent sessions: notes the Claude quota |

Variables: `RUNWRIGHT_CALLER` (or `--caller`) says who is speaking (`first-mate` by default, or
`captain:<project>:<mission issue>`; for `dock` and `sail`, `director` by default); `RUNWRIGHT_FAKE=1` plugs in the
in-memory adapters, without GitHub, git worktrees nor tmux; `RUNWRIGHT_HOME` (default `~/.runwright`) and
`RUNWRIGHT_DB` move the machine config and the database.

## Configuration

Layered merge, the closest wins:

1. `plugins/runwright/config/default.toml` (the plugin: roles, trust levels, charters, capacity, queue, defaults);
2. `~/.runwright/config.toml` (the machine, and the project registry `[projects.<alias>]`);
3. `<project>/.runwright/config.toml` (the project: `proof`, `repos`, overridden roles, actions, `[fields]`, `[queue]`);
4. the orders of a mission (```` ```toml # runwright ```` block of the Mission issue's body, table `[config]`).

The machine's and a project's files show everything that can be set: what is chosen is active, the rest is commented
out, with its default. `runwright config --complete` (`--machine`) adds what is missing.

**Rules and skills** are yours, and live where you keep them: the config names, per role, the rules it always reads
(`[roles.<role>] rules`: files or folders of markdown files, written in its prompt, each under its file name) and the
skills it loads before it starts (`skills`: a name looked up in `[skills] paths`, or a path). Both are also named from a
Claude Code plugin (`mainstay:rules/tdd`, `mainstay:tdd`). The first-mate and the
captain take the same keys (`[agents.first-mate]`, machine only; `[agents.captain]`). By default a role is named
nothing. The config files carry, commented, an example to start from: the harness https://github.com/bdridi/harness
attached to each role, its rules and skills named from its plugin `mainstay` (see [Your own rules and skills](getting-started.md#your-own-rules-and-skills)).

A role has a **core**, its skill (`plugins/runwright/skills/<skill>/SKILL.md`: what the other nodes and the engine read), and a
**method**, its way of working (`plugins/runwright/skills/<skill>/method.md`). The machine (`~/.runwright/roles/`) then the project
(`<project>/.runwright/roles/`) may replace the method (`<role>.override.md`) or add to it (`<role>.extend.md`;
`<role>.md` is read as an addition); the core, the charters, the gates and trust always win. The prompt of a
turn cites these files; the first-mate, the captain and `/runwright:shape` ask for theirs with
`runwright instructions --role <role> [--project <p>]`.

Runwright ships **bare**: its roles and what they need to work together (each core holds five values, in their
order: say what is true, validate before building, ask rather than improvise, make the smallest change, check, don't
assume), and nothing about how software should be built. A `philosophy/` folder or a `[philosophy]` table from an older
version is no longer read: `runwright doctor` says so, and the rules and skills named per role take their place.
