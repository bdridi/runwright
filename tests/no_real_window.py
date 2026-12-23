"""Imported by every test module that can reach the command line, the bridge or `terminal_window`: from then on, what
would drive a real application of the machine fails the test instead, and what asks tmux with the environment of the
process finds a folder of the tests, never the director's servers (`test_terminal_window.NoRealWindowTest` checks both, and that
no module forgets this one)."""

import atexit
import os
import shutil
import tempfile

from runwright import terminal_window

REAL_RUN, REAL_SPAWN = terminal_window._run, terminal_window._spawn


def _refused(args, *_, **__):
    raise AssertionError(f"a test reached the real applications of this machine: {args}")


terminal_window._run = terminal_window._spawn = _refused
os.environ["TMUX_TMPDIR"] = tempfile.mkdtemp(prefix="rw")
atexit.register(shutil.rmtree, os.environ["TMUX_TMPDIR"], ignore_errors=True)

NO_SCREEN = terminal_window.TerminalWindows(_refused, _refused, {}, "linux", [])  # a machine where no window can open
