# The bridge opens itself in the director's terminal, on the first-mate

Source: the director, interactive shaping of 2026-12-21 (`shape-req-8853`): "it would be good to have access to the
first-mate".

## Problem

With Orca, the first-mate was always one click away in Orca's window. With tmux, nothing is on screen until the
director opens a terminal and types `runwright bridge`: after a setup, an upgrade or a reboot, reaching the first-mate
takes a gesture they must remember.

## Proposal

Runwright opens the bridge itself, in a new window of the director's terminal application, showing the first-mate:
at the end of `runwright setup` and `runwright upgrade`, and on `runwright bridge --open`. The terminal application is
a machine setting, `[bridge] terminal`; empty, it is the operating system's own (Terminal on macOS). `runwright setup`
asks for it the first time and writes the answer.

## Criteria

**C1: by default, the system's terminal.**
Given a Mac whose `~/.runwright/config.toml` names no terminal, when the director runs `runwright bridge --open`,
then a new Terminal window opens with the bridge showing the first-mate, ready to be typed to.

**C2: the director's terminal when they chose one.**
Given `[bridge] terminal = "iTerm2"`, when `runwright setup` ends, then the bridge opens in a new iTerm2 window, on
the first-mate. Given a terminal Runwright cannot open (`"Hyper"`), then setup and `runwright bridge --open` open
nothing, say which ones they can open, and give the command to type by hand; `runwright doctor` reports the setting.

**C3: no screen, no window.**
Given a machine reached over SSH or without a display, when `runwright bridge --open` or `runwright setup` runs,
then no window is attempted, and the output says to type `runwright bridge` in the current terminal.

**C4: setup asks once, and never opens a second bridge.**
Given a first setup on a Mac, then the director is asked once which terminal application to use, among Terminal and
the others installed that Runwright can open (in `/runwright:setup`, the skill asks it), and the answer is written in
`~/.runwright/config.toml`; the next setup does not ask again. Given a bridge already open, `runwright bridge --open`
says so and opens no second window; `runwright upgrade` closes the old bridge and opens the new one.

## Out of scope

- Opening the bridge when the machine starts or the director logs in.
- A notification when the first-mate needs the director while no bridge is open.
- Linux and Windows terminal applications: on them the director types `runwright bridge`.
- Reaching the first-mate from a phone: its Remote Control session already does, when it is on.
