# Developing Runwright

- Every change adds one release fragment in its last commit: `changes/<fix|feat>-<issue>-<slug>.md`, one line in
  English (see `changes/README.md`). Never edit `.claude-plugin/plugin.json` nor `release.md`: the release workflow
  does it on merge.
- The engine's budget is a signal (`AGENTS.md`): if the remedy does not fit, stop and ask the architect.
