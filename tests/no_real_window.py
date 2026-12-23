"""Imported by every test module that can reach the command line, the bridge or `terminal_window`: from then on, what
would drive a real application of the machine fails the test instead (`test_terminal_window.NoRealWindowTest` checks that
none forgets it)."""

from runwright import terminal_window

REAL_RUN, REAL_SPAWN = terminal_window._run, terminal_window._spawn


def _refused(args, *_, **__):
    raise AssertionError(f"a test reached the real applications of this machine: {args}")


terminal_window._run = terminal_window._spawn = _refused
