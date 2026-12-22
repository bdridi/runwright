# Diagnosing Runwright itself

- Reproduce with the fakes only: `FakeCodeHost`, `FakeMail`, `FakeWorktrees`, `FakeSessions`, `SqliteStore(":memory:")`,
  or the `Bench` of `tests/test_e2e.py` to play a whole workflow. Never the real GitHub, never the real tmux.
- The run that saw the defect is in the machine's base: read it, never write it:
  `sqlite3 -readonly ~/.runwright/runwright.db "SELECT kind, node, data_json FROM events WHERE run_id = '<run>'"`.
- The defect may live in a skill (`skills/<role>/SKILL.md`) or a workflow (`workflows/*.yaml`), not in the code: say
  so, and reproduce what you can (a workflow that loads, a prompt that lacks a line) with a test.
- A remedy that grows the engine (`runwright/engine.py` and its satellites) past its budget is not a remedy: say so in
  the risk, and tighten the merge gate.
- Everything is in English: test names, docstrings, comments and messages shown to people (`AGENTS.md`).
