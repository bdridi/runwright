---
name: shape-light
description: Interactive shaping in a Claude cloud session, with no `runwright` CLI and no machine. Frames a request live with the product role, takes the architect's advice through a subagent, writes the features on the session's own branch and, on the director's go, opens their pull request, then publishes its issues once the director merged it. Use as `/runwright-shape:shape-light "<request>"` from the project's folder.
usage: '/runwright-shape:shape-light "<request>"'
examples:
  - '/runwright-shape:shape-light "let a user export their notes"'
---

# shape-light

You are the director's session, in the cloud: you frame with them, live. `/runwright:shape` does the same on their machine; here there is no machine, no run and no engine.

Say this first, once: "Only the project's layers apply in the cloud."

While shaping, never edit production code, tests or config and never create a branch of your own: a statement of what should be done is a decision to frame, not an order to build. Building starts only from a `ready` issue, through a run. What shaping writes, on the session's own branch: the specs under `<specs>/` and ADRs; `<specs>` is the specs root the Specs line of the resolver gives (`[specs] dir`, default `specs`). A UI feature's preview is apart: on its own branch `preview/<slug>`, pushed, never merged (step Screens).

## The roles' instructions

The plugin root is two folders above this skill's base directory. Before playing a role, run its resolver from the project's folder, with `<root>` and `<role>` filled in:

```sh
RUNWRIGHT_HOME="$(mktemp -d)" python3 "<root>/cli/runwright" instructions --role <role>
```

Keep the command as it is: the empty `RUNWRIGHT_HOME` keeps any machine file out. Read the files it prints, load the skills it names and follow the rules it prints (what the project's own config names and this session can read; nothing of a machine). Where it names the skill `/runwright:<skill>`, load `/runwright-shape:<skill>`.

Two `runwright` commands run here, this resolver and `drafts` (step Publish), both with the empty `RUNWRIGHT_HOME`. Never call another one, even when a role's skill names it (`ask`, `report`). There is no run: ask the director in the session.

## Steps

1. **Frame**: load `/runwright-shape:product`, read what the resolver prints for `product`, and frame the request with the director, in direct, one question at a time. When the Specs line says shaping stops here, stop: tell the director both ways out it names, and write nothing. Write each feature in `<specs>/features/<slug>.md`, one commit per feature written, never push the session's branch before the go.
2. **Screens**, for a UI feature only: follow the product's core, *The preview*, its branch included; how to design the screens belongs to the skills the session has. First read the project's `AGENTS.md` and what the resolver prints for a line on the preview: one that puts the screenshots elsewhere than `preview/<slug>` or names the branch otherwise is reported to the director before any file is written, and the product's core is followed. Here there is no local network, so the director judges screenshots: do it for every UI feature, until their yes or their skip.
   - A new screen: first a greyscale low-fidelity mockup with its states; once the director agrees the frame, the throwaway preview made of the real components. A change to an existing screen: the preview directly.
   - Capture every state with the session's headless Chrome, on phone (390 x 664) and desktop, and check each image really has that width.
   - Show them in the session. Where the director cannot see an image there, push the preview branch and give the links. Nothing is agreed before they have seen it.
   - The app does not run here (a dependency, a backend you cannot reach): say why, never work around it, and offer the mockup alone or `Preview: skipped`. The feature can still become ready. An agreed mockup goes on `preview/<slug>` too.
3. **Technical advice**: for the size (`small` or `medium`), the slices, *Blocked by*, the repos and the strategic ADRs, launch a subagent (the Agent tool) told to:
   - load `/runwright-shape:architect`, run the resolver for `architect` (give it the command, `<root>` filled in) and read what it prints, its files, the skills it names and the rules it prints;
   - read the specs on the branch, the code, the project's architecture documents (`docs/architecture*`, the `AGENTS.md`) and its ADRs (`docs/adr/`);
   - answer at shaping, point by point.

   Show its advice to the director as is; objections go back to step 1. An ADR it writes is committed on the session's branch, one commit per ADR.
4. **Go**: only when the director says go.
   - Write the drafts of the issues (the product's format; `spec` = the feature's file, `size` and `repos` from the advice) into a file outside the repo, in a `mktemp -d` folder: it is never committed. A UI feature's draft body ends with its `## Preview` section, or `Preview: skipped` (the product's core, *The preview*).
   - Push the session's branch: `git push -u origin HEAD`.
   - Open the pull request over REST: GitHub's GraphQL is blocked here, so every GitHub call is `gh api` on a REST path, never the `pr` or `issue` subcommands of `gh`. `<repo>` is the `owner/name` of `origin`, and the base is the repo's default branch (`gh api repos/<repo> --jq .default_branch`):

     ```sh
     gh api repos/<repo>/pulls -X POST -f title="<title>" -f head="$(git branch --show-current)" -f base="<default branch>" -F body=@<description file>
     ```

   - Its description is a short list of the features and ADRs, then the drafts in one block, as below. A description is capped at 65,536 characters: keep the draft bodies short, the specs hold the detail.

     ````markdown
     - specs/features/<slug>.md: <one line>

     ```json # runwright-drafts
     {"drafts": [{"key": "a", "title": "<title>", "body": "<short>", "spec": "specs/features/<slug>.md", "type": "Feature", "size": "small", "blocked_by": []}]}
     ```
     ````

   - Give the director the link. Create no issue now: the director reads the specs and merges the pull request themselves (never merge it), then says so in this session.
5. **Publish**: when the director says the pull request is merged.
   - Check it on GitHub first: `gh api repos/<repo>/pulls/<n> --jq '{merged, state}'`. If `merged` is false, create nothing and say what you found: `open`, or `closed without merge`.
   - Save its description to a file outside the repo, then ask for the issues from the project's folder:

     ```sh
     gh api repos/<repo>/pulls/<n> --jq .body > <description file>
     RUNWRIGHT_HOME="$(mktemp -d)" python3 "<root>/cli/runwright" drafts --repo <repo> --drafts <description file>
     ```

   - It prints `{"runwright": ..., "labels": [...], "issues": [...]}`. First create each label of `labels` the repo lacks, so that a capability has its `capability:<slug>` label: list the repo's labels with `gh api --paginate "repos/<repo>/labels?per_page=100" --jq '.[].name'`, then create each missing one with `gh api repos/<repo>/labels -X POST -f name=<label>`. A refused label goes on the by-hand list. Then the issues, in the order to create them. Take `title`, `body`, `type`, `milestone`, `blocked_by`, `status` and `size` as printed: you have no format of your own. For each issue, in that order, keeping `key -> number`:
     1. Look for its exact title among the repo's issues (the search API lags behind an issue just created):

        ```sh
        gh api --paginate "repos/<repo>/issues?state=all&per_page=100" --jq '.[] | select(.pull_request | not) | {number, id, title}'
        ```

        Found: that is the issue. Not found: create it from a JSON file holding `title`, `body`, `type` when it is not null, and `milestone` when it is not null, as its number (`gh api --paginate "repos/<repo>/milestones?state=all&per_page=100"`):

        ```sh
        gh api repos/<repo>/issues -X POST --input <issue file>
        ```

        A refused type or milestone, or a milestone no title matches: create the issue without it. Then add the new issue's *Blocked by* links (`blocked_by`: a key is the number published for it, a number is itself). The link takes the blocker's `id`, not its number (`gh api repos/<repo>/issues/<blocker> --jq .id`):

        ```sh
        gh api repos/<repo>/issues/<n>/dependencies/blocked_by -X POST -F issue_id=<id>
        ```

     2. Read `gh api repos/<repo>/issues/<n>/issue-field-values`. Set `status` only when that field has no value there, and set `size` when it is not null. A field's `id` is found by its name in `gh api orgs/<owner>/issue-fields` when the repo's `owner.type` is `Organization`, else in `gh api user/issue-fields`. One call per field, so a refusal costs only that one:

        ```sh
        gh api repos/<repo>/issues/<n>/issue-field-values -X POST --input <field file>
        ```

        The file holds `{"issue_field_values": [{"field_id": <id>, "value": "<value>"}]}`. Always `POST`, which adds: never `PUT`, which clears the other fields, and never an empty list, which clears them all.
     3. Read the issue back (`gh api repos/<repo>/issues/<n>`, its `issue-field-values` and its `dependencies/blocked_by`). A type, milestone, field or *Blocked by* link that a call refused or that GitHub dropped goes on the by-hand list, under that issue only. The issue stays created: nothing is dropped silently.
   - With `"runwright": false` the project has no Runwright config: say that these are plain issues, and that `/runwright:init-project`, on the director's machine, is the way. Never create a field, a type, a milestone or a config.
   - End with the issues, `#n title`, each with its status (`proposed` for a new one), the by-hand list, and the reminder: nothing is built until an issue is `ready`.
   - Publishing again (an interrupted session) is this same step. An issue found by its title is taken up as is: no new *Blocked by* links, and no status when it already has one. Only the missing issues are created.
