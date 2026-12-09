# Release notes

## 0.62.0

### Features

- `runwright upgrade` adds new settings, commented, to the machine and project config files and lists them; a setting whose key is already commented is no longer added again. (#197)

## 0.61.0

### Features

- The dashboard's dock band now shows the fleet while sailing: a boat per live run (further right, further along its workflow), a boat at anchor per issue waiting to start, one colour per project of the registry, and both counts in words. (#195)

## 0.60.0

### Features

- Config files now show every setting: `/runwright:init-project` and `runwright setup` write them commented out with their default and explanation, and `runwright config --complete [--machine]` adds the missing ones to an existing file without changing a value (#196)

## 0.59.0

### Features

- The dashboard lists the ready issues waiting to start under the live runs, on the overview and on each project's page: project, issue, title and workflow. The monitor writes the list to `~/.runwright/waiting.json`. (#194)

## 0.58.0

### Features

- Branches are now named by issue type, `<prefix>/<issue>-<slug>`, from a new layered `[branches]` table. (#184)
    New branches no longer start with `runwright/`: a project whose CI or branch protection matches `runwright/*` must
    match the new prefixes (`feat/`, `fix/`, `chore/`, `spike/`, `shape/` by default, or its own `[branches]`).
    Existing branches keep their name; an invalid prefix is refused before any branch is created, and `doctor` reports it.

## 0.57.0

### Features

- Shape light previews a UI feature with screenshots on phone and desktop (a low-fidelity mockup first for a new screen), and says so when the app cannot run in the session. (#182)
    In every shaping, an agreed preview is now pushed on its own branch, `preview/<slug>`, never merged, that the issue points to and the director deletes.
    The reviewer checks the criteria, never the likeness to the screenshots: rule `R-preview-compared` becomes `R-preview-not-compared`.

## 0.56.0

### Features

- Shape light publishes: on the director's go it pushes its branch and opens the specs pull request, and once the director merged it, creates the issues `proposed` in Runwright's format, listing whatever it could not set; a new read-only command, `runwright drafts`, prints them from the drafts. (#181)

## 0.55.0

### Features

- A Spike can name its source issue (`source = 90` in its block) and posts `Spiked in #95: <outcome> — <branch>` on it; the first-mate and captain offer a Spike after a `not yet`, a rework of the source re-qualifies it with the spikes' reports, and the new `runwright rework` command refuses while a spike on the issue still runs. (#178)

## 0.54.0

### Features

- Shape light: a second plugin, `runwright-shape`, whose `/runwright-shape:shape-light` shapes a request in a Claude cloud session with no CLI, no machine and no Orca; it commits the features and ADRs on the session's branch, without publishing them yet. (#180)

## 0.53.0

### Features

- A ready Spike issue starts the new `spike` workflow: the architect checks a hypothesis with throwaway code on its own branch, which the run pushes without a pull request, then labels the outcome, posts the report and closes the issue. (#177)

### Fixes

- A developer sent back to code by a red CI now reads in its prompt which checks failed (name, link, log tail). (#172)

## 0.52.0

### Features

- The Shipyard can delete a machine or project workflow, saying what the deletion uncovers, and refuses while a live run uses it. (#166)

## 0.51.0

### Features

- The Shipyard's editor: new, duplicate or edit a workflow with its graph and validity checked as you type, saved to the machine or the project, never committed. (#165)

## 0.50.0

### Features

- The Shipyard has a Commands tab: the director's slash and terminal commands with their syntax and copyable examples, read from the skills and the CLI. (#164)

## 0.49.0

### Features

- Shipyard: a new Building blocks tab lists the actions (the plugin's and the project's, with their results and whether they play once per repo), the roles of the effective config with their skill, model, results and layer, and the gates and ends a workflow can use (#163).

## 0.48.0

### Features

- The Capacity tab moves from the Clinic to the Shipyard, read-only, and each lanes value says the layer it comes from (plugin, machine, project, mission). (#162)

## 0.47.0

### Features

- Shipyard: a new dashboard section with its Workflows tab shows every workflow by layer (plugin, machine, project), whether it is valid and why not, its YAML as written and its graph, back transitions dashed. (#161)

## 0.46.0

### Features

- Machine workflows: a workflow in `~/.runwright/workflows/` serves every project (plugin < machine < project), and `runwright workflows` and `runwright doctor` show and check its layer. (#160)

## 0.45.0

### Features

- The mission page has a "Meet your captain" card: a straw-hat captain who says where the mission stands, what it never does, what it decided alone, its budget and its model. (#148)
    The separate Budget and Decided-alone cards are gone. A milestone's orders can add lines to the captain's charter with `charter = ["..."]`.

## 0.44.0

### Features

- Dashboard: a mission's page has a lighter head (the objective on three lines, with "more" / "less") and, in place of the space band, a sea voyage: an island per issue, a pirate ship before the one in progress, the treasure as the objective. (#147)

## 0.43.0

### Features

- A run's page shows what its issue cost across all its runs in that project: the total, the split by role (first-mate and captain as "steering") and a chip per run; the Cost tab adds the run's own split by role. (#146)

## 0.42.0

### Features

- Dashboard: the dock bar is now a low nautical band that says what each mode means (Sailing, Docking, Docked), with its own drawing per mode, a "Set sail" button, and no motion when the system asks to reduce it. (#145)

## 0.41.0

### Features

- The dashboard's project list scrolls on its own, has a search box from six projects, and is a drawer on a phone. (#144)

## 0.40.0

### Features

- The dashboard's sidebar shows one card per project: its registry alias with the full name underneath, counters in words and two labelled lanes that fill the card. (#143)

## 0.39.0

### Features

- Dashboard: the sidebar opens with a Runwright logo that leads to Overview, the menu entries have icons, each count has one meaning said on hover (needs a decision, running, active missions), and Overview starts with "Needs a decision". (#141)

## 0.38.0

### Features

- The dashboard's Insights page is now the Clinic: Capacity, plus a Doctor report fed by `~/.runwright/doctor.json` (written by `runwright doctor`, `setup`, `upgrade` and the monitor every `[monitor] doctor_interval_seconds`, default 600), with problems counted on the menu, in the status line and on the project. (#142)

## 0.37.0

### Features

- The dashboard speaks the director's run statuses: Running (with who is at work), Needs a decision (with who holds it), Parked, Done, Failed; `/api/runs` filters by `running` and `needs`, and `active` still works. (#140)

## 0.36.0

### Features

- The dashboard speaks English: every label, status word, empty state and tooltip, with English dates and numbers. (#139)
    Relative dates read "5 min ago" or "just now", costs "$1,234.50", and token counts are exact below 10,000 ("1,234").
    The first-mate and captains cost, shown as "pilotage" until now, reads "steering".

## 0.35.0

### Features

- The plugin ships default values (`philosophy/values.md`) that every agent reads; a stronger `values.md` adds to them, or replaces them with `off: true`, and `runwright doctor` says what a layer holds or inherits instead of `no philosophy`. (#136)

## 0.34.0

### Features

- The plugin's common practices are now philosophy rules that apply by set: list yours in `[philosophy] sets` (`tdd`, `bdd`, `ddd`, `clean-code`, `ux`; none by default, the reviewer always gets `clean-code` and the diagnoser `tdd`, and `runwright doctor` warns when an `AGENTS.md` names a set you do not list), the `tdd`, `bdd` and `clean-code` skills are gone, and a review names the rules a branch broke. (#129)

## 0.33.0

### Features

- The director's philosophy, which every agent applies: values, rules and meditations in markdown, layered plugin < ~/.runwright/philosophy/ < <project>/.runwright/philosophy/; rules are filtered by role, meditations are listed by moment, a stronger layer replaces or turns off an entry; the plugin ships nine meditations, runwright instructions prints the philosophy, runs record it in their fingerprint and doctor checks its structure. (#128)

## 0.32.0

### Features

- A role's method can be overridden or extended without touching its core: each skill splits into its core (SKILL.md) and its method (method.md); a layer's <role>.override.md replaces the method and <role>.extend.md adds to it (<role>.md is read as an extend); runwright instructions --role <role> [--project p] prints what a turn reads; doctor checks role files' names and headings. (#127)

## 0.31.0

### Features

- A run records the instructions it ran under: run_started carries the instructions fingerprint (one hash per instruction file, named by layer, and one for the set), and each version of a file is kept once in the base. (#126)

## 0.30.0

### Features

- Qualify studies and challenges an Opportunity as a product hypothesis and gives one verdict (pursue, reshape, not yet, drop, director decides), also posted as the label verdict:<verdict>. (#124)

## 0.29.0

### Features

- Rework: the director sets `rework` on an issue to replay the workflow that last ran on it, with their comments since that run; on a waiting run it answers the gate or the escalation. Add the option `rework` to the `Runwright Status` field (`runwright doctor` says so). (#118)

## 0.28.0

### Features

- Only director statuses trigger a workflow: a project adds its own with `[queue] director`, an issue entering one fires once (an Opportunity set back to `proposed` is qualified again), and a project's cell on an internal or unknown status is now refused (a plugin or machine cell on a status a project does not name is just unused for it). (#116)

## 0.27.0

### Features

- A Capability set `ready` now starts `frame` from its issue (its title and body are the request); the Capability is closed with `Framed into #…` once its features are published. (#117)

## 0.26.0

### Features

- One `[triggers]` table says which workflow the status of an issue starts, and `improve` is removed (#115)
      - A cell `"<status>.<Type>.<size>" = "<workflow>"` (`*` for any), layered plugin < machine < project < mission
        orders; the most specific cell wins, `""` starts nothing. Defaults: a `proposed` Opportunity starts `qualify`, a
        `ready` Bug `heal`, `tiny` and `small` `strict-quick`, `medium`, `large` and the rest `build`. A Task no longer
        beats its Size, and Size `tiny` and `large` have a real route. `runwright config --effective --issue N` and
        `runwright next` say which cell decided and from which layer.
      - One fact, `issue.triggered`, replaces `issue.ready` and `issue.to_qualify`, and `runwright next` now launches
        `qualify` too (the first-mate and the captain no longer run it by hand). A wrong cell is refused by `launch`,
        `next` and `config --effective`, and reported by `doctor`, `upgrade` and the monitor.
      - Breaking: a `[launch.by_type]` or `[launch.by_size]` in a machine or project config (flownest's
        `small = "quick"`) is refused with the cells to write instead, e.g. `"ready.*.small" = "quick"` in `[triggers]`.
        The `improve` workflow and its `proposal` gate are gone: use `build`. A parked or failed `improve` run is refused
        on resume with `launch build on #<n>`; its worktree is kept.

## 0.25.4

### Fixes

- The monitor and the runs use far less of the GitHub rate limit, and a rate limit no longer fails a run (#109)
    - The monitor reads GitHub every 120 s (`[monitor] github_interval_seconds`) instead of every 30 s, lists the open
      issues once per project per round, reads a mission's milestone every 300 s with a smaller query, and no longer
      reads an issue's owner again for a fact it already sent. Mailboxes and dead runs are still watched every 30 s, so
      `ci.*`, `pr.*`, `approved` and review facts can take up to 120 s more to arrive.
    - A rate limit is now transient: the GitHub adapter knows when it ends and refuses calls until then, the monitor
      pauses its GitHub round, and a run's action waits for a limit ending within `[github] rate_limit_wait_seconds`
      (900) and retries once; a further limit escalates `action.error` with the time to `retry`.
    - A run whose issue cannot be read at its first node escalates `issue.unreadable` (`retry` reads it again) instead of
      failing, and a launched run now records its owner (the dashboard showed "—").

## 0.25.3

### Fixes

- A commit the architect makes in the home repo while answering a question is now pushed, reviewed and merged (#110)
    When the consulted architect reports the home in `data.repos`, it joins the repos in play and merges before the
    code repos. `cleanup` also refuses (red) to remove a worktree holding commits that are on no remote and were never
    pushed: push or drop them, then `retry`.

## 0.25.2

### Fixes

- A GitHub outage (such as a rate limit) no longer crashes a run while it escalates, nor loses its `run.done` (#107)
    - An escalation whose owner cannot be read is journalled `undelivered` (shown as `to unknown`), the run stays
      `escalated`, and the monitor delivers it once GitHub answers.
    - A `run.done` that could not be sent keeps its message, and the monitor delivers it once (`run_done_delivered`).
      Those lost before this version are not resent.

## 0.25.1

### Fixes

- A release run whose push is refused no longer leaves an orphan tag: `main` and the tag are pushed atomically, and if `main` moved meanwhile the next release run releases the fragments (#101)

## 0.25.0

### Features

- Dashboard: **Workflows** is now one list of the runs of the chosen project (or all), active runs first and paginated by the server, with a live band, status/family/workflow filters and search; each run is named by its issue title. (#103)

## 0.24.2

### Fixes

- The shaping/building boundary is now a written rule in the `shape` skill and the product and architect roles: while shaping, no code, tests, config or own branch. (#70)
- The monitor no longer reads the mailbox of a closed captain, and a failing mailbox or tick step is reported without stopping the rest of the tick. (#74)
- A merge refused with "Base branch was modified" no longer escalates `action.error`: `merge` updates the branch and returns `base_modified`, and the shipped workflows retry it, twice at most. (#79)
      After `base_modified`, the run goes through `wait_ci` and `merge_gate` again (`frame` and `shape`, without CI, replay `merge`).
      A project workflow that does not handle `base_modified` escalates `merge.base_modified`.
      The signature of an `action.error` defect now carries the start of its message; defects closed under the old `action.error@<workflow>.<node>` signature no longer match.
- wait_ci returns ok for a pull request already merged on GitHub (for example merged by hand), instead of escalating `unknown_mergeable` after the grace delay (#84)
- `mission start` works from the first-mate's agent session (no more `consumer_fenced`), and a captain that cannot be opened is reported as a one-line refusal without leaving an active mission behind. (#85)
- publish pushes every repo in play, even outside the focus, and a remedy's `--repo` now replaces a focus already set (#89)
- A CI that starts and ends between two monitor ticks is reported again: each new wait on a pull request gets its `ci.*` fact once. (#95)
- A run that ends `done` now stops all the workers it started and closes its own terminal. A parked, failed or escalated run keeps its terminals, and so does the run terminal when `runwright run` was typed from somewhere else. (#96)
- `runwright mission close` now removes the captain (agent row, mailbox, terminal); `runwright setup` removes captains closed earlier, and a replaced machine terminal is closed (#97)

## 0.24.1

### Fixes

- An open interactive shaping no longer holds the dock or the upgrade, and `runwright abandon` gives it up; `abandon` also names the branches it keeps (#82)

## 0.24.0

### Features

- Capacity is now per workflow family: building and shaping each have their own lanes per project and per machine, checked at launch and resume, by `doctor`, and shown on the dashboard. (#73)
    Set `[capacity.building]` and `[capacity.shaping]` (`lanes`, `machine_lanes`); the old flat `[capacity]` is read as `capacity.building`.
    Shaping runs (`shape`, `frame`, `qualify`) now take a lane; the live `/runwright:shape` session takes none.
    `machine_lanes` is machine-only (default 10): in a project config or a mission's orders it refuses the launch.
    The dashboard shows the lanes in the sidebar and in the new Insights page.

## 0.23.0

### Features

- feat: a mission's programme lists every issue of its milestone from the start, with or without a run, and progress counts on that list (#72)

## 0.22.3

### Fixes

- `merge` waits for GitHub to settle a pull request's mergeability (up to `[ci] grace_seconds`) instead of escalating `action.error` on a clean pull request; a conflict found at that point follows the `conflict` route. (#52)

## 0.22.2

### Fixes

- `runwright resume` gives each unit of a failed run its full question rounds again, instead of escalating `<node>.loop` on the first new question. (#60)

## 0.22.1

### Fixes

- Default issue field names are now `Runwright Status`, `Runwright Size` and `Runwright Trust`: GitHub refuses the colon of the former defaults. A `[fields]` override added to work around it can be removed. (#68)

## 0.22.0

### Features

- The dashboard's run graph draws a multi-repository run as one lane per repository: lanes fork before the per-repository nodes and join after them, and each box shows that repository's own state, passes and loop-backs. Single-repository runs are unchanged. (#67)

## 0.21.2

### Fixes

- `runwright abandon` no longer crashes when a worktree of the run is already gone: it removes the others, marks the run abandoned and names any worktree it could not remove; the `cleanup` action also ignores a worktree already removed. (#49)

## 0.21.1

### Fixes

- The merge gate no longer opens while a pull request of the run is red, conflicting or without any check. (#65)
    `wait_ci` checks every pull request in play, and a conflicting one goes to a new `resolve` node (build, heal,
    improve, quick, strict-quick) where the developer merges the default branch.
    **Action needed for projects without CI:** set `[ci] required = false` (or `ci_required = false` on a `[[repos]]`
    entry), otherwise the run escalates `wait_ci.no_checks`. Custom workflows get no `resolve` node and escalate
    `wait_ci.conflict`.

## 0.21.0

### Features

- Issue fields are now `Runwright: Status`, `Runwright: Size` and `Runwright: Trust` (configurable in `[fields]`), sizes are words, and the status says who must act. (#61)
    Status adds `to-approve` (replaces `review`), `approved` (the director's yes to the waiting gate) and `blocked`. Sizes are `tiny`, `small`, `medium`, `large`; `[launch.by_size]` keys and `--size` use them.
    `size`, `trust` and `mode` are no longer written to or read from the issue block.
    Action needed: create the new fields (`/runwright:init-project`), then `runwright dock`, `runwright migrate-fields --project <p>`, `runwright sail`. Update any `[queue] field`, `[queue] review` or `[launch.by_size]` S/M override. Old fields are not deleted for you.
    Migrate before sailing: until then, a size or trust held only in the old fields or the issue block is ignored. A renamed field must exist before migrating.

## 0.20.3

### Fixes

- Start the first-mate and captain sessions with Remote Control, named after their mailbox; turn it off with `[agents] remote_control = false`. (#62)

## 0.20.2

### Fixes

- A relay worker's answer or question that nobody is waiting for is logged and ignored (an answer is kept as late) instead of crashing the run, so a run stuck on this crash can be resumed. (#58)

## 0.20.1

### Fixes

- A pending question is no longer lost: a re-ask starts no second worker, a `blocked` report waits for the answer, and a late answer is kept on the open escalation. (#56)

## 0.20.0

### Features

- Opportunities are qualified asynchronously, from filing to a verdict on the issue. (#53)
    - `runwright file-issue` files every type (Bug, Task, Feature, Capability, Opportunity, Spike); without `--observation-file` the text is kept verbatim.
    - New `qualify` workflow (product and architect), new queue status `qualified`, size `L`. An existing field lacking these options needs them added by hand.
    - The monitor sends `issue.to_qualify` for each `proposed` Opportunity; a shaping launched on an Opportunity closes it when it publishes.

## 0.19.2

### Fixes

- A remedy other than `send_back` that carries `--node` is now refused with a pointer to `send_back`, instead of silently replaying the current node (#23)

## 0.19.1

### Fixes

- After a node reports again (e.g. a send_back to `propose`), `comment_report` posts that new report, not an older one from a later node. (#40)

## 0.19.0

### Features

- A parked run can be resumed by hand: `runwright resume` takes it back to its node (with `--instruction`), `next` resumes it instead of launching, `launch` refuses to start over it, the new `runwright abandon` gives it up, and `status` lists the parked runs. (#41)

## 0.18.1

### Fixes

- Fix: escalations and facts sent to the first-mate are no longer hidden once 100 acknowledged messages sit unread in Orca; `runwright check` and the monitor see them again. (#46)
    `runwright doctor` now warns when acknowledged mail is still unread in Orca, with the last error if marking it read failed.
    On the first check after upgrading, mail that was hidden until now is delivered at once.

## 0.18.0

### Features

- New built-in workflow `strict-quick`: a quick validated by a reviewer against the issue before it is published. It is now the default for Size S issues; set `[launch.by_size] S = "quick"` in a project's config to keep the bare quick, and add `strict-quick` to a mission's allowed `workflows`. (#20)

## 0.17.2

### Fixes

- The test suite closes every SQLite store it opens, so a stray `ResourceWarning` no longer makes a CLI test fail at random on CI. (#43)

## 0.17.1

### Fixes

- Without `[[repos]]`, the single repo is now named after the GitHub repository of `project`, not after the clone's folder (the folder name is only used when `project` is empty). (#36)
    Runs already launched under the folder name keep that key until they end. Issue blocks `repos = [...]` that name the folder must now use the repository name.

## 0.17.0

### Features

- Dock the machine before an upgrade: `runwright dock [--park-gated]` and `runwright sail`. (#35)
    While docking, nothing new starts and live runs finish; the first-mate says when the machine is docked.
    `runwright upgrade` with live runs now docks the machine, and sails it once the upgrade succeeds.
    `runwright status` and the dashboard (banner, Dock and Sail buttons, mission tags) show the state.

## 0.16.0

### Features

- `runwright doctor`: a read-only health check of the machine and of each registered project, also printed at the end of `runwright setup` and `runwright upgrade`. (#19)

## 0.15.1

### Fixes

- Publishing pushes the worktree's HEAD to the run's branch, not the local branch of that name, which could be stale when Orca had suffixed the worktree's branch. (#29)

## 0.15.0

### Features

- `runwright mission reload` re-reads a milestone's orders into the active mission without restarting it, and `runwright tell` drops a note in the mailbox of the first-mate or of a captain. (#18)

## 0.14.0

### Features

- New read-only `runwright journal <run>` command: prints the events of a run, one line each, filtered with `--node`, `--kind` and `--last`, whole with `--full`. (#17)

## 0.13.1

### Fixes

- A run no longer spins in its wait loop once it has applied a message: acknowledging a message now also marks it read in Orca, and messages read along with it are kept until acknowledged. (#28)

## 0.13.0

### Features

- `runwright next` says when a launch falls back to the default workflow (on its line and as a `workflow_defaulted` event in the run's journal), and the new `[launch] fallback = "refuse"` makes such an issue wait instead. (#16)

## 0.12.1

### Fixes

- `merge` brings a late branch up to date by merging the default branch into it and pushing without force, instead of rebasing: a conflict resolved in a merge commit is kept, and the pull request can be merged. (#24)

## 0.12.0

### Features

- `runwright config --effective` shows every effective config value with the layer it comes from and the values it overrides; with `--project` and `--issue N`, it also shows the workflow, trust level and gates a launch would resolve and why, or what the live run froze. (#15)

## 0.11.0

### Features

- At the `merge` gate, a submitted review asking for changes on the pull request sends the run back to `code` with the review and its inline comments: "Request changes", or, on your own pull request, a "Comment" review starting with `/revise`. (#12)

## 0.10.3

### Fixes

- An `answer` remedy without `--answer` is now refused, and a reply that cannot be delivered no longer kills the run: the escalation is sent back to its owner (#14)

## 0.10.2

### Fixes

- `wait_ci` no longer reads a new pull request's empty check list as "no CI": it reads again during a grace window (`[ci] grace_seconds`, 60 by default) before letting the merge proceed (#7)

## 0.10.1

### Fixes

- The default trust level is now `review`, not `full`: the merge waits for the director. (#10)
    Behaviour change for every project that relied on the default: set `[trust] default = "full"` in
    `.runwright/config.toml`, or the issue's `Trust` field, to merge without the director. `runwright file-issue
    --trust full` is now refused unless the project's default is `full`.

## 0.10.0

### Features

- New `improve` workflow for small evolutions: the architect proposes the behaviour and public surface on the issue, the director agrees it (`proposal` gate, asked in `review` and `supervised` trust), then code, proof and validation to a merged pull request. (#6)
    A `Task` issue now goes to `improve` instead of `quick` or `build`; set `workflow = "build"` in its block when it needs a full plan.

## 0.9.1

### Fixes

- `quick` now waits for the pull request's CI before merging: a red CI goes back to the developer once, then escalates; a repo without CI passes straight through (#5)

## 0.9.0

### Features

- Parallel runs of a project no longer have to share ports: each live run gets its own slot and port range. (#3)
    The proof receives `RUNWRIGHT_RUN_SLOT`, `RUNWRIGHT_PORT_BASE` and `RUNWRIGHT_PORTS_PER_RUN`, and workers are told to
    export them. Configure the range with `[runs] port_base` and `ports_per_run`. A project must map its own ports onto
    these variables to benefit.

## 0.8.2

### Fixes

- The plugin is installed from GitHub: the marketplace is `runwright` (`claude plugin marketplace add bdridi/runwright`, then `runwright@runwright`), replacing the local `runwright-local`. Machines installed from the clone switch once (see README, Install).

## 0.8.1

### Fixes

- The dashboard's Missions page lists the missions and shows one at `#/missions/<id>`; a run's mission tag links to its mission. (#1)

## 0.8.0

The healing loop: Runwright fixes its own defects (and a project's bugs) with Runwright, and every gate follows the
trust the director gives a run.

- **Trust replaces modes.** A run's trust level sets its gates: `full` (nothing waits), `review` (the merge waits for
  the director), `supervised` (every gate waits), or a project's own level (`[trust.<level>]`). The most precise
  policy wins: `"<workflow>.<gate>"`, then `<gate>`, then `"*"`. Resolved once at launch and frozen in the run
  (`trust`, `gates`): issue field `Trust` (or `trust =` and `gates = {...}` in its block), else the mission's orders,
  else `[trust] default`. `runwright launch --trust` and `--gate merge=ask` only tighten, and so does a role's report
  (`data.gates`): only the director loosens, on the issue or in the config. `--mode` is gone; the older `Mode` field,
  `mode =` in a block and the runs saved before 0.8.0 are read again (`assisted` -> `supervised`, `autopilot` ->
  `full`). A `revise` remedy now carries its instruction to the node that resumes.
- **A `merge` gate** in `build` and `quick`. When it waits, the monitor marks the issue `review` in the queue, and the
  director's merge of the pull request on GitHub is their yes: the monitor approves the gate.
- **The `heal` workflow** and the **diagnoser** role: diagnose (qualify, reproduce with a test committed red, root
  cause, remedy; the report goes on the issue), gate `diagnosis`, remedy (developer), proof, retest and validate
  (reviewer replays the reproduction), pull request, gate `merge`. `not_reproduced` and `not_a_bug` end with the
  report on the issue. A Bug issue goes to `heal` (`[launch.by_type]`).
- **`runwright file-issue`**: the first-mate and the captains file the defects they see (in a project with
  `--project`, in Runwright with `--runwright`), never fix them. Signature `<cause>@<workflow>.<node>` (from the
  run's last escalation, or given), deduplicated: open -> a comment, closed -> reopened as a recurrence (or "upgrade"
  when the fix shipped after the version that saw it). Fixed template, the run's version, node, escalation and
  journal attached, labels `runwright:defect` and `filed-by:<agent>`. The queue state comes from the project's
  `[queue] file_as` (`proposed` by default; Runwright's own config sends a Bug `ready`), with a daily breaker
  (`[defects] daily_ready`). The monitor's `probe_defects` sends `defect.recurred` to the first-mate when a closed
  defect's signature shows up again on a version that has its fix.
- **Instructions per role**: `~/.runwright/roles/<role>.md`, then `<project>/.runwright/roles/<role>.md`, cited in
  every turn's prompt and read by the first-mate and the captains on each wake.
- **The queue field is `Runwright status`** (proposed, ready, running, review), with `Trust` beside it. The GitHub
  adapter creates `Runwright status`, `Trust` and `Size` on the repo owner the first time it sets a missing one.
  `runwright migrate-fields --project <p> --status-from "Ballet status"` copies an older queue (and `Mode`) once the
  fields exist; setting `running` or `review` never stops a launch.
- **Release on merge**: a pull request adds `changes/<fix|feat>-<issue>-<slug>.md` instead of editing the version;
  the `release` GitHub workflow turns the fragments into the next version, tags it and publishes the release. A
  `tests` workflow runs the suite on every pull request.
- **Runwright is a Runwright project** (`.runwright/`: proof, trust `review`, instructions for the diagnoser and the
  developer). Release notes and the plugin's documentation are written in English from now on.

## 0.7.0

La page Mission du dashboard montre le programme : ce que la préparation a produit et où en est chaque issue.

- **L'objectif en tête** : le titre du milestone, puis l'objectif des ordres avec sa cible. Ce qui précède le premier
  « : » ou « ( » est en très gras. Les ordres complets sont repliés en bas de la carte.
- **Le voyage** : une fusée part de la Préparation et va vers l'Objectif. Chaque issue du programme est une escale,
  les terminées d'abord, et la fusée est à « issues terminées / issues du programme ». Elle repart de sa dernière
  position quand l'avancement change. L'animation est coupée si le système demande de réduire les mouvements.
- **Deux phases, Préparation et Navigation**, d'après la famille des workflows (`shaping`, `building`). La Préparation
  liste les runs de shaping de la mission, avec un lien vers leur page. La Navigation est le programme : une ligne par
  draft (son issue une fois publiée, ses bloquants, le run building qui la porte et son nœud), plus chaque issue
  ajoutée en route par le captain dès qu'un run building est lancé dessus. Tout se lit dans la base : le dashboard
  n'appelle pas GitHub (`runwright/dashboard/programme.py`).
- **L'avancement compte des issues, plus des runs** : `progress` de `/api/missions` vaut issues terminées (un run
  building `done`) sur issues du programme. La réponse gagne `objective`, `phases` et `programme`.
- **L'aboutissement d'un shaping** : la page d'un run frame ou shape finit par ses drafts, l'issue publiée de chacun et
  où en est sa construction (`outcome` de `/api/run/<id>`).
- **Un shaping lancé par le captain entre dans sa mission** : `runwright launch` sur une requête, appelé par le captain
  de la mission active, rattache le run à la mission. Ses escalades et son `run.done` vont au captain (avant, ils
  allaient au first-mate), et les ordres s'appliquent : le workflow doit être autorisé, le budget compte.
  `routing.owner_of` prend le `mission_id` du run. Un frame lancé avant cette version est retrouvé par le dashboard
  grâce au milestone de ses drafts.

## 0.6.5

Le monorepo (specs, contrat et code dans le même repo), avec le même workflow `build`.

- **Un repo home seul est aussi le repo de code** : un projet à un seul repo marqué `role = "home"` escaladait
  `repos.unknown` après le plan quand l'issue ne nommait pas ses repos (`scope.code_repos` excluait toujours le home).
  Il est maintenant joué comme l'unique repo de code. En multi-repo, rien ne change.
- **Le plan et le code partagent le worktree** : `home_worktree` ouvre le worktree du repo, le nœud `worktree` le
  réutilise ; l'architect, le developer et le reviewer y travaillent sur la même branche, le contrat et le code partent
  dans une seule PR.
- **Le skill architect traite le monorepo** : la section du repo garde ses tâches (jamais « nothing to do ») ; une
  tâche « synchroniser le contrat » n'existe que si le repo en contient une copie, avec la commande de son `AGENTS.md`.

## 0.6.4

Un contrat entre repos (écrit dans le home, copié dans les repos de code) arrive sur `main` dans le bon ordre, sans copie
à la main. Vu sur un build de Flownest : les copies avaient été faites depuis une branche non mergée. Le moteur n'en sait
rien : tout passe par le workflow `build` et les skills.

- **Le plan s'écrit dans le worktree du home** : `build` commence par `home_worktree` (action `worktree` hors
  `for_each`, sur le repo home) et finit par `home_cleanup`. L'architect ne travaille plus dans le dossier du home sur
  la branche checkoutée par le director. Si le plan met le home en jeu, le nœud `worktree` réutilise ce worktree.
- **L'architect écrit le contrat, seul** : il le commite dans le worktree du home, ajoute le home à `data.repos`, lui
  donne une section sans tâche, et met « synchroniser le contrat » en tâche 1 de chaque repo qui le copie, avec la
  commande du repo (citée dans son `AGENTS.md`). Le contrat n'est plus une « owner action ». Tout ce qu'il commite
  dans le home exige le home dans `data.repos`, sinon le worktree est retiré en fin de run avec ses commits.
- **Le developer ne touche jamais un contrat ni sa copie à la main** : il lance la commande de synchro du repo quand
  le plan le demande ; une section sans tâche (le home) se rend `done` sans commit.
- **L'ordre de merge est celui de la config** : le home en jeu joue tout le cycle (tour de code vide, sa propre
  `proof`, PR, review, CI, merge) avant les repos de code, et `for_each` s'arrête au premier échec. Côté projet : une
  commande de synchro par repo de code (branche du même nom dans le clone du home, sinon `origin/main`), la même
  vérification en CI, et une clé `proof` sur le repo home.

## 0.6.3

Le dashboard, plus lisible et plus calme.

- **Une sidebar des projets** remplace la liste déroulante : « Tous les projets » puis chaque projet, avec une pastille à sa couleur et ses signaux, les runs en cours (jaune) et les escalades ouvertes (orange). En bas : la santé, le thème, l'horloge et la version du plugin qui sert le dashboard (`plugin_version` dans `/api/overview`). Sur téléphone, elle devient le bandeau du haut et les projets une rangée de pastilles.
- **Une couleur d'accent** (indigo) marque l'onglet, le sous-onglet et le projet actifs, et les liens. Les chiffres de la vue d'ensemble prennent la couleur de leur sens quand ils ne sont pas nuls : runs vivants, escalades, missions actives.
- **Le rafraîchissement ne reconstruit plus la page** : le temps relatif (« il y a… », durées des runs vivants) est mis à jour à part, chaque seconde ; le graphe d'un run garde ses nœuds tant que sa structure ne change pas (le nœud courant continue de clignoter) ; les défilements vertical et horizontal sont gardés.

## 0.6.2

Le défaut D6 du build #44 de Flownest (`proof`, `publish` et `review` rendaient `ok` en 2 ms sans rien exécuter).

- **Un run se joue avec la config de son projet, d'où qu'on le lance** : `runwright run` et `runwright resume` chargeaient la config du dossier courant. Un run repris par le first-mate (qui vit dans `~/.runwright/`) s'ouvrait dans ce dossier, ne connaissait pas les repos du projet, et ses nœuds `for_each` n'avaient aucune unité à jouer. Ils lisent maintenant la config du projet du run dans le registre de la machine (`[projects.<alias>]`), et `resume` ouvre le terminal dans le dossier du projet.
- **Un nœud `for_each` sans repo à jouer escalade** (`repos.unknown`, avec les repos en jeu et ceux de la config) au lieu de rendre `ok` sans rien faire.

## 0.6.1

- **Les messages d'avant le renommage sont encore lus** : un message Orca dont l'en-tête dit `"adze": "message"` (écrit par 0.5.x, encore dans une boîte au moment de la migration) était lu comme un message natif d'Orca, et perdait son type (escalade, rapport, fait). Il est relu comme avant. Vu en migrant la machine de Flownest.

## 0.6.0

Adze devient **Runwright**, et une nouvelle version s'installe en une commande.

- **Le renommage, partout** : le plugin `runwright` (marketplace `runwright-local`), le paquet `runwright/`, la commande `runwright`, les skills `/runwright:…`, `~/.runwright/` (base `runwright.db`), `.runwright/` dans les projets, les variables `RUNWRIGHT_*` (`RUNWRIGHT_CALLER`, `RUNWRIGHT_HOME`, `RUNWRIGHT_DB`, `RUNWRIGHT_FAKE`, `RUNWRIGHT_WORKER`), les branches `runwright/…` et le bloc ```` ```toml # runwright ````. Un bloc ```` ```toml # adze ```` d'une issue ou d'un milestone déjà publié est encore relu, et réécrit sous le nouveau nom. Rien d'autre ne relit l'ancien nom : la machine et les projets se migrent à la main (voir le README, *Migration depuis adze*).
- **Le lanceur `~/.local/bin/runwright`** (`bin/runwright-launcher`) remplace le lien vers un worktree tenu à la main : il exécute le `bin/runwright` de la version la plus haute du plugin que Claude Code a installé (`~/.claude/plugins/cache/*/runwright/<X.Y.Z>/`, ordre numérique, `CLAUDE_CONFIG_DIR` honoré, nom du marketplace indifférent). Le CLI et les skills viennent donc de la même copie. Il ne remplace qu'un lien symbolique ou un fichier qui porte son marqueur.
- **`runwright upgrade`** : après `/plugin update runwright@runwright-local`, une commande passe la machine sur la nouvelle version. Refusé depuis une session d'agent (`RUNWRIGHT_CALLER`), et tant qu'un run vit (pas de `--force` : un worker lancé avant parlerait à un code plus récent que son run). Pose `~/.runwright/upgrade.lock` (`launch` et `resume` refusent tant qu'il existe, retiré même en cas d'erreur), réinstalle le lanceur, note la version dans `~/.runwright/version`, relance le dashboard puis le monitor dans leurs terminaux (Ctrl-C puis la commande) et finit par les notes de release entre les deux versions. Sur la même version : `already on X`, le lanceur est rafraîchi, rien d'autre.
- **Notifier sans redémarrer** : le first-mate et les captains des missions actives reçoivent le fait `runwright.upgraded` (`from`, `to`, `notes`, `reload`, `skills`) ; le monitor les réveille, ils rechargent leur skill et leur charte, disent une ligne au director et ne relancent rien.
- **`runwright upgrade --restart-sessions`**, quand une notification ne suffit pas (un skill renommé, un prompt changé, comme ici) : au lieu de notifier, ferme le terminal du first-mate et de chaque captain actif et en ouvre un neuf avec la commande du premier lancement. Session neuve : la conversation est perdue. Port Orchestrator : `close_terminal` et `restart_in_terminal`.
- **Le dashboard a son terminal** : `runwright setup` l'ouvre dans `~/.runwright/` comme le monitor (il s'était arrêté seul, lancé détaché). Ni réveillé ni compté comme anormal.
- **Le skill `/runwright:upgrade`**, à lancer depuis la session du director : mettre à jour le plugin dans Claude Code, `runwright upgrade`, rapporter ses lignes telles quelles, et sur un refus dire quoi faire sans forcer.
- **La première installation en trois gestes** : ajouter le marketplace, installer le plugin, `/runwright:setup` ; sans `runwright` dans le `PATH`, le skill lance la copie du plugin (`${CLAUDE_PLUGIN_ROOT}/bin/runwright setup`), qui installe le lanceur.
- **Le README** explique le fonctionnement, l'installation, l'upgrade et la migration depuis adze.

## 0.5.5

Défauts relevés sur le build #44 de Flownest (2026-12-01).

- **Relancer un worker de chat ne tue plus le run** : un worker sans terminal (`structworker_…`) refuse `terminal send` ; le nudge passe alors par `orchestration send --to dispatch:<id>`.
- **`adze resume` relit la boîte du run** : la Run Orca restait liée au terminal qui l'avait créée, et le nouveau terminal était refusé (`consumer_fenced`). À l'ouverture d'une boîte de run déjà connue, le process la rattache à son terminal (`orchestration run-use`). Un rapport arrivé pendant que le moteur était mort est donc lu à la reprise (il restait dans la boîte, lue sans être vidée).
- **`adze progress --run <id> --unit <clé> "<texte>"`** : un worker dit ce qu'il attend (Docker, une base, un long build) ; la note remet à zéro son délai de silence (pas de relance pendant qu'il attend la machine). Le prompt des workers le demande avant une étape longue.
- **`adze status` dit quels workers un run attend** : depuis combien de minutes ils n'ont rien dit, et leur dernière note de progrès.

## 0.5.4

- **Le dashboard ne saute plus tout seul** : un run vivant écrit sans cesse dans la base, et toutes les 3 secondes la page entière était réécrite (le défilement se recalait, l'animation du nœud en cours repartait de zéro). Désormais la page n'est pas touchée quand son contenu n'a pas changé, et, quand il change, le défilement vertical et celui de la scène sont gardés ; il ne revient en haut que lorsqu'on change de page.

## 0.5.3

- **Le graphe d'un run reprend le style de la Scène de Ballet** (0.5.2 l'avait dessiné en Mermaid, de haut en bas, avec toutes les transitions) : de gauche à droite, des cartes à icône, des flèches courbes, `×N` sur les passages répétés. Seul le scénario nominal est tracé d'avance (grisé, en pointillé tant qu'il n'est pas pris) ; un retour (arche rouge `retour ×N`) ou une escalade (carte sous le nœud d'où l'on part, avec sa cause) n'apparaissent que s'ils ont eu lieu. Le nœud en cours est cerclé d'orange qui clignote, un nœud bloqué de rouge ; un nœud `for_each` liste ses repos (`✓` `●` `○`). La scène s'ouvre centrée sur le nœud en cours et garde son défilement d'un rafraîchissement à l'autre.

## 0.5.2

- **Le graphe d'un run dessine tout le workflow dès le départ** : les nœuds à venir sont grisés, les faits en vert, le nœud en cours a un fond orange et un contour orange qui clignote (rouge fixe si le run est escaladé ou en échec) ; les flèches déjà prises sont en orange et les boucles portent leur plafond (`red · max 2`). Un nœud `for_each` liste ses repos avec leur état : `✓` fait, `●` en cours, `○` à venir. Le dessin vient du YAML du workflow (`dashboard/flow.py`, champ `flow` de `/api/run/<id>`) ; sans lui, la page garde l'ancien graphe des nœuds parcourus.
- **Le journal dit le repo** : les événements `worker_started`, `worker_report` et `action_result` portent `repo` (« Worker lancé (developer) sur shop-web »). Les runs d'avant ne l'ont pas.

## 0.5.1

- **La page Coûts, deux onglets** (comme Workflows) : *Runs*, le Box Office (couverture, dépensé, réponses et coût d'une réponse, part du cache lu, par jour sur 30 jours, par workflow avec médiane, moyenne et max des runs finis, distribution des runs finis, par rôle, par modèle, tokens par type, shaping par mode, les dix runs les plus chers) et *Pilotage* (total et part du tout, par agent, par jour, tokens par type). Le sélecteur de projet filtre les runs et les captains ; le first-mate, qui sert la machine, reste compté. API `/api/costs?project=`, module `dashboard/box_office.py`.
- **Le budget des missions** : la sonde `probe_budgets` du monitor tient `spent_usd` (les runs de la mission et son captain) ; le captain reçoit `mission.budget_warning` à 80 % et `mission.budget_spent` au budget, une fois chacun ; `adze launch` refuse tout nouveau run d'une mission qui a dépensé son budget. Le skill `captain` dit quoi faire.
- **Le quota de Claude** : `adze statusline` note les fenêtres de 5 h et de 7 jours (`~/.adze/capacity/claude.json`) et chaîne la statusline de l'utilisateur (celle d'Orca continue) ; le first-mate et les captains sont lancés avec (`--settings`). Jauge dans la vue d'ensemble et sur la page Coûts, marquée « à confirmer » au-delà de 45 minutes. Module `quota.py`.

## 0.5.0

Les coûts mesurés (la table `costs` existait, rien ne l'écrivait).

- Le monitor chiffre les journaux de Claude Code (`~/.claude/projects`, `[costs] transcripts`) à chaque tour, sans toucher au moteur : sonde `probe_costs`, modules `costs.py` (à qui appartient une session), `transcripts.py` (lire les journaux), `pricing.py` (le tarif de l'API, repris de la V1).
- Chaque journal est rangé une fois par son premier prompt : un worker (`--run <id> --unit <clé>`, son rôle), le pilotage (`first-mate`, `captain:...`, sans run), une session `/adze:shape` (chaque run ouvert par `adze workspace` y a sa tranche, du `publish` précédent au sien), ou étranger (jamais relu). Un journal qui grandit est rechiffré ; ses sous-agents comptent avec lui.
- Le coût d'un run vivant monte tour après tour.
- En dollars, équivalent au tarif de l'API, avec les tokens par type : entrée, sortie, cache lu, cache écrit ; un modèle sans prix connu garde ses tokens, sans dollar.
- Base en version 2 : `costs` refaite (source, run ou agent, unité, nœud, rôle, modèle, jour, tokens par type, dollars, réponses) et `cost_sessions` (chaque journal vu, son propriétaire, son instant) ; `replace_costs` remplace `add_cost` ; `first_run_at`.
- Dashboard : la vue d'ensemble montre aujourd'hui / 7 jours / 30 jours / depuis le début, dont le pilotage ; le détail d'un run donne son coût par nœud, rôle et modèle (réponses, entrée, sortie, cache lu, cache écrit) ; le pilotage est un poste des coûts par workflow.

## 0.4.4

- Adapter Orca : toute commande d'orchestration qui nomme son appelant (`--from`, et désormais `--terminal` de `check`) part sans l'identité de la session agent qui lance adze ; `adze check --as first-mate` depuis une session agent n'est plus refusé (`consumer_fenced`).

## 0.4.3

- Le terminal d'une boîte nommée (`first-mate`, captain) naît dans le dossier du fichier des boîtes (`~/.adze/`) et non plus dans le dossier d'où l'on lance `adze setup`.

## 0.4.2

- Le registre des projets de la machine : `[projects.<alias>]` (`project` = le repo GitHub des issues, `path` = le dossier du projet) dans `~/.adze/config.toml`, à la place de la liste `projects = [...]`.
- Une commande qui nomme son projet (`--project`) trouve son dossier dans le registre (sa config, ses `.adze/workflows/`) ; `--project-dir` y déroge, le dossier courant reste le repli.
- Le monitor sonde les projets inscrits avec la file (`[queue]`) de la config de chacun, lue dans son dossier, et non plus avec celle de son propre dossier.
- `adze setup` inscrit `~/.adze/` dans Orca comme dossier (port `open_folder`) et y ouvre les terminaux du first-mate et du monitor, qui sont ceux de la machine et non plus du projet d'où l'on lance le setup.
- Les tests ne lisent plus la config de la vraie machine (`ADZE_HOME` isolé).

## 0.4.1

- Adapter Orca : une commande qui nomme son appelant (`run-create --from <terminal>`) part sans l'identité de la session agent qui lance adze (`ORCA_AGENT_SESSION_ID`…) ; `adze setup` lancé depuis une session agent (le skill `/adze:setup`) n'est plus refusé par Orca (`consumer_fenced`).
- Une boîte nommée dont la Run Orca n'a pas pu naître ferme son terminal au lieu de le laisser orphelin ; un nouvel essai n'empile plus les terminaux.

## 0.4.0

- La file `[queue]` (`field`, `proposed`, `ready`, `publish_as`, `in_progress`) : le passage de `proposed` à `ready` est le seul déclencheur du building ; un projet change le champ (`field = "Ballet status"`).
- `publish_issues` pose `publish_as` (`proposed` par défaut, `ready` si `context["publish_as"]` ou la config le dit) sur chaque issue publiée.
- Port codeHost `issues_with_field(project, field, value)` : GitHub (GraphQL paginé, repli sur le label `<champ>:<valeur>`) et fake.
- Sonde du monitor `issue.ready` (un appel par projet et par tour, projets des runs plus `projects` de la config machine), une fois par issue et par essai ; `issue.unblocked` porte désormais sur les issues `ready`.
- `adze next` lance les issues `ready` sans run vivant ni terminé (et non plus celles publiées par un run) ; pose `in_progress` si la config le définit.
- Le run tient dans son budget (`tests/test_engine_budget.py` : 500 lignes de code pour `engine`, `units`, `escalations`, `finish`, lignes de 120 caractères, une instruction par ligne), 595 lignes avant, 445 après : un seul chemin pour les unités, une table remède → effet, l'escalade construite en un seul endroit ; un rapport ou une question n'est plus apparié que par la clé `unit` (plus par l'expéditeur ni par « l'unique unité »), l'owner `director` de la cause `integrity`, que rien n'émettait, disparaît.
- Skills `first-mate` et `captain` : `adze next` à `issue.ready` / `issue.unblocked` ; à `run.done` d'un shaping, rendre compte des issues `proposed` en attente du director.
- Shaping interactif hors moteur : `adze workspace "<sujet>"` (branche, worktree, run `shape` en mode `interactive` sans processus) et `adze publish <id> --drafts drafts.json` (push, PR des specs, merge, issues, nettoyage ; journalisé comme un run, relançable après une erreur) ; modules `adze/workspace.py` et `adze/publish.py`, le moteur ne change pas.
- Skill `/adze:shape` : la session du director cadre avec le product en direct, prend l'avis de l'architect par un sous-agent Claude, publie ; `/adze:launch` y renvoie pour l'interactif.

## 0.3.0

- Du shaping au building : un run qui finit (`done`, `parked`, `failed`) envoie le fait `run.done` à son propriétaire, avec `published` (clé -> numéro) ; un envoi qui échoue est journalisé (`run_done_undelivered`) et ne change pas l'issue du run (`adze/finish.py`).
- La règle de lancement : `[launch.by_size]` (`S = "quick"`, `M = "build"`), `workflow = "..."` dans le bloc de l'issue y déroge ; `launch.workflow_for(issue, config)`.
- `adze next --project <p> [--issue N ...]` : lance les issues publiées en attente (ou celles données) par la règle, une ligne par issue (`launched <run> (<workflow>)` ou `waiting: <raison>`) ; en mission, seulement le milestone et son captain (`adze/building.py`).
- Sonde du monitor `issue.unblocked` : une issue publiée, sans run, dont les bloqueurs viennent de se fermer, est signalée une fois à son propriétaire.
- Les skills `first-mate` et `captain` appellent `adze next` à `run.done` et `issue.unblocked`.
- Le shaping en worktree : `shape` et `frame` jouent `worktree` → rôles → `push` + `open_pull_request` (PR des specs) → gate `ready` → `merge` → `publish_issues` → `cleanup` ; branche `adze/shape-<issue ou id court>-<slug>` ; en shaping, `scope.resolve_in_play` rend le seul repo home.
- Plus de numéros inventés : le fichier d'une feature est `features/<slug>.md`, le draft porte `spec`, `publish_issues` lie la spec dans l'issue et garde `published` (key → numéro).
- `merge` met la branche à jour (rebase sur la branche par défaut, `push --force-with-lease`) ; un conflit rend `conflict`, que les quatre workflows escaladent (`merge.conflict`).

## 0.2.0

- Multi-repo en building : les repos d'une issue (`repos = [...]` de son bloc, corrigés par le plan de l'architect, sinon l'unique repo de code, sinon escalade `repos.unknown`) ; un repo `role = "home"` sert au shaping et au plan.
- Un état par repo (`context["repos"][<nom>]` : branche, worktree, PR, URL de la PR) à la place de `branch`/`worktree`/`pr` à plat ; PR ouverte dans le repo GitHub du repo (clé `project`).
- `build` et `quick` jouent `worktree`, `code`, `proof`, `publish`, `review`, `wait_ci`, `merge`, `cleanup` par repo (`for_each`) ; `build` planifie avant les worktrees.
- Ne rejouer que le repo fautif (`focus`) ; remèdes `retry` / `send_back` avec `--repo`.
- `for_each` rend le résultat commun des repos (`done`, `approved`…) au lieu de `ok`.
- Nouveaux modules `scope.py` (logique pure des repos) et `units.py` ; le moteur reste sous 500 lignes.
- `adze setup` (`adze/machine.py`) : crée `~/.adze/`, ouvre la boîte et le terminal du first-mate et celui du monitor (sauf s'ils sont vivants), les inscrit en base ; `/adze:setup` l'appelle au lieu d'étapes manuelles.
- Une escalade non livrée ne tue plus le run : il reste `escalated`, l'événement porte `undelivered: true` et l'erreur ; le monitor la relivre une fois dès que l'envoi passe (`escalation_delivered`). Nouveau module `escalations.py`.
- Reprise d'un run `failed` : `adze run <id>` le remet sur son dernier nœud (et renvoie l'escalade d'un gate) ; `adze resume <id>` l'ouvre dans un terminal, avec les garde-fous de `launch`.
- Le monitor garde le terminal que `setup` a inscrit pour lui.
- `publish_issues` écrit `repos` et `size` dans le bloc de l'issue ; `launch` lit `mode` dans ce bloc ; le monitor suit la PR de chaque repo.

## 0.1.0

- Contrat d'architecture (`docs/architecture.md`) et trois ports (`codeHost`, `orchestrator`, `eventStore`), chacun avec un adapter `fake`.
- Parseur du sous-ensemble YAML (`yamlish.py`, blocs indentés, erreurs avec numéro de ligne) et validation des workflows.
- Moteur (`engine.py`, sous 500 lignes) : un run exécute un workflow, sauvegarde après chaque pas, reprend sur son état, relaie les questions entre rôles, relance un worker silencieux, escalade avec une cause typée.
- Quatre workflows intégrés : `shape`, `frame` (shaping), `build`, `quick` (building) ; les workflows d'un projet vont dans `.adze/workflows/`.
- Remèdes du propriétaire : `answer`, `retry`, `send_back`, `consult`, `reask`, `resume`, `rerun_ci`, `park`, `override`, `approve`, `revise`.
- Gates et modes `assisted` / `autopilot`, politique par gate (`ask`, `skip`, `park`).
- Actions déterministes (`worktree`, `proof`, `push`, `open_pull_request`, `wait_ci`, `merge`, `publish_issues`, `comment_report`, `cleanup`), idempotentes par clé de pas ; un projet en ajoute par commande.
- Quatre rôles (product, architect, developer, reviewer) et deux agents (first-mate, captain) en skills, plus les règles tdd, bdd, ddd, clean-code, ux, et les skills `setup` et `init-project`.
- Adapters réels : GitHub par `gh` (issues, milestones, champs, *Blocked by*, PR, CI, merge) et Orca par `orca` (worktrees, workers, boîtes, terminaux), non encore essayés contre le vrai service.
- Base SQLite (`~/.adze/adze.db`) : runs, événements, messages vus, missions, coûts, agents.
- Lancement gardé (`adze launch`) : capacité, propriétaire unique, *Blocked by*, workflows autorisés par la mission ; refus en anglais avec la raison.
- Missions (un milestone, ordres en bloc toml, captain, budget, rapport) et charters par défaut.
- Routage par une règle unique d'adresse (run vivant de l'issue, sinon captain, sinon first-mate).
- Monitor : réveille les agents sur non-lu sans consommer, signale processus morts, CI et PR.
- Dashboard en lecture seule (127.0.0.1), repris de la Scène : un onglet par workflow, missions, escalades, coûts.
- CLI `bin/adze` : `launch`, `run`, `report`, `ask`, `check`, `remedy`, `status`, `mission`, `monitor`, `dashboard`, `workflows` ; `ADZE_FAKE=1` pour tout jouer en mémoire.
