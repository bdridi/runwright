# Release notes

## 0.99.1

### Fixes

- Only the reviews and comments of people who can write to the repository (write, maintain or admin) reach a worker; the others are left out and named in the run's journal, without their text, and so is any whose author's permission cannot be read. (#367)

## 0.99.0

### Features

- The Fleet lists every ready issue, the blocked ones too: each names what blocks it (with "not ready" on a blocker only you can move), the order follows the blocking, and "ready to start" counts only what can start. (#364)

## 0.98.3

### Fixes

- A run's duration no longer counts the time the machine slept, and a worker asleep with the machine is no longer nudged as silent; the run page says how long the machine slept. (#361)

## 0.98.2

### Fixes

- `merge` waits for the CI of the commit it has just pushed (the default branch moved while the run waited) instead of merging at once; a red one goes back to the code (`ci_red`), and no pull request of a run with several repositories is merged before all are green (#360)

## 0.98.1

### Fixes

- After a rejection on one repository, every repository is published with the `main` that moved meanwhile: `sync_base` plays them all, and one that took `main` in is proven and reviewed again. (#355)

## 0.98.0

### Features

- `runwright publish --trust <level>` publishes a shaping's issues with their trust level (a draft's `trust` replaces it), and every issue gets its status last. (#356)
    A level looser than the project's default is accepted only from the director's own session.

## 0.97.0

### Features

- A run's journey draws what went back as a red wire under the line, and who was asked as a bubble above the step. (#345)

## 0.96.0

### Features

- Fleet: one line says how the factory did over the last 7 days (runs finished, share which arrived without you, median time of a build, amount spent), and the overview's Costs card no longer counts the steering twice (#344)

## 0.95.0

### Features

- Runs page of the studio: a bar of lanes per family with its workflows, a colour per status on the quick filters, and an Issue column that opens the issue on GitHub. (#342)
- Fleet: the ready issues waiting to start are a table under the lanes, with their trust level and why they wait (#343)

## 0.94.0

### Features

- A run's journey in the studio is a canvas: its steps as wired cards on one line, from where it started to its end, opened on the step being played, with a mini-map; an agent, a script and a gate are told by their icon and their word, and a phone shows one vertical chain. (#341)

## 0.93.0

### Features

- The studio is named "Runwright studio" in its top bar and browser tab, and what is running or being played takes the brand colour: blue no longer says "running". (#340)

## 0.92.1

### Fixes

- When a node fails on one repository, its replay also plays the repositories that had not passed it, so they are no longer merged without that review or proof. (#334)

## 0.92.0

### Features

- `/runwright:setup` offers the harness to bare roles: one yes installs its plugin `mainstay` and attaches its rules and skills to five roles (`runwright config --attach-example`). (#329)

## 0.91.0

### Features

- A role's `rules` and `skills` can name an installed Claude Code plugin (`<plugin>:<path>`, `<plugin>:<skill>`): each run reads the version installed, and `runwright doctor` warns of a plugin it cannot read. (#328)
    A relative path whose first folder holds a `:` is now written `./<path>`.

## 0.90.2

### Fixes

- A role no longer launches a run: `launch`, `next` and `resume` are refused to the session of a worker, and the product, asked to launch in words, gives the command instead and sets a status only on the director's word. (#326)

## 0.90.1

### Fixes

- Runs list mark and "With choices" filter are back on the dashboard (#323)

## 0.90.0

### Features

- An installed plugin holds only what makes it run: it is now the folder `plugins/runwright/` of the repository, without its specs, tests or documentation. The commands to install and upgrade do not change. (#322)

## 0.89.2

### Fixes

- A run shows only the steps it played or has still to play: no empty box for a step added to the workflow after the run, and no bars on an interactive shaping (#320)

## 0.89.1

### Fixes

- Every run of the list of runs shows its steps as small bars, one per step in the colours of the run page: the finished, parked and failed runs too, no longer the live ones only (#319)

## 0.89.0

### Features

- The dashboard becomes the studio: Portfolio, the four areas of the vision and the Platform in one top menu, on a phone as on a desktop, light or dark (#318)
    The Factory is built (Fleet, Runs, a run's journey step by step, missions); Radar, Compass and Pulse say "soon".
    The Platform holds the dock, the Shipyard, the Costs and the Clinic. The former page and its workflow graph are removed.

## 0.88.1

### Fixes

- The dashboard shows the logo of the site: a route to its port inside a ring. (#316)

## 0.88.0

### Features

- The plugin is published from the `bdridi` marketplace: `claude plugin install runwright@bdridi`. (#313)
      **Breaking**: the repo's own marketplace no longer lists `runwright` (it keeps `runwright-shape`). Reinstall once:
      `claude plugin uninstall runwright@runwright`, `claude plugin marketplace add bdridi/agent-plugins`,
      `claude plugin install runwright@bdridi`, then `runwright upgrade`. Later updates:
      `claude plugin marketplace update bdridi`, then `claude plugin update runwright@bdridi`.

## 0.87.0

### Features

- The dashboard marks the runs whose choices are listed on their issue (how many, by whom, with a link to the comment) and filters them with "With choices". (#301)

### Fixes

- The developer runs a targeted test on each task and the whole proof command once before its report, fixing what is red while its context is loaded. (#303)

## 0.86.0

### Features

- Every role of a run now holds the merge for the same closed list of what cannot be undone: the reviewer also catches a loss nobody declared, and neither it nor the diagnoser calls you for a sensitive zone, security or a migration that loses nothing. (#308)

## 0.85.0

### Features

- The architect decides inside a run by the same trust rule as product: the run goes on, the merge waits only for a choice that cannot be undone, and the issue lists it with what is lost, sent or broken, as well as the ADRs the architect amends. (#307)

## 0.84.0

### Features

- In a building run, product settles the product questions under `full` and `review`, the director under `supervised` or a project's own level, and the choices are listed in one comment on the issue; a choice that cannot be undone holds the merge. A project's own copy of a building workflow without the `choices` node still holds the merge, but has no comment and gives no reason. (#300)

## 0.83.2

### Fixes

- The first-mate skill says how to talk to the director, no longer explains milestone missions, and neither it nor the captain skill settles a product question any more. (#289)

## 0.83.1

### Fixes

- Completing a config file no longer writes a second header for a table the file already holds as a comment: the missing settings go under the existing one. (#295)

## 0.83.0

### Features

- Runwright ships bare: a role reads the rules and skills its config names, wherever they live. (#281)
    `[roles.<role>] rules` (files or folders of markdown files, written in the prompt under their file name) and `skills`
    (a name looked up in `[skills] paths`, or a path; loaded before the role starts, each named with the path of its
    `SKILL.md`, so it works with any agent tool). `[agents.first-mate]` (machine only) and `[agents.captain]` take the
    same keys. `runwright doctor` and a launch say what cannot be read; a run's fingerprint lists these files.
    The config files carry, commented, an example to uncomment: the harness https://github.com/bdridi/harness attached
    to each role (`config/example.toml`, see `docs/getting-started.md`).
    **Breaking**: the plugin no longer ships values, rules, meditations, sets nor the skills `ddd` and `ux`. A
    `philosophy/` folder (machine or project) and `[philosophy] sets` are no longer read: `runwright doctor` warns of
    each. Before upgrading, name your rules and skills per role in `~/.runwright/config.toml`, or your roles run with
    none. The five values, the numbering of criteria and the preview's mechanics are now in the roles' cores.
    The first-mate's default model is `opus`.

## 0.82.2

### Fixes

- A home branch that already holds commits is published with the other repos, and a pull request opened on a later publish reruns their red checks (#285)

## 0.82.1

### Fixes

- `--project` with a registry alias works like its `owner/repo`: `runwright next --project <alias>` no longer ends in a traceback. (#282)
- The cost of Claude Opus 5.6, Sonnet 5.6 and Fable 5.2 is known: the dashboard said "not priced" and the missions' budgets did not count them (#284)
    The sessions already recorded without a price are priced by the monitor's next round, without a command, as long as Claude Code still has their log.
    `runwright doctor` warns (`model prices`) when a model used in the last 7 days has no known price.

## 0.82.0

### Features

- New page `docs/operating.md`, running Runwright day to day: the commands by need, the bridge, `runwright attach`, Remote Control from a browser or a phone, where things are, and what to do when something is wrong, a restart of the Mac included. (#269)

## 0.81.0

### Features

- The bridge says who runs each session: a line starts with its agent tool's mark (`✻` Claude Code, `◆` Codex, `▪` no agent) and shows, dimmed below, the model Runwright started it with; the session shown is outlined in the list and named in a header above it. (#268)
    The sidebar is 36 columns wide: the bridge now needs a terminal of 77 columns. A session opened before this version shows `▪` and no model until it is opened again.
- `runwright setup` and `runwright upgrade` open the bridge, on the first-mate, in a new window of the director's terminal application (`[bridge] terminal`, asked once at setup: Terminal, iTerm2, WezTerm, Ghostty or kitty); `runwright bridge --open` does it any time. Over SSH, nothing opens: type `runwright bridge`. (#269)
    Closing the bridge (`q`) now ends `runwright bridge` with the exit code 0. The first time, macOS may ask to allow the control of the terminal application.

## 0.80.0

### Features

- `runwright bridge` shows every session in one tmux view: a sidebar on the left lists them by project, a click or Enter shows one and gives it the keyboard, the line under the mouse lights up, and a long list scrolls. Closing it stops nothing. (#258)
    tmux 3.8 or later is now required (macOS: `brew install tmux`; Linux: a distribution may be behind, then build it from its release): an older one can end with every session when text is copied with the mouse. `runwright doctor` says so.

## 0.79.0

### Features

- Nothing of Orca is left in the plugin: the `orca-upgrade-check` skill is removed, and the setup skill, the guide and `runwright --help` describe a machine with tmux. (#257)

## 0.78.0

### Features

- Every agent runs in a tmux window on Runwright's own tmux server (`tmux -L runwright`): one tmux session per project, `machine` for the first-mate, the monitor and the dashboard; `runwright attach [<project>]` shows them. Orca is no longer used: `runwright doctor` checks tmux (3.2 or later). A repository is trusted once by the agent's own tool: `runwright trust --project <p>`; until then a launch is refused, and a worker that stops on a question at its start escalates `worker.blocked`, naming it. (#256)
    Before upgrading from a version that used Orca: dock the machine with no run live nor parked; nothing is carried over. Then `/runwright:upgrade`, `runwright setup`, and `runwright trust --project <p>` for each project.

## 0.77.0

### Features

- Worktrees are created and removed by git itself, under `~/.runwright/worktrees/<project>/`: the branch is exactly the one the run asked for, a branch that already has a worktree gets it back, and removing a worktree already gone is not an error. (#255)
    A worktree of the branch outside that folder, made by hand, is used but never removed: the reports say it was kept.
    Second step of the exit from Orca: do not upgrade a machine to this version, wait for the one that moves the sessions to tmux.

## 0.76.1

### Fixes

- A worker that asks a second question while its first one is being answered is no longer turned away: the second question waits, and is relayed when the worker runs its command again after the first answer. (#254)

## 0.76.0

### Features

- Mail is held by Runwright itself, in `~/.runwright/mail.db`: a mailbox belongs to its address, never to a terminal, each message is acknowledged on its own, and a worker's question waits for its answer without a time limit. (#254)
    First step of the exit from Orca: do not upgrade a machine to this version, wait for the one that moves the sessions to tmux.

## 0.75.2

### Fixes

- The CLI starts again under Python 3.11 to 3.13, the Python of a cloud session: a leftover of the milestones, removed from the code host port, broke every command at import. The CI now imports every module under Python 3.11. (#227)

## 0.75.1

### Fixes

- A run's mail to the first-mate is delivered again on Orca 1.4.315 (regression of #259): a send keeps its caller's identity, and only a send Orca kept as a worker's progress note is sent again without it. (#262)

## 0.75.0

### Features

- New skill `/runwright:orca-upgrade-check`: before an Orca upgrade, compares the target version with every Orca call of the adapter and gives a verdict (safe, adapt first, hold) and the post-upgrade runbook. (#251)

### Fixes

- A worker's report reaches its run again on Orca 1.4.315: mail to a run no longer carries the worker's identity, which made Orca keep it as a progress note, and a send kept as a note is now an error. (#259)

## 0.74.2

### Fixes

- Publish no longer fails on a repo in play whose branch holds no commit over its base: no pull request is opened for it, and `wait_ci` and `merge` skip it. (#245)

## 0.74.1

### Fixes

- The home contract committed by an architect consulted by the first-mate now joins the repos in play, so `publish` pushes it. (#243)

## 0.74.0

### Features

- A branch behind the default branch is merged mechanically before the proof, with no agent; a conflict still goes to `resolve`. (#240)

### Fixes

- A contract committed in the home by a consulted architect during `quick`, `strict-quick` or `heal` is now published (their workflows open the home's worktree up front), a relayed architect works in the home's worktree, and an escalation after a role's report carries that report's summary. (#235)
- A reask or an answer during a consult keeps the node waiting for the consulted role, and its question reaches the owner. (#237)

## 0.73.0

### Features

- Shaping reports a project rule that moves the preview's screenshots or branch to the director and follows rule `ux`, whose preview place and `## Preview` format are core. (#231)

## 0.72.0

### Features

- On the director's ask, a live shaping can deploy the preview temporarily on a Claude artifact (static files, bundled fake data, no request), republished on each change; the branch `preview/<slug>` stays the reference. (#232)

## 0.71.0

### Features

- The README, `architecture.md` and `getting-started.md` describe the backlog in issues: the issue types, the backlog labels, milestones as releases, the product's filing and shaping from issues. (#217)

## 0.70.0

### Features

- `/runwright:need "<idea>"`: the product files a need outside any run — restated and challenged, a duplicate commented instead of filed twice, its type and backlog labels picked from the specs, filed on the director's yes with no Runwright status. (#213)

## 0.69.0

### Features

- A mission is now a `Mission` issue whose body holds its orders and whose items are its sub-issues; an issue belongs to the mission of its parent, and a milestone is a release again. (#216)
    - CLI: `runwright mission start|reload|report|close` take `--issue N` instead of `--milestone m` (`report` and `close` without `--issue` take the project's active mission); the new `runwright mission add --project p --issue N [M ...] [--from-milestone m]` makes issues sub-issues of the mission. The captain's address is `captain:<project>:<N>`, the mission id `<project>#<N>`.
    - Config: `[monitor] milestone_interval_seconds` is renamed `mission_interval_seconds` (the old key is no longer read; the default of 300 applies).
    - `init-project` creates the `Mission` issue type (`doctor` warns when it is missing); a shaping attached to a mission publishes its issues as sub-issues of it.
    - Migration: a mission started from a milestone is not converted: `doctor` warns about it. Create a Mission issue with the same orders block, `runwright mission add --project p --issue N --from-milestone "<m>"`, `runwright mission close --project p`, then `runwright mission start --project p --issue N`.

## 0.68.0

### Features

- Backlog labels declared by the project: `[backlog] label_prefixes` is given to the agents by `runwright instructions`, a shaping creates the `capability:<slug>` label of each capability spec, and a backlog issue's milestone is set only on the director's word. (#212)

## 0.67.0

### Features

- `file-issue` files backlog issues: a repeatable `--label` (an existing label of the repo, given at creation), `--status none`, the default for an `Idea` or a `Need`, and the product or the director may file, labelled `filed-by:<caller>`. (#214)

## 0.66.0

### Features

- The `Capability` issue type and the `frame` workflow are gone: a capability lives only in `<specs>/capabilities/<slug>.md`, and a vague capability is shaped by `shape`. (#211)

## 0.65.0

### Features

- Shaping starts from backlog issues: `runwright launch shape --issue 120 123` (or `/runwright:shape #120 #123`) takes several Ideas, Needs or an Opportunity, their titles, bodies and comments being the request, and publication comments and closes each issue a draft `answers`. (#215)

## 0.64.0

### Features

- Two issue types, `Idea` and `Need`, which trigger nothing: `file-issue` files them, `init-project` creates them, `doctor` warns when the repo lacks one, their branches start `shape/`, and `qualify` with `not yet` turns an Opportunity back into an Idea. (#218)

## 0.63.2

### Fixes

- Slug the question in the defect signature, so an unrelated question no longer recurs a closed defect. (#209)

## 0.63.1

### Fixes

- The `bdd` rule tags a criterion with its feature's slug (`@<slug>-Cn`), no longer with a `FEAT-NNN` number the product role forbids. (#206)

## 0.63.0

### Features

- The specs of a project live under a configurable root, `[specs] dir`, `specs` by default: features in `specs/features/`, capabilities in `specs/capabilities/`. (#200)
    `[specs] dir = "."` keeps them at the root of the home repo's folder; shaping, `runwright instructions` and `runwright workspace` say where they go.
    Shaping stops, and writes nothing, on a project with `features/` or `capabilities/` at its root, no `specs/` folder and no `[specs] dir`: set it, or move them into `specs/`.
    Runwright's own specs moved from `features/` to `specs/features/`. A project that keeps its specs at the root, FlowNest first, sets `[specs] dir = "."` after upgrading.

## 0.62.1

### Fixes

- The repository reads as a neutral English product: example project names, no local paths, comments, docstrings, test names and docs in English. (#199)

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
      - Breaking: a `[launch.by_type]` or `[launch.by_size]` in a machine or project config (orchard's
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
  `runwright migrate-fields --project <p>` copies an older queue (and `Mode`) once the
  fields exist; setting `running` or `review` never stops a launch.
- **Release on merge**: a pull request adds `changes/<fix|feat>-<issue>-<slug>.md` instead of editing the version;
  the `release` GitHub workflow turns the fragments into the next version, tags it and publishes the release. A
  `tests` workflow runs the suite on every pull request.
- **Runwright is a Runwright project** (`.runwright/`: proof, trust `review`, instructions for the diagnoser and the
  developer). Release notes and the plugin's documentation are written in English from now on.

## 0.7.0

The dashboard's Mission page shows the programme: what the preparation produced and where each issue stands.

- **The objective on top**: the milestone title, then the objective of the orders with its target. What precedes the
  first ":" or "(" is in extra bold. The full orders are folded at the bottom of the card.
- **The voyage**: a rocket leaves Preparation and heads for the Objective. Each issue of the programme is a stopover,
  the finished ones first, and the rocket is at "finished issues / issues of the programme". It leaves again from its
  last position when progress changes. The animation is off if the system asks to reduce motion.
- **Two phases, Preparation and Navigation**, from the family of the workflows (`shaping`, `building`). Preparation
  lists the shaping runs of the mission, with a link to their page. Navigation is the programme: one line per draft (its
  issue once published, its blockers, the building run carrying it and its node), plus each issue added on the way by
  the captain as soon as a building run is launched on it. Everything is read from the database: the dashboard does not
  call GitHub (`runwright/dashboard/programme.py`).
- **Progress counts issues, no longer runs**: `progress` of `/api/missions` is finished issues (a `done` building run)
  over issues of the programme. The response gains `objective`, `phases` and `programme`.
- **The outcome of a shaping**: the page of a frame or shape run ends with its drafts, the published issue of each and
  where its construction stands (`outcome` of `/api/run/<id>`).
- **A shaping launched by the captain joins its mission**: `runwright launch` on a request, called by the captain of the
  active mission, attaches the run to the mission. Its escalations and its `run.done` go to the captain (before, they
  went to the first-mate), and the orders apply: the workflow must be allowed, the budget counts.
  `routing.owner_of` takes the run's `mission_id`. A frame launched before this version is found by the dashboard
  through the milestone of its drafts.

## 0.6.5

The monorepo (specs, contract and code in the same repo), with the same `build` workflow.

- **A lone home repo is also the code repo**: a project with a single repo marked `role = "home"` escalated
  `repos.unknown` after the plan when the issue did not name its repos (`scope.code_repos` always excluded the home).
  It is now played as the only code repo. In multi-repo, nothing changes.
- **The plan and the code share the worktree**: `home_worktree` opens the repo's worktree, the `worktree` node reuses
  it; the architect, the developer and the reviewer work there on the same branch, the contract and the code go out
  in a single PR.
- **The architect skill handles the monorepo**: the repo's section keeps its tasks (never "nothing to do"); a
  "sync the contract" task only exists if the repo holds a copy of it, with the command from its `AGENTS.md`.

## 0.6.4

A contract between repos (written in the home, copied into the code repos) reaches `main` in the right order, without
copying by hand. Seen on a build of Orchard: the copies had been made from an unmerged branch. The engine knows nothing
about it: everything goes through the `build` workflow and the skills.

- **The plan is written in the home's worktree**: `build` starts with `home_worktree` (action `worktree` outside
  `for_each`, on the home repo) and ends with `home_cleanup`. The architect no longer works in the home's folder on
  the branch checked out by the director. If the plan puts the home in play, the `worktree` node reuses this worktree.
- **The architect writes the contract, alone**: they commit it in the home's worktree, add the home to `data.repos`,
  give it a section without a task, and put "sync the contract" as task 1 of each repo that copies it, with the repo's
  command (cited in its `AGENTS.md`). The contract is no longer an "owner action". Everything they commit in the home
  requires the home in `data.repos`, otherwise the worktree is removed at the end of the run with its commits.
- **The developer never touches a contract nor its copy by hand**: they run the repo's sync command when the plan asks
  for it; a section without a task (the home) reports `done` without a commit.
- **The merge order is that of the config**: the home in play goes through the whole cycle (empty code turn, its own
  `proof`, PR, review, CI, merge) before the code repos, and `for_each` stops at the first failure. On the project side:
  one sync command per code repo (branch of the same name in the clone of the home, else `origin/main`), the same
  check in CI, and a `proof` key on the home repo.

## 0.6.3

The dashboard, more readable and calmer.

- **A projects sidebar** replaces the drop-down list: "All projects" then each project, with a dot in its colour and its signals, the runs in progress (yellow) and the open escalations (orange). At the bottom: the health, the theme, the clock and the version of the plugin serving the dashboard (`plugin_version` in `/api/overview`). On a phone, it becomes the top banner and the projects a row of dots.
- **An accent colour** (indigo) marks the active tab, sub-tab and project, and the links. The figures of the overview take the colour of their meaning when they are not zero: live runs, escalations, active missions.
- **The refresh no longer rebuilds the page**: relative time ("… ago", durations of live runs) is updated apart, every second; the graph of a run keeps its nodes as long as its structure does not change (the current node keeps blinking); the vertical and horizontal scrolls are kept.

## 0.6.2

Defect D6 of build #44 of Orchard (`proof`, `publish` and `review` returned `ok` in 2 ms without running anything).

- **A run is played with its project's config, wherever it is launched from**: `runwright run` and `runwright resume` loaded the config of the current folder. A run resumed by the first-mate (who lives in `~/.runwright/`) opened in that folder, did not know the project's repos, and its `for_each` nodes had no unit to play. They now read the config of the run's project in the machine registry (`[projects.<alias>]`), and `resume` opens the terminal in the project's folder.
- **A `for_each` node without a repo to play escalates** (`repos.unknown`, with the repos in play and those of the config) instead of returning `ok` without doing anything.

## 0.6.1

- **Messages with the `adze` header are read**: an Orca message whose header says `"adze": "message"` was read as a native Orca message, and lost its type (escalation, report, fact). It is read again as before.

## 0.6.0

A new version installs in one command.

- **The `~/.local/bin/runwright` launcher** (`bin/runwright-launcher`) replaces the hand-kept link to a worktree: it runs the `bin/runwright` of the highest version of the plugin Claude Code installed (`~/.claude/plugins/cache/*/runwright/<X.Y.Z>/`, numeric order, `CLAUDE_CONFIG_DIR` honoured, marketplace name irrelevant). The CLI and the skills therefore come from the same copy. It only replaces a symbolic link or a file carrying its marker.
- **`runwright upgrade`**: after `/plugin update runwright@runwright-local`, one command moves the machine to the new version. Refused from an agent session (`RUNWRIGHT_CALLER`), and while a run is alive (no `--force`: a worker launched before would talk to code newer than its run). Sets `~/.runwright/upgrade.lock` (`launch` and `resume` refuse while it exists, removed even on error), reinstalls the launcher, notes the version in `~/.runwright/version`, restarts the dashboard then the monitor in their terminals (Ctrl-C then the command) and ends with the release notes between the two versions. On the same version: `already on X`, the launcher is refreshed, nothing else.
- **Notify without restarting**: the first-mate and the captains of active missions get the fact `runwright.upgraded` (`from`, `to`, `notes`, `reload`, `skills`); the monitor wakes them, they reload their skill and their charter, say one line to the director and relaunch nothing.
- **`runwright upgrade --restart-sessions`**, when a notification is not enough (a renamed skill, a changed prompt): instead of notifying, closes the terminal of the first-mate and of each active captain and opens a new one with the command of the first launch. New session: the conversation is lost. Orchestrator port: `close_terminal` and `restart_in_terminal`.
- **The dashboard has its terminal**: `runwright setup` opens it in `~/.runwright/` like the monitor (it had stopped on its own, launched detached). Neither woken nor counted as abnormal.
- **The `/runwright:upgrade` skill**, to run from the director's session: update the plugin in Claude Code, `runwright upgrade`, report its lines as they are, and on a refusal say what to do without forcing.
- **The first install in three steps**: add the marketplace, install the plugin, `/runwright:setup`; without `runwright` in the `PATH`, the skill runs the plugin's copy (`${CLAUDE_PLUGIN_ROOT}/bin/runwright setup`), which installs the launcher.
- **The README** explains how it works, the install and the upgrade.

## 0.5.5

Defects found on build #44 of Orchard (2026-12-01).

- **Nudging a chat worker no longer kills the run**: a worker without a terminal (`structworker_…`) refuses `terminal send`; the nudge then goes through `orchestration send --to dispatch:<id>`.
- **`adze resume` reads the run's mailbox again**: the Orca Run stayed bound to the terminal that had created it, and the new terminal was refused (`consumer_fenced`). When opening an already known run mailbox, the process attaches it to its terminal (`orchestration run-use`). A report that arrived while the engine was dead is therefore read on resume (it stayed in the mailbox, read without being emptied).
- **`adze progress --run <id> --unit <key> "<text>"`**: a worker says what it is waiting for (Docker, a database, a long build); the note resets its silence delay (no nudge while it waits for the machine). The workers' prompt asks for it before a long step.
- **`adze status` says which workers a run is waiting for**: for how many minutes they have said nothing, and their last progress note.

## 0.5.4

- **The dashboard no longer jumps on its own**: a live run writes to the database all the time, and every 3 seconds the whole page was rewritten (the scroll realigned, the animation of the current node restarted from zero). Now the page is not touched when its content has not changed, and, when it changes, the vertical scroll and that of the scene are kept; it only goes back to the top when changing page.

## 0.5.3

- **The graph of a run changes style** (0.5.2 had drawn it in Mermaid, top to bottom, with all the transitions): left to right, cards with icons, curved arrows, `×N` on repeated passes. Only the nominal scenario is drawn ahead (greyed, dashed while not taken); a return (red arch `back ×N`) or an escalation (card under the node it leaves from, with its cause) only appear if they happened. The current node is circled in blinking orange, a blocked node in red; a `for_each` node lists its repos (`✓` `●` `○`). The scene opens centred on the current node and keeps its scroll from one refresh to the next.

## 0.5.2

- **The graph of a run draws the whole workflow from the start**: the nodes to come are greyed, the done ones green, the current node has an orange background and a blinking orange outline (fixed red if the run is escalated or failed); the arrows already taken are orange and the loops carry their cap (`red · max 2`). A `for_each` node lists its repos with their state: `✓` done, `●` in progress, `○` to come. The drawing comes from the workflow YAML (`dashboard/flow.py`, `flow` field of `/api/run/<id>`); without it, the page keeps the old graph of the visited nodes.
- **The journal says the repo**: the events `worker_started`, `worker_report` and `action_result` carry `repo` ("Worker started (developer) on shop-web"). Earlier runs do not have it.

## 0.5.1

- **The Costs page, two tabs** (like Workflows): *Runs*, the Box Office (coverage, spent, responses and cost of a response, share of cache read, per day over 30 days, per workflow with median, mean and max of finished runs, distribution of finished runs, per role, per model, tokens by type, shaping per mode, the ten most expensive runs) and *Steering* (total and share of everything, per agent, per day, tokens by type). The project selector filters the runs and the captains; the first-mate, which serves the machine, stays counted. API `/api/costs?project=`, module `dashboard/box_office.py`.
- **The mission budget**: the monitor probe `probe_budgets` keeps `spent_usd` (the runs of the mission and its captain); the captain gets `mission.budget_warning` at 80 % and `mission.budget_spent` at the budget, once each; `adze launch` refuses any new run of a mission that has spent its budget. The `captain` skill says what to do.
- **The Claude quota**: `adze statusline` notes the 5 h and 7 day windows (`~/.adze/capacity/claude.json`) and chains the user's statusline (Orca's keeps going); the first-mate and the captains are launched with it (`--settings`). Gauge in the overview and on the Costs page, marked "to be confirmed" beyond 45 minutes. Module `quota.py`.

## 0.5.0

Measured costs (the `costs` table existed, nothing wrote it).

- The monitor prices the Claude Code logs (`~/.claude/projects`, `[costs] transcripts`) at each round, without touching the engine: probe `probe_costs`, modules `costs.py` (who a session belongs to), `transcripts.py` (reading the logs), `pricing.py` (the API rate, taken from V1).
- Each log is filed once by its first prompt: a worker (`--run <id> --unit <key>`, its role), steering (`first-mate`, `captain:...`, without a run), an `/adze:shape` session (each run opened by `adze workspace` has its slice there, from the previous `publish` to its own), or foreign (never read again). A log that grows is priced again; its subagents count with it.
- The cost of a live run goes up round after round.
- In dollars, equivalent at the API rate, with tokens by type: input, output, cache read, cache write; a model without a known price keeps its tokens, without dollars.
- Database at version 2: `costs` rebuilt (source, run or agent, unit, node, role, model, day, tokens by type, dollars, responses) and `cost_sessions` (each log seen, its owner, its instant); `replace_costs` replaces `add_cost`; `first_run_at`.
- Dashboard: the overview shows today / 7 days / 30 days / since the start, steering included; the detail of a run gives its cost per node, role and model (responses, input, output, cache read, cache write); steering is a line of the costs per workflow.

## 0.4.4

- Orca adapter: any orchestration command that names its caller (`--from`, and now `--terminal` of `check`) leaves without the identity of the agent session running adze; `adze check --as first-mate` from an agent session is no longer refused (`consumer_fenced`).

## 0.4.3

- The terminal of a named mailbox (`first-mate`, captain) is born in the folder of the mailboxes file (`~/.adze/`) and no longer in the folder `adze setup` is run from.

## 0.4.2

- The machine's project registry: `[projects.<alias>]` (`project` = the GitHub repo of the issues, `path` = the project's folder) in `~/.adze/config.toml`, instead of the `projects = [...]` list.
- A command that names its project (`--project`) finds its folder in the registry (its config, its `.adze/workflows/`); `--project-dir` overrides it, the current folder stays the fallback.
- The monitor probes the registered projects with the queue (`[queue]`) of each one's config, read in its folder, and no longer with that of its own folder.
- `adze setup` registers `~/.adze/` in Orca as a folder (port `open_folder`) and opens there the terminals of the first-mate and the monitor, which belong to the machine and no longer to the project the setup is run from.
- The tests no longer read the config of the real machine (isolated `ADZE_HOME`).

## 0.4.1

- Orca adapter: a command that names its caller (`run-create --from <terminal>`) leaves without the identity of the agent session running adze (`ORCA_AGENT_SESSION_ID`…); `adze setup` run from an agent session (the `/adze:setup` skill) is no longer refused by Orca (`consumer_fenced`).
- A named mailbox whose Orca Run could not be born closes its terminal instead of leaving it orphaned; a new try no longer piles up terminals.

## 0.4.0

- The `[queue]` queue (`field`, `proposed`, `ready`, `publish_as`, `in_progress`): moving from `proposed` to `ready` is the only trigger of building; a project changes the field.
- `publish_issues` sets `publish_as` (`proposed` by default, `ready` if `context["publish_as"]` or the config says so) on each published issue.
- codeHost port `issues_with_field(project, field, value)`: GitHub (paginated GraphQL, falling back to the label `<field>:<value>`) and fake.
- Monitor probe `issue.ready` (one call per project and per round, projects of the runs plus `projects` of the machine config), once per issue and per attempt; `issue.unblocked` now covers the `ready` issues.
- `adze next` launches the `ready` issues without a live or finished run (and no longer those published by a run); sets `in_progress` if the config defines it.
- The run fits its budget (`tests/test_engine_budget.py`: 500 lines of code for `engine`, `units`, `escalations`, `finish`, lines of 120 characters, one statement per line), 595 lines before, 445 after: a single path for the units, a remedy → effect table, the escalation built in a single place; a report or a question is now matched only by the `unit` key (no longer by the sender nor by "the only unit"), the `director` owner of the `integrity` cause, which nothing emitted, disappears.
- `first-mate` and `captain` skills: `adze next` on `issue.ready` / `issue.unblocked`; on the `run.done` of a shaping, report the `proposed` issues waiting for the director.
- Interactive shaping outside the engine: `adze workspace "<subject>"` (branch, worktree, `shape` run in `interactive` mode without a process) and `adze publish <id> --drafts drafts.json` (push, specs PR, merge, issues, cleanup; journaled like a run, can be run again after an error); modules `adze/workspace.py` and `adze/publish.py`, the engine does not change.
- `/adze:shape` skill: the director's session frames live with the product role, takes the architect's advice through a Claude subagent, publishes; `/adze:launch` points to it for interactive work.

## 0.3.0

- From shaping to building: a run that ends (`done`, `parked`, `failed`) sends the fact `run.done` to its owner, with `published` (key -> number); a send that fails is journaled (`run_done_undelivered`) and does not change the run's outcome (`adze/finish.py`).
- The launch rule: `[launch.by_size]` (`S = "quick"`, `M = "build"`), `workflow = "..."` in the issue's block overrides it; `launch.workflow_for(issue, config)`.
- `adze next --project <p> [--issue N ...]`: launches the waiting published issues (or those given) by the rule, one line per issue (`launched <run> (<workflow>)` or `waiting: <reason>`); in a mission, only the milestone and its captain (`adze/building.py`).
- Monitor probe `issue.unblocked`: a published issue, without a run, whose blockers have just closed, is reported once to its owner.
- The `first-mate` and `captain` skills call `adze next` on `run.done` and `issue.unblocked`.
- Shaping in a worktree: `shape` and `frame` play `worktree` → roles → `push` + `open_pull_request` (specs PR) → gate `ready` → `merge` → `publish_issues` → `cleanup`; branch `adze/shape-<issue or short id>-<slug>`; while shaping, `scope.resolve_in_play` returns the home repo only.
- No more invented numbers: a feature's file is `features/<slug>.md`, the draft carries `spec`, `publish_issues` links the spec in the issue and keeps `published` (key → number).
- `merge` updates the branch (rebase on the default branch, `push --force-with-lease`); a conflict returns `conflict`, which the four workflows escalate (`merge.conflict`).

## 0.2.0

- Multi-repo in building: the repos of an issue (`repos = [...]` of its block, corrected by the architect's plan, else the only code repo, else escalation `repos.unknown`); a `role = "home"` repo serves shaping and the plan.
- One state per repo (`context["repos"][<name>]`: branch, worktree, PR, PR URL) instead of flat `branch`/`worktree`/`pr`; PR opened in the GitHub repo of the repo (`project` key).
- `build` and `quick` play `worktree`, `code`, `proof`, `publish`, `review`, `wait_ci`, `merge`, `cleanup` per repo (`for_each`); `build` plans before the worktrees.
- Replay only the faulty repo (`focus`); remedies `retry` / `send_back` with `--repo`.
- `for_each` returns the common result of the repos (`done`, `approved`…) instead of `ok`.
- New modules `scope.py` (pure repo logic) and `units.py`; the engine stays under 500 lines.
- `adze setup` (`adze/machine.py`): creates `~/.adze/`, opens the mailbox and terminal of the first-mate and that of the monitor (unless they are alive), records them in the database; `/adze:setup` calls it instead of manual steps.
- An undelivered escalation no longer kills the run: it stays `escalated`, the event carries `undelivered: true` and the error; the monitor delivers it again once as soon as the send passes (`escalation_delivered`). New module `escalations.py`.
- Resuming a `failed` run: `adze run <id>` puts it back on its last node (and sends a gate's escalation again); `adze resume <id>` opens it in a terminal, with the guard rails of `launch`.
- The monitor keeps the terminal `setup` recorded for it.
- `publish_issues` writes `repos` and `size` in the issue's block; `launch` reads `mode` in that block; the monitor follows the PR of each repo.

## 0.1.0

- Architecture contract (`docs/architecture.md`) and three ports (`codeHost`, `orchestrator`, `eventStore`), each with a `fake` adapter.
- Parser of the YAML subset (`yamlish.py`, indented blocks, errors with line numbers) and workflow validation.
- Engine (`engine.py`, under 500 lines): a run executes a workflow, saves after each step, resumes from its state, relays questions between roles, nudges a silent worker, escalates with a typed cause.
- Four built-in workflows: `shape`, `frame` (shaping), `build`, `quick` (building); a project's workflows go in `.adze/workflows/`.
- Owner remedies: `answer`, `retry`, `send_back`, `consult`, `reask`, `resume`, `rerun_ci`, `park`, `override`, `approve`, `revise`.
- Gates and modes `assisted` / `autopilot`, policy per gate (`ask`, `skip`, `park`).
- Deterministic actions (`worktree`, `proof`, `push`, `open_pull_request`, `wait_ci`, `merge`, `publish_issues`, `comment_report`, `cleanup`), idempotent by step key; a project adds some by command.
- Four roles (product, architect, developer, reviewer) and two agents (first-mate, captain) as skills, plus the rules tdd, bdd, ddd, clean-code, ux, and the skills `setup` and `init-project`.
- Real adapters: GitHub through `gh` (issues, milestones, fields, *Blocked by*, PR, CI, merge) and Orca through `orca` (worktrees, workers, mailboxes, terminals), not yet tried against the real service.
- SQLite database (`~/.adze/adze.db`): runs, events, seen messages, missions, costs, agents.
- Guarded launch (`adze launch`): capacity, single owner, *Blocked by*, workflows allowed by the mission; refusal in English with the reason.
- Missions (a milestone, orders as a toml block, captain, budget, report) and default charters.
- Routing by a single address rule (live run of the issue, else captain, else first-mate).
- Monitor: wakes agents on unread mail without consuming, reports dead processes, CI and PR.
- Read-only dashboard (127.0.0.1), taken from the Scene: one tab per workflow, missions, escalations, costs.
- CLI `bin/adze`: `launch`, `run`, `report`, `ask`, `check`, `remedy`, `status`, `mission`, `monitor`, `dashboard`, `workflows`; `ADZE_FAKE=1` to play everything in memory.
