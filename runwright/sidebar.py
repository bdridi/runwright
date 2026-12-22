"""The bridge's sidebar: the list of the open sessions, by project, on the left of the bridge (ADR 0011, decision 8).

It reads the windows of Runwright's tmux server that carry a handle, and shows the chosen one in the bridge's right pane.
"""

import curses
import math
import os
import re
from collections.abc import Iterable
from typing import NamedTuple

from runwright import bridge, machine, routing
from runwright.adapters import tmux
from runwright.ports.sessions import MACHINE_GROUP

# Spaces, not tabs: tmux writes a tab as `_` when the locale is not UTF-8. The name comes last: it may hold spaces.
LISTING = "#{@runwright} #{window_id} #{P:#{?#{@runwright_agent},#{pane_id},}} #{session_name}:#{window_name}"
OF_A_RUN = re.compile(r"(\S+) (\S+-(?:\d+|req)-[0-9a-f]{4})")  # the window of a run or of its worker: `<kind> <run id>`
ENTRY_KINDS = {"name"}  # the kinds of lines that stand for their session
UP, DOWN = "up", "down"  # the marks of what is hidden above and below
EDGE = 2  # rows kept free above and below a session scrolled to: the marks cover the first and the last one

MOUSE = re.compile(r"\[<(\d+);\d+;(\d+)([Mm])")  # a report of the mouse (SGR form), after its Escape
LEFT, MOVED, WHEEL_UP, WHEEL_DOWN = 0, 32, 64, 65  # its buttons; MOVED is a bit, beside the button held
HOVER_SECONDS = 1.5  # tmux never says the mouse left the pane: a line it no longer moves on goes out by itself
# The band under the mouse, as (text, background) in 256 colours. The text is set too: the terminal's own would be
# unreadable the day the terminal changes its theme after it told it.
BANDS = {"light": (16, 253), "dark": (231, 238), "unknown": (16, 250)}
BACKGROUND = re.compile(r"\]11;rgb:([0-9a-f]{2})[0-9a-f]{0,2}/([0-9a-f]{2})[0-9a-f]{0,2}/([0-9a-f]{2})[0-9a-f]{0,2}", re.I)


class Entry(NamedTuple):
    """An open session. Without a pane, the director closed the agent's and kept the window."""
    group: str
    window: str
    label: str
    handle: str = ""
    pane: str = ""


class Line(NamedTuple):
    kind: str  # heading | name
    entry: Entry  # of a heading: the first one under it


class Segment(NamedTuple):
    text: str
    style: str  # heading | plain | shown | more
    lit: bool = False


class Mouse(NamedTuple):
    """What the mouse did, on which row of the pane."""
    button: int
    y: int
    pressed: bool


# ---------- the list ----------

def entries(listing: str) -> list[Entry]:
    """The sessions of a `LISTING`, the machine's group first; a window without a handle is not one."""
    found = [_entry(line) for line in listing.splitlines() if not line.startswith(" ")]
    return sorted(found, key=lambda entry: (entry.group != MACHINE_GROUP, entry.group))


def _entry(line: str) -> Entry:
    handle, window, pane, name = line.split(" ", 3)
    group, _, window_name = name.partition(":")
    return Entry(group, window, label(window_name), handle, pane)


def label(window_name: str) -> str:
    """The run first, for a run and its workers: they read as a group."""
    of_a_run = OF_A_RUN.fullmatch(window_name)
    return f"{of_a_run[2]}  {of_a_run[1]}" if of_a_run else window_name


def layout(entries: Iterable[Entry]) -> list[Line]:
    lines: list[Line] = []
    for entry in entries:
        if not lines or lines[-1].entry.group != entry.group:
            lines.append(Line("heading", entry))
        lines.append(Line("name", entry))
    return lines


# ---------- the view: `height` rows of the list, from `top` ----------

def clamp(top: int, lines: list[Line], height: int) -> int:
    return max(0, min(top, len(lines) - height))


def reveal(lines: list[Line], top: int, height: int, window: str | None) -> int:
    """Scroll just enough to see that session, clear of the marks."""
    rows = [row for row, line in enumerate(lines) if _window(line) == window]
    if rows:
        top = min(top, rows[0] - EDGE)
        top = max(top, rows[-1] + EDGE + 1 - height)
    return clamp(top, lines, height)


def at(lines: list[Line], top: int, height: int, y: int) -> str | None:
    """What stands on that row of the pane: the window of a session, a mark (`UP`, `DOWN`), or nothing."""
    if y == 0 and top > 0:
        return UP
    if y == height - 1 and _goes_on(lines, top, height):
        return DOWN
    return _window(lines[top + y]) if top + y < len(lines) else None


def hidden(lines: list[Line], top: int, height: int) -> tuple[int, int]:
    """How many sessions are out of view above and below, those under the marks included."""
    names = [row for row, line in enumerate(lines) if line.kind == "name"]
    above = sum(row <= top for row in names) if top > 0 else 0
    below = sum(row >= top + height - 1 for row in names) if _goes_on(lines, top, height) else 0
    return above, below


def pinned(lines: list[Line], top: int) -> str:
    """The project whose sessions are at the top of the view."""
    return next(line.entry.group for line in reversed(lines[:top + 1]) if line.kind == "heading")


def render(lines: list[Line], top: int, height: int, width: int, shown: str | None, lit: str | None) -> list[list[Segment]]:
    """The rows of the pane, from the first to the last one written; the marks cover the first and the last one."""
    rows = [_row(line, width, shown, lit) for line in lines[top:top + height]]
    above, below = hidden(lines, top, height)
    if top > 0:
        mark = f"▲ {above} more"
        rows[0] = [Segment(_fit(pinned(lines, top), width - len(mark)), "heading"), Segment(mark, "more")]
    if _goes_on(lines, top, height):
        rows[-1] = [Segment(f"▼ {below} more".rjust(width), "more")]
    return rows


def _row(line: Line, width: int, shown: str | None, lit: str | None) -> list[Segment]:
    if line.kind == "heading":
        return [Segment(_fit(line.entry.group, width), "heading")]
    mark, style = ("> ", "shown") if line.entry.window == shown else ("  ", "plain")
    return [Segment(_fit(mark + line.entry.label, width), style, line.entry.window == lit)]


def _window(line: Line) -> str | None:
    return line.entry.window if line.kind in ENTRY_KINDS else None


def _goes_on(lines: list[Line], top: int, height: int) -> bool:
    return top + height < len(lines)


def _fit(text: str, width: int) -> str:
    return (text if len(text) <= width else f"{text[:max(0, width - 1)]}…").ljust(width)


# ---------- the mouse ----------

def mouse_of(reply: str) -> Mouse | None:
    report = MOUSE.fullmatch(reply)
    return Mouse(int(report[1]), int(report[2]) - 1, report[3] == "M") if report else None


# ---------- the choice ----------

def step(entries: list[Entry], window: str | None, delta: int) -> str | None:
    """The session `delta` lines further, the names of the projects not counted."""
    windows = [entry.window for entry in entries]
    if window not in windows:
        return windows[0] if windows else None
    return windows[max(0, min(windows.index(window) + delta, len(windows) - 1))]


class Selection:
    """The line that is lit: by the keys, until another choice; by the mouse, as long as it moves there."""

    def __init__(self):
        self.clear()

    def moved_by_keys(self, window: str | None) -> None:
        self._window, self._ends = window, math.inf

    def hovered(self, window: str | None, now: float) -> None:
        self._window, self._ends = window, now + HOVER_SECONDS

    def clear(self) -> None:
        self._window, self._ends = None, math.inf

    def current(self, now: float) -> str | None:
        return self._window if now < self._ends else None


# ---------- the colours ----------

class Palette:
    """The colours of the terminal, as curses attributes; `theme` is what it said of its background."""

    def __init__(self):
        self.theme = "unknown"
        self._pairs: dict[tuple[int, int], int] = {}

    def band(self) -> int:
        if not curses.has_colors() or curses.COLORS < 256:
            return curses.A_REVERSE
        return self._pair(*BANDS[self.theme])

    def _pair(self, text: int, background: int) -> int:
        if (text, background) not in self._pairs:
            self._pairs[text, background] = len(self._pairs) + 1
            curses.init_pair(self._pairs[text, background], text, background)
        return curses.color_pair(self._pairs[text, background])


def attributes(segment: Segment, palette: Palette) -> int:
    if segment.lit:
        return palette.band()
    return {"heading": curses.A_BOLD, "more": curses.A_DIM}.get(segment.style, curses.A_NORMAL)


def theme_of(reply: str) -> str | None:
    """`light` or `dark`, from what a terminal answers when asked for its background."""
    background = BACKGROUND.fullmatch(reply)
    if background is None:
        return None
    red, green, blue = (int(part, 16) for part in background.groups())
    return "light" if 0.2126 * red + 0.7152 * green + 0.0722 * blue > 127 else "dark"


# ---------- the two tmux servers ----------

class Factory:
    """Runwright's sessions, as the bridge shows them: a client of their server, nested in the bridge's right pane."""

    def __init__(self, right_pane: str, call, ports, environ=os.environ, factory: str = tmux.SOCKET, view: str = bridge.SOCKET):
        self._right_pane, self._call, self._ports, self._environ = right_pane, call, ports, environ
        self._factory, self._view = factory, view
        self._client = self._tmux(view, ["display-message", "-p", "-t", right_pane, "#{pane_tty}"]).strip()

    def listing(self) -> str:
        return self._tmux(self._factory, ["list-windows", "-a", "-F", LISTING])

    def shown(self) -> str:
        """The window in the main area; none while the nested client is away."""
        clients = self._tmux(self._factory, ["list-clients", "-F", "#{client_tty} #{window_id}"]).splitlines()
        return next((window for client, window in map(str.split, clients) if client == self._client), "")

    def show(self, entry: Entry) -> None:
        """Show the agent's own pane and give it the keyboard, out of the mode (scrolled up, a menu) it was left in."""
        target = entry.pane or entry.window
        self._tmux(self._factory, ["switch-client", "-c", self._client, "-t", target, ";", "copy-mode", "-q", "-t", target])
        self.focus()

    def focus(self) -> None:
        """Give the keyboard to the session shown: a click on the sidebar had taken it."""
        self._tmux(self._view, ["copy-mode", "-q", "-t", self._right_pane, ";", "select-pane", "-t", self._right_pane])

    def home(self, entries: list[Entry]) -> Entry | None:
        """The first-mate, else the machine's first session."""
        first_mate = machine.registered_terminal(self._ports, routing.FIRST_MATE)
        machines = [entry for entry in entries if entry.group == MACHINE_GROUP]
        return next((entry for entry in entries if entry.handle == first_mate), machines[0] if machines else None)

    def close_bridge(self) -> None:
        self._tmux(self._view, ["kill-server"])

    def _tmux(self, server: str, args: list[str]) -> str:
        """What tmux answers; nothing when it refuses: the window may have closed in between."""
        code, output = self._call(args, server, tmux.outside_tmux(self._environ))
        return output if code == 0 else ""


def refreshed(factory: Factory, last_shown: str | None) -> tuple[list[Entry], str | None]:
    """The sessions open now and the window of the one shown, `""` when it is not one of them (a window the director
    opened by hand). `last_shown` is the former answer, None at the start: when it has closed, home is shown, now or as
    soon as it can be."""
    listed = entries(factory.listing())
    windows = [entry.window for entry in listed]
    home = factory.home(listed) if last_shown != "" and last_shown not in windows else None
    if home:
        factory.show(home)
    shown = factory.shown()
    if shown in windows:
        return listed, shown
    return listed, "" if last_shown in windows else last_shown
