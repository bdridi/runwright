---
name: orca-upgrade-check
description: Evaluates, before the director upgrades Orca, what the new Orca version changes for Runwright, and the adaptations to plan. Read-only: compares the installed Orca with the target (release notes, CLI help, server bundle) against every `orca` call of the adapter, runs a rehearsal on a scratch box, and reports a verdict (safe, adapt first, hold).
usage: '/runwright:orca-upgrade-check [<target version>]'
examples:
  - '/runwright:orca-upgrade-check'
  - '/runwright:orca-upgrade-check 1.5.0'
---

# orca-upgrade-check

Run it in the director's session before updating Orca. Never upgrade Orca yourself. Change nothing on the machine: the only writes are the scratch files in the session's scratchpad and, on the director's yes, issues filed for the adaptations.

Lessons it encodes: the Orca update of 2026-12-19 (1.4.315) left the first-mate box bound to an orphaned terminal; `runwright check` failed with `stable_pane_required` and the monitor could not wake the agents (#250). Orca restarts invalidate terminal handles, pane identities and Run coordinators.

## Steps

1. **Versions.** Installed: `orca --version`. Target: the argument, else the latest release (release notes on the Orca repo/site; `app-update.yml` in `/Applications/Orca.app/Contents/Resources` names the feed). Note the Runwright version (`runwright doctor`).
2. **Surface used.** List every `orca` command Runwright runs: `grep -n '"orchestration"\|"terminal"\|"worktree"\|run-use\|run-create' runwright/adapters/orca.py` in the plugin (`~/.claude/plugins/cache/runwright/runwright/<version>/`), plus the env variables it strips or relies on (`CALLER_EVIDENCE`, `AGENT_SESSION_IDENTITY`, `ORCA_*`).
3. **What changed.** Read the release notes between the two versions for: orchestration, runs, coordinators, terminals, pane identity, handles, the CLI flags, hooks (`ORCA_AGENT_HOOK_*`), env variables. If the target is installable without launching, extract its bundle (`app.asar`, `orcad-template/orcad-server.js`) in a new empty directory and grep the error codes (`stable_pane_required`, `consumer_fenced`, `run_required`…) and the flags of each command used. Compare with the installed version's `--help` of each command.
4. **Rehearsal.** With the installed version, check the invariants an upgrade must keep, on a scratch address (never the real boxes): `orca status`, `orca terminal show --terminal $ORCA_TERMINAL_HANDLE --json` (`paneRuntimeId` not -1), `orca orchestration check --terminal <own handle> --peek --json`, and `runwright doctor`. Record the result as the baseline to repeat after the upgrade.
5. **Impact table.** One line per Runwright use: command or variable, Orca change, risk (none, watch, breaks), adaptation, owner (adapter, setup, doctor, skill).
6. **Verdict.** `safe` (nothing breaks), `adapt first` (list the adaptations; propose to file them as Tasks, `runwright file-issue --runwright --type Task`, on the director's yes), or `hold` (a break with no adaptation yet).
7. **Upgrade runbook**, whatever the verdict: no live run (`runwright status`; `runwright dock` on the director's word), upgrade Orca, restart it, then `runwright doctor`, `orca terminal show` on the first-mate, monitor and dashboard terminals (`orphaned` false, `paneRuntimeId` not -1), `runwright check`. If a box points at an orphaned terminal: `orca orchestration run-use --id <box run>` from the live terminal, then update the box's `terminal` in `~/.runwright/orca-boxes.json` (backup first). Then `runwright sail`.

## Report

Verdict first, then the impact table, the adaptations (with the issues filed, if any), and the runbook. English, short.
