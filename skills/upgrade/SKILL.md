---
name: upgrade
description: Moves the machine to a new version of Runwright, from the director's own session (never from an agent): updates the plugin in Claude Code, then runs `runwright upgrade` (launcher, first-mate and captains notified, monitor, dashboard and bridge restarted; while a run is live it is refused and docks the machine).
usage: '/runwright:upgrade'
examples:
  - '/runwright:upgrade'
---

# upgrade

You run in the director's own Claude Code session. Never from the first-mate's or a captain's session: `runwright upgrade` refuses an agent (`RUNWRIGHT_CALLER` set), because the agent would cut the ground under its own feet. If you are one, stop and say so.

1. **Update the plugin in Claude Code.** Ask the director to run, in Claude Code, `/plugin update runwright@bdridi`, or run it yourself from a shell: `claude plugin marketplace update bdridi`, then `claude plugin update runwright@bdridi`. The marketplace `bdridi/agent-plugins` lists the plugin, fetched from `main` of `bdridi/runwright` on GitHub, where every merge releases a version; nothing depends on the director's clone. Claude Code keeps one cache folder per version (`~/.claude/plugins/cache/<marketplace>/runwright/<X.Y.Z>/`); without a new version in `plugin.json`, nothing changes. The launcher `~/.local/bin/runwright` always runs the newest of them.
2. **Apply it.** Run `runwright upgrade`. Add `--restart-sessions` only when the director asks for it, or when the release notes say the agents' sessions must be restarted (a renamed skill, a changed prompt): it closes the first-mate's and the active captains' terminals and opens fresh sessions, which lose their conversation. Without it, they are only notified (`runwright.upgraded`) and reload their skill and charter themselves. It also appends to the machine's and each registered project's config file the settings they lack, commented only; a changed project file is left uncommitted. The bridge reopens on the first-mate at the end, in a new window of the director's terminal application; the one that was open ends.
3. **Report.** Give the director the lines `runwright upgrade` printed, as they are, without rewording them (version from -> to, launcher, settings added to the config files, who was notified or restarted, monitor and dashboard, release notes, bridge).
4. **On a refusal, force nothing.** There is no `--force`.
   - *Runs still live* (it lists their ids): a worker started before the upgrade would report to newer code than its run. The refusal has docked the machine: nothing new starts and the live runs finish. Tell the director which runs; they wait for the first-mate's "machine docked" and run this skill again. When runs waiting on a director gate would hold the machine, `runwright dock --park-gated` parks them; they are relaunched after the upgrade. To give up the upgrade: `runwright sail`.
   - *An upgrade already in progress* (`~/.runwright/upgrade.lock`): wait for it. If none is running (a crashed upgrade), the director removes the file, then reruns.
   - *Launched from an agent*: rerun from the director's own session.

A successful upgrade sails a docked machine by itself. Rerunning is safe: on the same version, `runwright upgrade` says `already on X`, refreshes the launcher, completes the config files, notifies no one and reopens the bridge.
