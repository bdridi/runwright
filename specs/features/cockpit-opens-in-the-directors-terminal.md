# The cockpit opens itself in the director's terminal, on the first-mate

Source: the director, interactive shaping of 2026-12-21 (`shape-req-8853`): "it would be good to have access to the
first-mate".

## Problem

With Orca, the first-mate was always one click away in Orca's window. With tmux, nothing is on screen until the
director opens a terminal and types `runwright cockpit`: after a setup, an upgrade or a reboot, reaching the first-mate
takes a gesture they must remember.

## Proposal

Runwright opens the cockpit itself, in a new window of the director's terminal application, showing the first-mate:
at the end of `runwright setup` and `runwright upgrade`, and on `runwright cockpit --open`. The terminal application is
a machine setting, `[cockpit] terminal`; empty, it is the operating system's own (Terminal on macOS). `runwright setup`
asks for it the first time and writes the answer.

## Criteria

**C1: by default, the system's terminal.**
Given a Mac whose `~/.runwright/config.toml` names no terminal, when the director runs `runwright cockpit --open`,
then a new Terminal window opens with the cockpit showing the first-mate, ready to be typed to.

**C2: the director's terminal when they chose one.**
Given `[cockpit] terminal = "Ghostty"`, when `runwright setup` ends, then the cockpit opens in a new Ghostty window, on
the first-mate. Given a terminal Runwright cannot open (`"Hyper"`), then setup and `runwright cockpit --open` open
nothing, say which ones they can open, and give the command to type by hand; `runwright doctor` reports the setting.

**C3: no screen, no window.**
Given a machine reached over SSH or without a display, when `runwright cockpit --open` or `runwright setup` runs,
then no window is attempted, and the output says to type `runwright cockpit` in the current terminal.

**C4: setup asks once.**
Given a first `runwright setup` on a Mac, then it proposes Terminal and the other terminal applications it finds
installed among those it can open, writes the director's choice in `~/.runwright/config.toml`, and does not ask
again on the next setup.

## Out of scope

- Opening the cockpit when the machine starts or the director logs in.
- A notification when the first-mate needs the director while no cockpit is open.
- Linux and Windows terminal applications: on them the director types `runwright cockpit`.
- Reaching the first-mate from a phone: its Remote Control session already does, when it is on.
