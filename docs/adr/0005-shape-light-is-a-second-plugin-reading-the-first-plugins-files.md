# ADR 0005: shape light is a second plugin that reads the first plugin's files, and publishes over REST

Status: proposed (shaping `shape-req-9dda`, 2026-12-09); accepted when its specs merge. Two points wait on a spike
(S1, S2 below); their fallback is written here.
Extends: ADR 0002 (one resolver: shape light is one more caller of `runwright instructions`).
Features: `shape-light`, `shape-light-publish`, `shape-light-preview`.

## Context

Shape light runs Runwright's interactive shaping in a Claude Code cloud session (claude.ai/code), on any project,
without the machine (`~/.runwright/`), Orca or the `runwright` launcher. What a cloud session offers, from the Claude
Code docs (`cloud-environments`, `security`, `discover-plugins`, read on 2026-12-09):

- plugins are added to the claude.ai account (claude.ai/customize/plugins: a listed plugin, a marketplace, or an
  upload); a repo's `.claude/settings.json` marketplaces are **not** added in an Anthropic-hosted environment; a repo's
  own `.claude/skills/` is loaded (part of the clone);
- a plugin is copied whole into the cache; files outside its directory are not, and a symlink leaving it is rejected
  except between plugins of one marketplace;
- **GitHub GraphQL is blocked** by the session's proxy (`gh pr`, `gh issue` included); REST (`gh api repos/...`) works,
  only for the repositories attached to the session; pushes are limited by the repo's rulesets, not by branch name;
- Ubuntu with Python 3.x, `gh`, `git`, Chrome for Testing.

Runwright's GitHub adapter creates issues, sets their type, *Blocked by* and issue fields over GraphQL; it cannot run
there. The bdridi/runwright repo is private today; the director will open it to the public (2026-12-09), so the
marketplace is public.

Checked locally: `bin/runwright instructions --role <role>` reads only files, needs no `~/.runwright/` and no Orca,
runs under Python 3.11 and 3.12 (the code parses with the 3.10 grammar), gives the plugin's method and philosophy in a
folder without `.runwright/config.toml`, and the project's override then extend when it has one. Read-only REST calls
on bdridi/runwright answer: `GET /repos/{o}/{r}/issue-types`, `GET /user/issue-fields`,
`GET /repos/{o}/{r}/issues/{n}/issue-field-values`, `GET /repos/{o}/{r}/issues/{n}/dependencies/blocked_by`; the
REST create of an issue takes `type` and `issue_field_values`.

## Decisions

1. **A second plugin in the same marketplace.** `.claude-plugin/marketplace.json` lists a second plugin,
   `runwright-shape` (UI « shape light »), that exposes one skill, `shape-light`, and nothing else of the plugin. It
   carries the product, architect and ux skills, the plugin's `philosophy/` and the resolver's Python by reference to
   the files of the repo, never by copy: one source, released with the same version. Not a copy in each project (it
   drifts once per project), not the repo's `.claude/settings.json` (not honoured in the cloud), not the whole
   `runwright` plugin (its machine skills cannot run in the cloud). How the second plugin points at the files
   (an entry with `source: "./"`, `strict: false` and only its skill listed, or a subfolder whose links point into the
   repo) is settled by **spike S1**, with the director in a claude.ai session: add the (public) marketplace, enable `runwright-shape` alone,
   start a cloud session on another repo, load the skill, run its resolver. **Fallback** if the one-skill wiring fails: the session attaches the runwright repo and reads `skills/shape-light/SKILL.md` from that checkout
   (done by hand on Flownest, it worked); the skill and its files stay the same.
2. **One resolver.** Shape light runs `python3 <plugin root>/bin/runwright instructions --role <role>` from the
   project's folder, the plugin root taken from the skill's base directory; it never restates the layers in prose.
   The machine layer is absent in the cloud because `~/.runwright/` is. The resolver and what it imports stay
   runnable on the cloud's Python (stdlib, no syntax newer than the cloud's interpreter): a line in `AGENTS.md`.
3. **The drafts travel in the specs pull request's description**, in one fenced block ```` ```json # runwright-drafts ````,
   never as a committed file: parallel shapings would collide on a fixed path, and `main` keeps no shaping leftovers.
   After the merge, one REST read of the pull request gives both the merge check and the drafts. A draft's body stays
   short (its spec holds the detail): a pull request description is capped at 65,536 characters.
4. **The issue format has one source.** Dependency order, the body (text, `Spec:` link on `main`, ```` ```toml # runwright ````
   block) and the queue's field names and published value move from `actions.py` into a pure module that both
   `publish_issues` and a new read-only command use. The command prints, from a drafts file and the project's config,
   each issue to create in order (title, body, type, milestone, keys it is blocked by, fields with their values; no
   fields without `.runwright/config.toml`). The skill carries only the GitHub calls, over REST: find by exact
   title, create, *Blocked by*, set the status only when empty, set the size. Which REST paths write the fields and
   *Blocked by* through the cloud proxy (and whether `/user/issue-fields` or `/orgs/{org}/issue-fields` is reachable
   there) is **spike S2**. **Fallback**: the issue is still created; the fields the session could not set are listed
   for the director, never silently skipped.
5. **Previews live on `preview/<slug>`**, a branch pushed from the session and never merged; the issue links to it.
   Screenshots come from the session's headless Chrome at 390 x 664 and desktop width.

## Consequences

- The engine and the run do not change; `tests/test_engine_budget.py` stays as it is. The new module is shared, not a
  satellite of the engine.
- `docs/architecture.md` gains shape light (the second plugin, the command, the drafts block) in the features that
  build it.
- Spikes S1 and S2 need the director in a claude.ai session; they run before `shape-light` and `shape-light-publish`
  are built.

## Amendments

- 2026-12-09, plan of #180 (`shape-light`), decision 1, after a local experiment (Claude Code 2.1.340, a directory
  marketplace, an isolated `CLAUDE_CONFIG_DIR`). An entry `source: "./"` with `strict: false` fails to load
  (« conflicting manifests »: the repo's `plugin.json` is read anyway). With `strict: true` and `skills` listed, only
  that skill loads but the plugin takes the name of the repo's `plugin.json`: `/runwright:shape-light`, not the
  `/runwright-shape:shape-light` of the feature. So the second plugin is a **folder of its own**,
  `plugins/runwright-shape/`, listed as `source: "./plugins/runwright-shape"`, with its own `.claude-plugin/plugin.json`
  (`name: "runwright-shape"`, **no `version`**: Claude Code then versions it by commit, so every merge on `main` reaches
  the cloud with no change to the release) and its one real file, `skills/shape-light/SKILL.md`. Everything else is a
  relative symbolic link into the repo, never a copy: `cli` (to the repo's `bin`), `runwright`, `config`, `philosophy`, and
  `skills/{product,architect,ux,ddd}`. Installed, the links are copied as real files into the cache, so the plugin
  root holds the layout the resolver expects (`<root>/skills/<skill>`, `<root>/philosophy`, `<root>/config`) and
  `python3 <root>/cli/runwright instructions --role <role>` runs unchanged (`bin/runwright` takes its root as its folder's parent). A plugin's default `skills/` cannot be
  narrowed (a `skills` list only adds to it), so the four role skills also show as `/runwright-shape:<skill>`: accepted,
  the session loads them as skills the way `/runwright:shape` loads `/runwright:product`. What stays for spike S1 in a
  claude.ai session: the same links copied from a **GitHub** marketplace, and the slash name there.
- Same plan, decision 2: shape light runs the resolver with `RUNWRIGHT_HOME` set to a new empty folder, so no machine
  layer is read even where a `~/.runwright/` exists. The floor is Python 3.11 (checked: `bin/runwright instructions`
  runs under 3.11 and 3.12, and every module parses with the 3.11 grammar).
- 2026-12-09, building #180: the link to the repo's `bin` is named **`cli`**, not `bin`. `claude plugin validate
  plugins/runwright-shape` warns that claude.ai refuses a plugin with files in its `bin/` folder (Claude Code loads
  it), and shape light is the plugin enabled on claude.ai. The repo's `bin/` stays as it is for the `runwright`
  plugin, which claude.ai never enables. Shape light runs `python3 <root>/cli/runwright instructions --role <role>`;
  `bin/runwright` takes its root as its folder's parent, so the installed copy finds `<root>/runwright`.
- 2026-12-09, plan of #181 (`shape-light-publish`), decision 4. The pure module is `runwright/drafts.py`; the read-only
  command is `runwright drafts --repo <owner/name> --drafts <file>` (no wiring, no database, no GitHub, like
  `instructions`). The file is a drafts JSON or the specs pull request's description: the command finds the
  ```` ```json # runwright-drafts ```` block itself, so the block is parsed in code, once. It prints one JSON object,
  the issues in dependency order, each with `key`, `title`, `body`, `type`, `milestone`, `blocked_by` (draft keys or
  issue numbers) and `status` / `size` as `{field, value}`; the status value is `[queue] proposed`, never
  `publish_as` (shape light never publishes `ready`). Without `.runwright/config.toml`, `type`, `milestone`, `status`
  and `size` are `null` and `runwright` is `false`: plain issues. The skill's REST calls, from GitHub's REST
  reference (read 2026-12-09), the reads checked on bdridi/runwright: merge check and drafts by
  `GET /repos/{o}/{r}/pulls/{n}` (`merged`, `state`, `body`); find by exact title by listing
  `GET /repos/{o}/{r}/issues?state=all` (paginated, pull requests left out), never the search API, whose index lags
  behind an issue just created and would duplicate it on a rerun; create by `POST /repos/{o}/{r}/issues` with
  `type` (dropped silently without push access: read back) and `milestone` as its number
  (`GET /repos/{o}/{r}/milestones?state=all`); *Blocked by* by `POST .../issues/{n}/dependencies/blocked_by` with the
  blocker's `id` (not its number); fields by `GET .../issues/{n}/issue-field-values` then
  `POST .../issues/{n}/issue-field-values` (additive, never `PUT`, which clears the others) with the field's `id`
  from `GET /orgs/{org}/issue-fields` when the repo's `owner.type` is `Organization`, else `GET /user/issue-fields`
  (the signed-in user's own fields; `/users/{owner}/issue-fields` answers 404), and the option's name as value. Opening the pull request is `POST /repos/{o}/{r}/pulls`: `gh pr create` goes through GraphQL.
  Spike S2 confirms these paths through the cloud proxy; a refusal there is the fallback of decision 4, not a stop.
