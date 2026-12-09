# ADR 0005: the Shipyard is a provider of the caller, the only files it writes are workflow YAMLs, and the machine layer of workflows resolves in `workflow.py`

Status: proposed (shaping `shape-req-eca2`, the Shipyard capability, 2026-12-09); accepted when its specs merge.
Amends: ADR 0003 (the dashboard's writes were the dock's two commands only).
Features: `workflows-machine-layer`, `shipyard-workflows`, `shipyard-capacity`, `shipyard-building-blocks`,
`shipyard-commands`, `shipyard-workflow-editor`, `shipyard-workflow-delete`.

## Context

The Shipyard shows every workflow with its layer, its validity, its YAML and its graph, the building blocks a node can
use, the director's commands, the capacity, and lets the director write and remove workflow files. ADR 0003 keeps the
server away from config files, GitHub and Orca: data come from snapshots or from providers the caller
(`runwright dashboard`) hands it, and its only writes, `POST /api/dock` and `POST /api/sail`, play commands the caller
gives it, behind a local-only guard (`Host` and `Origin` local, JSON body). Validating a workflow needs the project's
effective roles and actions (config files); listing a project's workflows needs the registry; saving and deleting
touch files in `~/.runwright/` and in the project's home folder. A run reloads its workflow by name at each (re)start
(`cli._workflow_of`): a file changed or removed under a live run changes or breaks it at its next resume.
Five readers resolve a workflow by name, all through `workflow.discover(project_dir)`: `launch.known_workflow`
(launches, missions), `triggers.errors`, `cli._workflow_of` (the run, resume), `doctor._workflows`, the run page's
`dashboard/flow.py`, plus `runwright workflows`. The engine imports none of them and stays at its ceiling.

## Decisions

1. **The machine layer resolves in `workflow.py`, nowhere else.** `discover(project_dir)` returns, by name, the file
   of the highest layer among plugin (`workflows/`), machine (`config.runwright_home() / "workflows"`) and project
   (`<project_dir>/.runwright/workflows/`). A new `workflow.layered(project_dir)` lists every file found, each with
   its layer and the lower layers it overrides (or the higher one that overrides it): the source of
   `runwright workflows`, the doctor and the Shipyard. A project folder whose `.runwright/workflows/` is the machine's
   folder (the director's home as current folder) is not a project layer. Discovery never creates a folder. Every
   reader keeps calling `discover`: launches, `[triggers]`, missions, the run, resume, doctor and the run's graph get
   the machine layer with no change of theirs, and `engine.py` is untouched. The doctor checks the machine's files
   once, in the machine's section, with the machine's config (plugin < machine); a project's section checks that
   project's own files only. The test suite points `RUNWRIGHT_HOME` at a temporary folder for every test, so a
   director's real `~/.runwright/workflows/` never leaks into a test.
2. **The Shipyard is one provider of the caller, like the dock's commands.** A new module, `runwright/shipyard.py`,
   holds every Shipyard function; `runwright dashboard` hands them to `make_server(..., shipyard=...)` as one mapping
   of named callables: reads `workflows(project)`, `workflow(project, layer, name)`, `blocks(project)`, `commands()`,
   the check `check(project, text)`, and the two writes `save(...)` and `delete(...)`. The server only routes:
   `GET /api/shipyard/workflows|workflow|blocks|commands` and `POST /api/shipyard/check|save|delete`; without the
   provider they answer 404, a function that fails gives `{"error"}` and the rest of the page shows. The server still
   reads no config file and no workflow file itself, and keeps its database connection in `mode=ro`. The Shipyard's
   data never ride on the `/api/overview` poll: the page asks for them when a Shipyard tab opens and after a save or a
   delete. Each call assembles its own ports, as the dock's commands do (the server answers in another thread).
3. **The only files the dashboard writes are workflow YAMLs, addressed by name, never by path.** `save` and `delete`
   take `{project, layer, name}` (plus `text`, `mode: new | edit`, `base` and `confirm` for a save). `layer` is
   `machine` or `project`, never `plugin`; `project` must be a project of the registry, whose folder the registry
   gives; `name` must match `^[a-z0-9][a-z0-9-]{0,63}$` (so `/`, `..`, `.` and a leading `-` are refused) and not be
   the reserved `last`. The caller builds the path itself, `<folder>/<name>.yaml`, and refuses when the resolved
   path's parent is not the resolved folder or when the file is a symbolic link. Both run behind the dock's local-only
   guard. A save is checked again on the server side, whatever the page did: the text parses and validates with the
   project's roles and actions, its `name:` equals `name`, it is at most 256 KiB; `new` is refused when the name exists
   in that layer; `edit` is refused when the file on disk no longer has the digest `base` the editor opened (changed
   elsewhere since). It writes the text as given to a temporary file in the same folder, then `os.replace`: a launch
   never reads half a file. It creates the layer's folder only then. Neither ever runs `git` to write (no add, no
   commit, no push) nor calls GitHub; the only `git` the Shipyard runs is a read in the project's home folder
   (`git ls-files` / `git status --porcelain -- .runwright/workflows`) for the "uncommitted" marks, on Shipyard calls,
   never on the poll.
4. **"A run uses this workflow" is resolved, not matched by name alone.** A run uses the file of a layer when its
   status is `running`, `waiting`, `escalated` or `parked` (what `resume` could bring back), it is not an interactive
   shaping (no engine reads its YAML), and its project resolves the run's workflow name to that very file: a machine
   `review-only` is used by every such run of `review-only` in a project that has no `review-only` of its own. A
   delete it touches is refused (409 with the runs); a save it touches answers 409 with the runs unless `confirm` is
   true. The check and the write are not atomic: a launch slipping between them is accepted as a rare race, since a
   launch reads the workflow it starts on.
5. **The live check is the real validator, served by the provider.** `POST /api/shipyard/check {project, text}`
   parses with `yamlish` and validates with `workflow.validate` and the project's roles and actions, and returns
   `{valid, error, line, flow}`. `flow` is the run page's shape (`flow.py`: `{start, nodes: [{name, kind, target,
   for_each, on: [{result, next, max}]}]}`), built by the same function. The page debounces its calls; there is no
   second validator in JavaScript. An error with no line (`line 0`) is shown with no line marked.
6. **One graph renderer, with a run-less entry.** The Shipyard draws a workflow with the run page's renderer, not a
   second one and not Mermaid: its model is split so that it can be built from `flow` alone. With no run, every node
   is idle and every transition is drawn: the nominal path on one line, the other nodes below, the branches of a
   `parallel` under it, the end nodes as on the run page, and back transitions as dashed arches labelled with their
   `max` (`back ≤2`). The run page keeps its own drawing (a transition not taken stays hidden or grey) and its
   legend; the Shipyard has its own legend, since a dashed line does not mean the same thing there.
7. **Building blocks come from the code and the effective config, with their English lines in one table.** Roles,
   their skill, model and results come from the project's effective config, with the layer `runwright config
   --effective` gives. Actions, node kinds and ends have no English description in the code (docstrings are in
   French): one table in Python, next to what it describes, holds for each built-in action its line, its results and
   whether it plays per repo, and a line for each node kind and end; a test fails when an action of `actions.ACTIONS`,
   a kind of `workflow.KINDS` or an end of `workflow.END_NODES` has no entry. A project action shows its command and
   the results of a command action (`ok`, `red`). The page writes none of it.
8. **Commands are derived from the plugin, never listed in the page.** Slash commands: the plugin's skills that are
   neither a role's skill (the plugin's `[roles]`), nor an agent (`instructions.AGENTS`), nor a guide
   (`instructions.GUIDES`); the usage is `/runwright:<name>` followed by the skill's `argument-hint` front matter
   (Claude Code's own key, also shown in its `/` menu) when it has one; the line is the first sentence of its
   `description`. Terminal commands: the CLI declares each subcommand's audience where it defines it (`_command`), and
   the Shipyard lists those meant for the director with argparse's usage line (stripped of `-h` and of the hidden
   `--project-dir`) and help; the commands only a worker, a run's terminal or a machine terminal types (`report`,
   `ask`, `progress`, `run`, `monitor`, `statusline`) are never the director's. A new skill or subcommand appears with
   no change to the page; a new agent or guide is added to the tables that already exclude it.

## Consequences

- No change to `engine.py` nor its satellites; `tests/test_engine_budget.py` is untouched. Everything new lives in
  `workflow.py` (layers), `runwright/shipyard.py` (the provider), `cli.py` (wiring, audience), the server's routes and
  the page.
- ADR 0003 stands, amended: the server's writes are the dock's two commands and the Shipyard's `save` and `delete`,
  all played by functions of the caller behind the same guard, never by the server itself.
- A saved project workflow is live for this machine's launches at once, before any commit (runs read the project's
  home folder); "commit it to share it" is about other machines and the team.
- `dashboard/flow.py` still loads the config inside the server process to draw a run's workflow (older than this ADR);
  it now also sees the machine layer through `discover`, and its JSON shape becomes the Shipyard's.
- `docs/architecture.md` §1 (tree: `shipyard.py`; server: its writes), §2 (the three layers), §8 (`runwright
  workflows`, `doctor`, `dashboard`) and the server's docstring are updated by the feature that changes each.

## Amendments

- 2026-12-09, plan of #165 (`shipyard-workflow-editor`), decision 5: the check takes the layer the editor saves to,
  `POST /api/shipyard/check {project, layer, text}`, and validates with that layer's roles and actions, the way
  `runwright workflows` verdicts the saved file (`shipyard.load_file`: the machine's config for `machine`, the
  project's for `project`); without it, a machine workflow using a project-only action would check valid and save
  invalid for every other project. It also returns the YAML's `name:` (`name`, a string or `null`), so the page can say
  when it differs from the name chosen; the save checks it again. The POST providers take the request's JSON object
  as their one argument (`check(body)`, `save(body)`, `delete(body)`): the server routes, the provider reads its
  fields.
