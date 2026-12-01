---
name: init-project
description: Bootstraps a project for Runwright, once: its `.runwright/config.toml` (project, repos, proof command, overridden roles), its AGENTS.md, and the GitHub issue types and fields (Size, Mode) of its queue. Use in a project's home folder before the first launch, or when `runwright launch` refuses for lack of a config.
---

# init-project

You bootstrap the current project, from its home folder. Ask the director only what you cannot read from the repo, and show what you write before writing it.

1. **`.runwright/config.toml`**:

```toml
project = "<owner>/<repo>"     # the GitHub repo that holds the issues
# Without `repos`, the project is one repo: this folder. A multi-repo project lists each, in the order its developers
# usually play:
# [[repos]]
# name = "specs"                     # the home: specs and plans, never code unless an issue names it
# path = "<absolute path of its clone>"
# role = "home"
# [[repos]]
# name = "api"
# path = "<absolute path of its clone>"
# proof = "<the proof command of this repo>"

[proof]
command = "<the command whose success means green, e.g. make test>"

# optional: override a role, or add a project workflow in .runwright/workflows/
[roles.reviewer]
model = "opus"
```

   The proof is the project's: it reads only its own worktree, never another repo's folder. Merging rules: `config/default.toml`, then the machine, then this file.
2. **`AGENTS.md`**: create it, or add to the existing one (never overwrite) the project's technical rules and its domain notes, the common rules to load (`tdd`, `bdd`, `ddd`, `clean-code`, `ux` when it has screens), and, for a UI, how to run a preview. Rules say what, never with what.
3. **GitHub**: the issue types `Feature`, `Bug`, `Task`, `Slice`, and the fields `Size` (S, M) and `Mode` (assisted, autopilot) on the repo owner's issues. If GitHub refuses (a personal account needs `gh auth refresh -h github.com -s user`), give the director the message as is.
4. **Check**: `runwright workflows --project <alias>`, and tell the director what was created, what already existed (never modified), and what is left for them.

Change only these files, plus `.gitignore`; on GitHub only the types and fields.
