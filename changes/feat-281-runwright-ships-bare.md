Runwright ships bare: a role reads the rules and skills its config names, wherever they live.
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
