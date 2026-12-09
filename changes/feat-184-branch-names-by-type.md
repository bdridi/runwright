Branches are now named by issue type, `<prefix>/<issue>-<slug>`, from a new layered `[branches]` table.
  New branches no longer start with `runwright/`: a project whose CI or branch protection matches `runwright/*` must
  match the new prefixes (`feat/`, `fix/`, `chore/`, `spike/`, `shape/` by default, or its own `[branches]`).
  Existing branches keep their name; an invalid prefix is refused before any branch is created, and `doctor` reports it.
