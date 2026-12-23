"""The bridge's sidebar: the list of the open sessions, by project, on the left of the bridge (ADR 0011, decision 8).

It reads the windows of Runwright's tmux server that carry a handle, and shows the chosen one in the bridge's right
pane.
"""

import contextlib
import curses
import math
import os
import re
import shlex
import sys
import time
import unicodedata
from collections.abc import Iterable
from typing import NamedTuple

from runwright import bridge, machine, routing
from runwright.adapters import tmux
from runwright.ports.sessions import MACHINE_GROUP, SessionsUnavailable

# Spaces, not tabs: tmux writes a tab as `_` when the locale is not UTF-8. A field may be empty; the name comes last: it
# may hold spaces, which would shift the others' fields.
LISTING = ("#{@runwright} #{window_id} #{P:#{?#{@runwright_agent},#{pane_id},}} #{s/ /_/:@runwright_cli} #{s/ /_/:@runwright_model} "
           "#{session_name}:#{window_name}")
OF_A_RUN = re.compile(r"(\S+) (\S+-(?:\d+|req)-[0-9a-f]{4})")  # the window of a run or of its worker: `<kind> <run id>`
TOOLS = {"claude": ("✻", 173), "codex": ("◆", 110)}  # agent tool -> its mark, one cell wide, and its colour among 256
NO_TOOL = ("▪", 245)  # the run, the monitor, the dashboard
EDGES = {"top": "╭╮", "bottom": "╰╯"}  # the frame of the session shown
OUTLINE = 173  # its colour
ENTRY_KINDS = {"name", "model"}  # the kinds of lines that stand for their session
UP, DOWN = "up", "down"  # the marks of what is hidden above and below
EDGE = 2  # rows kept free above and below a session scrolled to: the marks cover the first and the last one

HEADER_BORDER = 4  # cells of the header that stay the border's: two before its text, and a space on each side
SHORTEST_NAME = 10  # cells a name keeps in the header

REFRESH_SECONDS = 1  # when the session shown closes, tmux shows a neighbour until then
CLIENT_TRIES, CLIENT_PAUSE = 10, 0.05  # a client takes a few hundredths of a second to attach
KEY_WAIT, REPLY_WAIT = 500, 50  # milliseconds given to a key, and to what follows an Escape
LONGEST_REPLY = 64
ESCAPE, BELL = 27, 7
MOUSE_ON = "\033[?1000h\033[?1003h\033[?1006h"  # clicks, moves without a button, in the SGR form: read by hand, since
MOUSE_OFF = MOUSE_ON.replace("h", "l")         # curses takes a wheel turned down for a move
NO_WRAP = "\033[?7l"  # a character wider than expected is cut at the edge of the pane, it moves no other row
ASK_BACKGROUND = "\033]11;?\033\\"
ARROWS = {curses.KEY_UP: -1, ord("k"): -1, curses.KEY_DOWN: 1, ord("j"): 1}
PAGES = {curses.KEY_PPAGE: -1, curses.KEY_NPAGE: 1, UP: -1, DOWN: 1}  # the page keys, and a click on a mark
WHEEL_ROWS = 3
ENTER = (curses.KEY_ENTER, 10, 13)
MOUSE = re.compile(r"\[<(\d+);\d+;(\d+)([Mm])")  # a report of the mouse (SGR form), after its Escape
LEFT, MOVED, WHEEL_UP, WHEEL_DOWN = 0, 32, 64, 65  # its buttons; MOVED is a bit, beside the button held
HOVER_SECONDS = 1.5  # tmux never says the mouse left the pane: a line it no longer moves on goes out by itself
PLAIN, BOLD, DIM, REVERSE = "", "1", "2", "7"  # how a text is drawn, as SGR codes
# The band under the mouse, as (text, background) in 256 colours. The text is set too: the terminal's own would be
# unreadable the day the terminal changes its theme after it told it.
BANDS = {"light": (16, 253), "dark": (231, 238), "unknown": (16, 250)}
BACKGROUND = re.compile(r"\]11;rgb:([0-9a-f]{2})[0-9a-f]{0,2}/([0-9a-f]{2})[0-9a-f]{0,2}/([0-9a-f]{2})[0-9a-f]{0,2}", re.I)


# tmux draws an emoji and what completes it (a joined emoji, a skin tone) in the two cells of the first one.
JOINER, EMOJI_STYLE, SKIN_TONES = "\u200d", "\ufe0f", range(0x1F3FB, 0x1F400)
WIDE = {"W", "F"}  # the classes of East Asian width that take two cells
NO_CELL = {"Mn", "Me", "Mc", "Cf"}  # the categories drawn over the character before


class Entry(NamedTuple):
    """An open session. Without a pane, the director closed the agent's and kept the window."""
    group: str
    window: str
    label: str
    handle: str = ""
    pane: str = ""
    cli: str = ""  # its agent tool, none for a process that runs no agent
    model: str = ""


class Line(NamedTuple):
    kind: str  # heading | name | model | gap | top | bottom: the edges of the frame
    entry: Entry  # of a heading: the first one under it


class Segment(NamedTuple):
    text: str
    style: str  # heading | plain | tool:<cli> | model | outline | more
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
    handle, window, pane, cli, model, name = line.split(" ", 5)
    group, _, window_name = name.partition(":")
    return Entry(group, window, label(window_name), handle, pane, cli, model)


def label(window_name: str) -> str:
    """The run first, for a run and its workers: they read as a group."""
    of_a_run = OF_A_RUN.fullmatch(window_name)
    return f"{of_a_run[2]} {of_a_run[1]}" if of_a_run else window_name


def mark(cli: str) -> tuple[str, int]:
    return TOOLS.get(cli, NO_TOOL)


def header(entry: Entry, width: int) -> str:
    """The line above the main area, in tmux's own format, where `#` and `%` count double. A long name is cut rather than
    the project and the model."""
    character, colour = mark(entry.cli)
    where = "".join(f" · {word}" for word in (entry.group, entry.model) if word)
    words = fit(entry.label, max(SHORTEST_NAME, width - cells(f"{character} {where}"))).rstrip() + where
    return f"#[fg=colour{colour}]{character}#[default] {words.replace('#', '##').replace('%', '%%')}"


def layout(entries: Iterable[Entry], shown: str | None) -> list[Line]:
    """The lines of the list. The free rows before and after the session shown hold the edges of its frame: no line moves
    when another one is shown."""
    lines: list[Line] = []
    for entry in entries:
        if not lines or lines[-1].entry.group != entry.group:
            lines += [Line("heading", entry), Line("gap", entry)]
        if entry.window == shown:
            lines[-1] = Line("top", entry)
        lines.append(Line("name", entry))
        if entry.model:
            lines.append(Line("model", entry))
        lines.append(Line("bottom" if entry.window == shown else "gap", entry))
    return lines


# ---------- the view: `height` rows of the list, from `top` ----------

def clamp(top: int, lines: list[Line], height: int) -> int:
    return max(0, min(top, len(lines) - height))


def reveal(lines: list[Line], top: int, height: int, window: str | None) -> int:
    """Scroll just enough to see that session, clear of the marks."""
    rows = [row for row, line in enumerate(lines) if line.kind in ENTRY_KINDS and line.entry.window == window]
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


def render(lines: list[Line], top: int, height: int, width: int, shown: str | None,
           lit: str | None) -> list[list[Segment]]:
    """The rows of the pane, from the first to the last one written; the marks cover the first and the last one."""
    rows = [_row(line, width, shown, lit) for line in lines[top:top + height]]
    above, below = hidden(lines, top, height)
    if top > 0:
        more = f"▲ {above} more"
        rows[0] = [Segment(fit(pinned(lines, top), width - cells(more)), "heading"), Segment(more, "more")]
    if _goes_on(lines, top, height):
        rows[-1] = [Segment(f"▼ {below} more".rjust(width), "more")]
    return rows


def _row(line: Line, width: int, shown: str | None, lit: str | None) -> list[Segment]:
    if line.kind == "heading":
        return [Segment(fit(line.entry.group, width), "heading")]
    if line.kind == "gap":
        return [Segment(" " * width, "plain")]
    if line.kind in EDGES:
        left, right = EDGES[line.kind]
        return [Segment(f"{left}{'─' * (width - 2)}{right}", "outline")]
    side = Segment("│", "outline") if line.entry.window == shown else Segment(" ", "plain")
    return [side, *_inside(line, width - 2, line.entry.window == lit), side]


def _inside(line: Line, width: int, lit: bool) -> list[Segment]:
    if line.kind == "model":
        return [Segment(fit(f"   {line.entry.model}", width), "model", lit)]
    character, _ = mark(line.entry.cli)
    return [Segment(f" {character}", f"tool:{line.entry.cli}", lit),
            Segment(fit(f" {line.entry.label}", width - 2), "plain", lit)]


def _window(line: Line) -> str | None:
    return line.entry.window if line.kind in ENTRY_KINDS else None


def _goes_on(lines: list[Line], top: int, height: int) -> bool:
    return top + height < len(lines)


def fit(text: str, width: int) -> str:
    """The text on exactly that many cells of the terminal, cut or filled."""
    text = unicodedata.normalize("NFC", text)
    if cells(text) > width:
        kept = 0
        while cells(text[:kept + 1]) < width:
            kept += 1
        text = f"{text[:kept]}…"
    return text + " " * (width - cells(text))


def cells(text: str) -> int:
    """The cells tmux draws that text on."""
    total = last = 0  # `last`: of the character being completed
    previous = ""
    for character in text:
        if character == EMOJI_STYLE:  # makes a narrow sign an emoji, on two cells
            added = 1 if last == 1 else 0
            last += added
        elif last == 2 and (previous == JOINER or ord(character) in SKIN_TONES):
            added = 0
        else:
            added = _cells_of(character)
            last = added or last
        total, previous = total + added, character
    return total


def _cells_of(character: str) -> int:
    if unicodedata.category(character) in NO_CELL:
        return 0
    return 2 if unicodedata.east_asian_width(character) in WIDE else 1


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
    """The colours of the terminal, as it is asked for them (SGR codes); `theme` is what it said of its background."""

    def __init__(self):
        self.theme = "unknown"

    def band(self) -> str:
        text, background = BANDS[self.theme]
        return f"38;5;{text};48;5;{background}" if self._has_colours() else REVERSE

    def text(self, colour: int) -> str:
        """That colour on the terminal's own background."""
        return f"38;5;{colour}" if self._has_colours() else PLAIN

    def _has_colours(self) -> bool:
        return curses.has_colors() and curses.COLORS >= 256


def attributes(segment: Segment, palette: Palette) -> str:
    if segment.lit:
        return palette.band()
    if segment.style.startswith("tool:"):
        return palette.text(mark(segment.style.removeprefix("tool:"))[1])
    if segment.style == "outline":
        return palette.text(OUTLINE)
    return {"heading": BOLD, "model": DIM, "more": DIM}.get(segment.style, PLAIN)


def painted(row: list[Segment], width: int, palette: Palette) -> str:
    """A row as the terminal is told it. Its last piece goes to its own column, so that the frame and the marks are in
    place even after a character drawn on more or fewer cells than expected."""
    pieces = [f"\033[0;{attributes(segment, palette)}m{segment.text}" for segment in row]
    if len(row) > 1:
        pieces.insert(-1, f"\033[{width - cells(row[-1].text) + 1}G")
    return "".join(pieces)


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

    def __init__(self, right_pane: str, call, ports, environ=os.environ, factory: str = tmux.SOCKET,
                 view: str = bridge.SOCKET, sleep=time.sleep):
        self._right_pane, self._call, self._ports, self._environ = right_pane, call, ports, environ
        self._factory, self._view, self._sleep = factory, view, sleep
        self._title: str | None = None
        self._client = self._tmux(view, ["display-message", "-p", "-t", right_pane, "#{pane_tty}"]).strip()

    def listing(self) -> str:
        return self._tmux(self._factory, ["list-windows", "-a", "-F", LISTING])

    def shown(self) -> str:
        """The window in the main area; none while the nested client is away."""
        clients = self._tmux(self._factory, ["list-clients", "-F", "#{client_tty} #{window_id}"]).splitlines()
        return next((window for client, window in map(str.split, clients) if client == self._client), "")

    def show(self, entry: Entry) -> bool:
        """Show the agent's own pane, out of the mode (scrolled up, a tree) it was left in; False when it cannot be.

        A new client takes the terminal of the nested one. A client that only switched would keep the question or the
        menu tmux had open in it (`kill-window? (y/n)`), and the next word typed would answer it."""
        target = entry.pane or entry.window
        attach = f"exec tmux -u -L {shlex.quote(self._factory)} attach-session -t {target}"
        replace = ["copy-mode", "-q", "-t", target, ";", "detach-client", "-t", self._client, "-E", attach]
        for _ in range(CLIENT_TRIES):  # the client of the former choice may still be on its way
            if self._ask(self._factory, replace)[0] == 0:
                return True
            self._sleep(CLIENT_PAUSE)
        return False

    def header_room(self) -> int:
        """The cells of the header above the main area; as in the narrowest bridge when tmux does not say."""
        width = self._tmux(self._view, ["display-message", "-p", "-t", self._right_pane, "#{pane_width}"]).strip()
        return int(width or bridge.NARROWEST - bridge.WIDTH - 1) - HEADER_BORDER

    def title(self, text: str) -> None:
        """Write the header above the main area."""
        if text != self._title:
            self._tmux(self._view, ["set-option", "-p", "-t", self._right_pane, bridge.TITLE, tmux.uncut(text)])
            self._title = text

    def focus(self) -> None:
        """Give the keyboard to the session shown, as the bridge itself does at a click."""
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
        code, output = self._ask(server, args)
        return output if code == 0 else ""

    def _ask(self, server: str, args: list[str]) -> tuple[int, str]:
        return self._call(args, server, tmux.outside_tmux(self._environ))


def refreshed(factory: Factory, last_shown: str | None) -> tuple[list[Entry], str | None]:
    """The sessions open now and the window of the one shown, `""` when it is not one of them (a window the director
    opened by hand). `last_shown` is the former answer, None at the start: it holds while the client is on its way; when
    it has closed, home is shown, now or as soon as it can be."""
    listed = entries(factory.listing())
    windows = [entry.window for entry in listed]
    if last_shown != "" and last_shown not in windows:
        home = factory.home(listed)
        return listed, home.window if home and factory.show(home) else last_shown
    shown = factory.shown()
    if not shown:
        return listed, last_shown
    return listed, shown if shown in windows else ""


# ---------- the screen ----------

def main(right_pane: str, ports) -> int:
    """Run in the bridge's left pane until `q`, which closes the bridge and no session."""
    factory = Factory(right_pane, tmux.call, ports)
    curses.wrapper(run, factory)
    factory.close_bridge()
    return 0


def _to_terminal(sequence: str) -> None:
    """In UTF-8 whatever the director's locale: tmux reads nothing else."""
    sys.stdout.buffer.write(sequence.encode())
    sys.stdout.buffer.flush()


def run(screen, factory: Factory, write=_to_terminal, clock=time.monotonic) -> None:
    curses.curs_set(0)
    curses.use_default_colors()
    curses.raw()  # Ctrl-C and Ctrl-Z would leave the bridge without its sidebar
    screen.timeout(KEY_WAIT)
    view = _View(screen, factory, write, clock)
    write(MOUSE_ON)
    try:
        while view.turn():
            pass
    finally:
        write(MOUSE_OFF)


def read_reply(screen) -> str:
    """What follows an Escape: a report of the mouse, an answer of the terminal, or nothing (the key alone)."""
    screen.timeout(REPLY_WAIT)
    reply = ""
    while len(reply) < LONGEST_REPLY and not mouse_of(reply):
        key = screen.getch()
        if key in (-1, BELL) or (key == ord("\\") and reply.endswith("\033")):
            break
        reply += chr(key) if key < 256 else ""
    screen.timeout(KEY_WAIT)
    return reply.removesuffix("\033")


class _View:
    """What the sidebar shows, and what each key and each report of the mouse does to it."""

    def __init__(self, screen, factory: Factory, write, clock):
        self._screen, self._factory, self._write, self._clock = screen, factory, write, clock
        self._entries: list[Entry] = []
        self._lines: list[Line] = []
        self._shown: str | None = None
        self._top = 0
        self._painted: dict[int, str] = {}  # the rows on screen
        self._refresh_at = -math.inf
        self._selection, self._palette = Selection(), Palette()

    def turn(self) -> bool:
        """Follow the factory, draw, obey one key; False once it is `q`. A tmux that does not answer is asked again."""
        with contextlib.suppress(SessionsUnavailable):
            self._refresh_if_due()
        self._draw()
        key = self._screen.getch()
        with contextlib.suppress(SessionsUnavailable):
            self._obey(key)
        return key != ord("q")

    def _refresh_if_due(self) -> None:
        if self._clock() < self._refresh_at:
            return
        self._refresh_at = self._clock() + REFRESH_SECONDS
        self._painted = {}  # what was written while tmux resized the pane may be broken
        self._write(ASK_BACKGROUND)  # each time: another terminal may be attached
        before = self._shown
        self._entries, self._shown = refreshed(self._factory, before)
        self._lines = layout(self._entries, self._shown)
        if self._shown != before:
            self._reveal(self._shown)
        self._name_what_is_shown()

    def _draw(self) -> None:
        height, width = self._size()
        self._top = clamp(self._top, self._lines, height)
        self._screen.refresh()  # curses only reads the keys: it has nothing to draw, but clears a pane that was resized
        rows = render(self._lines, self._top, height, width, self._shown, self._lit())
        rows += [[]] * (height - len(rows))
        painting = {y: painted(row, width, self._palette) for y, row in enumerate(rows, 1)}
        changed = [f"{NO_WRAP}\033[{y};1H{row}\033[0m\033[K" for y, row in painting.items() if self._painted.get(y) != row]
        if changed:
            self._write("".join(changed))
        self._painted = painting

    def _obey(self, key: int) -> None:
        if key == ESCAPE:
            self._hear(read_reply(self._screen))
        elif key == curses.KEY_RESIZE:
            self._refresh_at = -math.inf
            self._reveal(self._shown)
        elif key in ARROWS:
            self._light_next(ARROWS[key])
        elif key in PAGES:
            self._scroll_pages(PAGES[key])
        elif key in (curses.KEY_HOME, curses.KEY_END):
            self._scroll(-len(self._lines) if key == curses.KEY_HOME else len(self._lines))
        elif key in ENTER:
            self._factory.focus()
            curses.flushinp()  # typed for the session before it had the keyboard: not for the list
            self._show(self._lit() or self._shown)

    def _hear(self, reply: str) -> None:
        mouse = mouse_of(reply)
        if mouse is None:
            self._palette.theme = theme_of(reply) or self._palette.theme
        elif mouse.button in (WHEEL_UP, WHEEL_DOWN):
            self._scroll(WHEEL_ROWS if mouse.button == WHEEL_DOWN else -WHEEL_ROWS)
            self._hover(mouse.y)  # the list moved under a still mouse
        elif mouse.button & MOVED:
            self._hover(mouse.y)
        elif mouse.button == LEFT and mouse.pressed:
            self._click(mouse.y)

    def _light_next(self, delta: int) -> None:
        window = step(self._entries, self._lit() or self._shown, delta)
        self._selection.moved_by_keys(window)
        self._reveal(window)

    def _hover(self, y: int) -> None:
        under = self._at(y)
        self._selection.hovered(None if under in (UP, DOWN) else under, self._clock())

    def _click(self, y: int) -> None:
        under = self._at(y)
        if under in (UP, DOWN):
            self._scroll_pages(PAGES[under])
        else:
            self._show(under)

    def _show(self, window: str | None) -> None:
        entry = self._entry(window)
        if entry is None:
            return
        self._selection.clear()
        if self._factory.show(entry):
            self._shown = window
            self._lines = layout(self._entries, window)
            self._reveal(window)
            self._name_what_is_shown()

    def _name_what_is_shown(self) -> None:
        entry = self._entry(self._shown)
        self._factory.title(header(entry, self._factory.header_room()) if entry else "")

    def _entry(self, window: str | None) -> Entry | None:
        return next((entry for entry in self._entries if entry.window == window), None)

    def _scroll_pages(self, pages: int) -> None:
        height, _ = self._size()
        self._scroll(pages * max(1, height - 2))

    def _scroll(self, rows: int) -> None:
        height, _ = self._size()
        self._top = clamp(self._top + rows, self._lines, height)

    def _reveal(self, window: str | None) -> None:
        height, _ = self._size()
        self._top = reveal(self._lines, self._top, height, window)

    def _at(self, y: int) -> str | None:
        height, _ = self._size()
        return at(self._lines, self._top, height, y)

    def _lit(self) -> str | None:
        return self._selection.current(self._clock())

    def _size(self) -> tuple[int, int]:
        height, width = self._screen.getmaxyx()
        return height, max(0, width - 1)  # curses refuses to write the last cell of the last row
