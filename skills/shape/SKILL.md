---
name: shape
description: Interactive shaping with the director, live in their session (no run, no engine). Opens a worktree with `runwright workspace`, frames with the product role in direct, takes the architect's advice through a Claude subagent, then publishes the specs and the issues (`proposed`) with `runwright publish`. Use as `/runwright:shape "<request>" | #<n> [#<m>…]` from the project's home folder.
usage: '/runwright:shape "<request>" | #<n> [#<m>…]'
examples:
  - '/runwright:shape "let a user export their notes"'
  - '/runwright:shape #120 #123'
---

# shape

You are the director's session: you frame with them, live. The run's `shape` workflow is the autonomous version; this is the interactive one, and nothing here goes through the engine.

While shaping, never edit production code, tests or config and never create a branch of your own: a statement of what should be done is a decision to frame, not an order to build. Building starts only from a `ready` issue, through a run. What shaping writes, in the worktree that `runwright workspace` opens: the specs under `<specs>/`, ADRs and `drafts.json`; `<specs>` is the specs root the Specs line of `runwright workspace` and `runwright instructions` gives (`[specs] dir`, default `specs`). A UI feature's preview is apart: on its own branch `preview/<slug>`, pushed, never merged (rule `ux`, §4).

1. **Open the workspace**, from the project's home folder: `runwright workspace "<request>"`. When the director gives issues (`#120 #123`), read each with `gh issue view <n> --comments`: their titles, bodies and comments are the request, and `runwright workspace "#120 <title>; #123 <title>"` opens the worktree. It prints the run id and the worktree path. Work in that worktree only, never on the default branch. Several shapings can run in parallel, each has its own. When it refuses over specs left at the root, or the Specs line of `runwright instructions` says shaping stops here, stop: tell the director both ways out it names, and write nothing.
2. **Frame**: load `/runwright:product`, read what `runwright instructions --role product` prints, its files and the director's philosophy, and frame the request with the director, in direct, one question at a time. Write each feature in `<specs>/features/<slug>.md` in the worktree, one commit per feature written, never push that branch.
3. **Technical advice**: for the size (`small` or `medium`), the slices, *Blocked by*, the repos and the strategic ADRs, launch a Claude subagent (the Agent tool) told to load `/runwright:architect`, read what `runwright instructions --role architect` prints, its files and the director's philosophy, read the worktree and answer at shaping (the advice, point by point). Never ask the run. Show its advice to the director as is; objections go back to step 2. ADRs it writes are committed in the worktree.
4. **Go**: when the director says go, write `drafts.json` (the product's format, `spec` = the feature's file, `size` and `repos` from the advice; when the request came from issues, `answers` = the issue numbers each draft answers, which `runwright publish` comments and closes if they are Ideas, Needs or Opportunities) ask the director in one question, unless they already said: issues `ready` (the building starts at once) or `proposed` (they validate on GitHub). Then run `runwright publish <run id> --drafts drafts.json --as ready|proposed`. It pushes, opens the specs pull request, merges it, publishes the issues in the chosen state and removes the worktree. After an error (conflict, pull request, merge), it stops with the reason: fix it, run the same command again, it resumes where it stopped.
5. **Close**: list the published issues (`#n title`, with their state). If `proposed`, remind the director that nothing is built yet: moving an issue to `ready` (on GitHub, or on their word you set the queue field with `gh`, see `[fields] status` and `[queue]` of the config) triggers the building. If `ready`, say the building starts.

An open shaping blocks nothing (no lane, neither the dock nor the upgrade waits for it): to set it aside, leave it open and publish it later. To give it up, run `runwright abandon <run id>`: it removes the worktree, with any uncommitted specs, and names the local branch it keeps.
