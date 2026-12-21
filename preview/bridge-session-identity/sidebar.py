#!/usr/bin/env python3
"""Spike: the cockpit's sidebar. Lists the factory's windows by project; a click or Enter shows one in the main pane."""
import collections
import curses
import locale
import os
import re
import select
import subprocess
import sys
import termios
import time
import tty

FACTORY = os.environ.get("RW_FACTORY") or "rwfactory"
COCKPIT = os.environ.get("RW_COCKPIT") or "rwcockpit"
MACHINE = "runwright"
HOME = "=runwright:first-mate"
REFRESH_S = 2
HOVER_S = 1.5  # tmux never says the mouse left the pane: a highlight the mouse no longer feeds goes out by itself
LISTING = "\t".join("#{%s}" % field for field in (
    "session_name", "window_id", "window_name", "@runwright_cli", "@runwright_model", "window_bell_flag"))
Agent = collections.namedtuple("Agent", "session window name cli model bell")
# The "logo" of an agent tool: a one-cell glyph and its 256-colour number. No emoji: they are two cells wide.
HARNESS = {"claude": ("\u273b", 173), "codex": ("\u25c6", 110)}
NO_AGENT = ("\u25aa", 245)
ACCENT = 173
# The hover is a grey band, as (text, band, dimmed text). The text colour is always forced: left to the terminal's
# own, it is unreadable as soon as the band was picked for another background than the one on screen.
HOVERS = {"light": (16, 253, 240), "dark": (231, 238, 250), "unknown": (16, 250, 238)}
THEME = os.environ.get("COCKPIT_THEME")  # light or dark forces it; otherwise the terminal attached last decides
DEBUG = os.path.join(os.path.dirname(os.path.abspath(__file__)), "sidebar.log") if os.environ.get("COCKPIT_DEBUG") else None
# The terminal attached last, as tmux knows it, and what cockpit.sh noted when it attached.
TERMINAL = "\t".join("#{%s}" % field for field in ("client_created", "client_termname", "client_termtype"))
# The name of the hand differs: iTerm2 (3.5 and later) only knows the X11 names, kitty and Ghostty the CSS ones.
HANDS = (("iterm2 ", "hand2", (3, 5)), ("ghostty", "pointer", (0,)), ("kitty", "pointer", (0,)))
BOXES = {"square": "\u250c\u2500\u2510\u2502\u2514\u2518", "round": "\u256d\u2500\u256e\u2502\u2570\u256f"}
BOX = BOXES[os.environ.get("COCKPIT_BOX") or "round"]
COMPACT = bool(os.environ.get("COCKPIT_COMPACT"))  # no row kept free for the outline: the list jumps when it moves
# The sidebar lives in a pane of the cockpit server: its TMUX and TMUX_PANE would mislead the factory's commands.
ENVIRONMENT = {name: value for name, value in os.environ.items() if name not in ("TMUX", "TMUX_PANE")}
# The mouse is asked for and read by hand (clicks 1000, moves without a button 1003, in the SGR form 1006): this
# ncurses asks for clicks only, and reports a wheel-down exactly as a move.
MOUSE = "\033[?1000%s\033[?1003%s\033[?1006%s"
WHEEL_UP, WHEEL_DOWN, MOVING, WHEEL_ROWS = 64, 65, 32, 3
# OSC 22 (pointer shape), wrapped for tmux, which forwards it only from a pane with allow-passthrough on.
POINTER = "\033Ptmux;\033\033]22;%s\033\033\\\033\\"
# OSC 11 asks the background colour. tmux answers for the terminal attached, and says nothing when it does not know.
BACKGROUND = "\033]11;?\033\\"


def tmux(server, *args):
    done = subprocess.run(["tmux", "-L", server, *args], capture_output=True, text=True, env=ENVIRONMENT)
    return done.stdout.strip("\n") if done.returncode == 0 else ""


def tell_terminal(sequence):
    sys.stdout.write(sequence)
    sys.stdout.flush()


class Cockpit:
    def __init__(self, main_pane):
        self.main_pane = main_pane
        self.client = tmux(COCKPIT, "display-message", "-p", "-t", main_pane, "#{pane_tty}")
        self.title = None

    def agents(self):
        """Every window of the factory, the machine's project first."""
        lines = tmux(FACTORY, "list-windows", "-a", "-F", LISTING).splitlines()
        agents = [Agent(*line.split("\t")) for line in lines]
        return sorted(agents, key=lambda agent: (agent.session != MACHINE, agent.session))

    def shown(self):
        # Not display-message -c: its format reads the server's latest session, not that client's.
        mine = "#{==:#{client_tty}," + self.client + "}"
        return tmux(FACTORY, "list-clients", "-f", mine, "-F", "#{window_id}")

    def show(self, target):
        tmux(FACTORY, "switch-client", "-c", self.client, "-t", target)
        self.focus_main()

    def focus_main(self):
        """Typing goes back to the agent: a click on the sidebar had given it the keyboard."""
        tmux(COCKPIT, "select-pane", "-t", self.main_pane)

    def terminal(self):
        """What is known of the terminal attached last: its type for tmux, the theme and pointer noted at attach."""
        clients = sorted(tmux(COCKPIT, "list-clients", "-F", TERMINAL).splitlines())
        _, name, kind = (clients[-1] if clients else "\t\t").split("\t")
        noted = {name: tmux(COCKPIT, "show-option", "-sqv", "@cockpit_" + name) for name in ("theme", "pointer", "program")}
        return dict(noted, clients=len(clients), termname=name, termtype=kind)

    def head(self, agent):
        """The main pane's header (its top border) carries the identity of the session shown."""
        glyph, colour = HARNESS.get(agent.cli, NO_AGENT)
        words = [agent.name, agent.session] + ([agent.model] if agent.model else [])
        title = "#[fg=colour%d]%s#[default] %s" % (colour, glyph, " \u00b7 ".join(words).replace("#", "##"))
        if title != self.title:
            self.title = title
            tmux(COCKPIT, "set-option", "-p", "-t", self.main_pane, "@cockpit_title", title)


def layout(agents, shown):
    """The lines of the list, as (kind, agent). The row above and below an entry stays free for its outline."""
    lines, session = [], None

    def gap():
        if not COMPACT and lines and lines[-1][0] != "bottom":
            lines.append(("gap", None))

    for agent in agents:
        if agent.session != session:
            gap()
            lines.append(("heading", agent))
            session = agent.session
        if agent.window == shown:
            lines.append(("top", None))
        else:
            gap()
        lines.append(("name", agent))
        if agent.model:
            lines.append(("model", agent))
        if agent.window == shown:
            lines.append(("bottom", None))
    return lines


def fit(text, width):
    return (text if len(text) <= width else text[:max(0, width - 1)] + "\u2026").ljust(width)


def pick_theme(terminal, answered):
    """Forced, else what the terminal attached last answered at attach, else tmux's answer when it has one client."""
    if THEME in HOVERS:
        return THEME
    if terminal["theme"] in HOVERS:
        return terminal["theme"]
    # tmux answers with the background of the first client attached: another terminal's, when there are several.
    return answered if answered and terminal["clients"] < 2 else "unknown"


def pick_hand(terminal):
    """The OSC 22 name of the hand for that terminal, None when it is not known to have one."""
    if terminal["pointer"]:
        return "pointer" if terminal["pointer"] == "1" else terminal["pointer"]
    kind = terminal["termtype"].lower()
    for prefix, hand, least in HANDS:
        version = tuple(int(number) for number in re.findall(r"\d+", kind[len(prefix):])[:2])
        if kind.startswith(prefix) and version >= least:
            return hand
    return None


def ask_background():
    """Asks the terminal one is typing in for its background (OSC 11), outside tmux: light, dark or nothing."""
    try:
        terminal = os.open("/dev/tty", os.O_RDWR)
    except OSError:
        return ""
    before = termios.tcgetattr(terminal)
    reply = b""
    try:
        tty.setraw(terminal)
        os.write(terminal, BACKGROUND.encode())
        while not reply.endswith((b"\007", b"\033\\")) and select.select([terminal], [], [], 0.3)[0]:
            reply += os.read(terminal, 64)
    finally:
        termios.tcsetattr(terminal, termios.TCSANOW, before)
        os.close(terminal)
    return theme_of(reply.decode("ascii", "replace").strip("\033\\\007")) or ""


def theme_of(reply):
    """light or dark from an OSC 11 answer such as `]11;rgb:ffff/ffff/ffff`, None when it is something else."""
    if not reply.startswith("]11;rgb:"):
        return None
    try:
        red, green, blue = (int(part[:2], 16) for part in reply[8:].split("/"))
    except ValueError:
        return None
    return "light" if 0.2126 * red + 0.7152 * green + 0.0722 * blue > 127 else "dark"


def answer(screen):
    """What follows an Escape just read: a mouse report, the terminal's answer to a question, or nothing (the key)."""
    screen.timeout(50)
    reply = ""
    while len(reply) < 64:
        key = screen.getch()
        if key in (-1, 7) or (key == ord("\\") and reply.endswith("\033")):
            break
        reply += chr(key) if 0 < key < 256 else ""
        if reply.startswith("[<") and reply[-1] in "Mm":
            break
    screen.timeout(500)
    return reply.rstrip("\033")


def mouse_of(reply):
    """(button, row, pressed) of an SGR mouse report such as `[<0;12;7M`, None for anything else."""
    if not reply.startswith("[<") or reply[-1] not in "Mm":
        return None
    try:
        button, _, row = (int(number) for number in reply[2:-1].split(";"))
    except ValueError:
        return None
    return button, row - 1, reply[-1] == "M"


def clamp(top, lines, height):
    return max(0, min(top, len(lines) - height))


def reveal(lines, top, height, window):
    """Scroll just enough to see that entry whole, its outline included, clear of the two rows of marks."""
    rows = [i for i, (kind, agent) in enumerate(lines) if kind in ("name", "model") and agent.window == window]
    if rows and rows[0] - 2 < top:
        top = rows[0] - 2
    if rows and rows[-1] + 2 > top + height - 1:
        top = rows[-1] + 3 - height
    return clamp(top, lines, height)


def at(lines, top, height, y):
    """What is on that row of the pane: a window, the mark `up` or `down`, or None."""
    if y == 0 and top > 0:
        return "up"
    if y == height - 1 and top + height < len(lines):
        return "down"
    kind, agent = lines[top + y] if 0 <= top + y < len(lines) else ("gap", None)
    return agent.window if kind in ("name", "model") else None


def draw_marks(screen, lines, top, height, width):
    """When the list is longer than the pane: the project one is in stays on the first row, with what is hidden."""
    entries = [i for i, (kind, _) in enumerate(lines) if kind == "name"]
    above = len([i for i in entries if i <= top])
    below = len([i for i in entries if i >= top + height - 1])
    if top > 0:
        project = [agent.session for kind, agent in lines[:top + 1] if kind == "heading"][-1]
        mark = "\u25b2 %d more" % above
        screen.addstr(0, 0, fit(project.upper(), width - len(mark)), curses.A_BOLD)
        screen.addstr(mark, curses.A_DIM)
    if top + height < len(lines):
        screen.addstr(height - 1, 0, ("\u25bc %d more" % below).rjust(width), curses.A_DIM)


def draw(screen, lines, top, shown, highlight, colours, hover):
    screen.erase()
    height, width = screen.getmaxyx()
    width -= 1  # curses refuses to write the last cell of the last row
    for y, (kind, agent) in enumerate(lines[top:top + height]):
        try:
            if kind == "heading":
                screen.addstr(y, 0, fit(agent.session.upper(), width), curses.A_BOLD)
            elif kind in ("top", "bottom"):
                left, right = (BOX[0], BOX[2]) if kind == "top" else (BOX[4], BOX[5])
                screen.addstr(y, 0, left + BOX[1] * (width - 2) + right, colours(ACCENT))
            elif kind in ("name", "model"):
                side = BOX[3] if agent.window == shown else " "
                lit = agent.window == highlight
                text, band, dimmed = hover if lit else (-1, -1, -1)
                screen.addstr(y, 0, side, colours(ACCENT))
                if kind == "name":
                    glyph, colour = HARNESS.get(agent.cli, NO_AGENT)
                    screen.addstr(" " + glyph, colours(text if lit else colour, band))
                    name = fit(" " + agent.name + (" !" if agent.bell == "1" else ""), width - 4)
                    screen.addstr(name, colours(text, band))
                else:
                    screen.addstr(fit("   " + agent.model, width - 2), colours(dimmed, band) | (0 if lit else curses.A_DIM))
                screen.addstr(side, colours(ACCENT))
        except curses.error:
            pass  # the pane is being resized
    try:
        draw_marks(screen, lines, top, height, width)
    except curses.error:
        pass
    screen.refresh()


def palette():
    """256 colours when the terminal has them, none otherwise: the glyphs and the outline still read."""
    pairs = {}

    def colours(text, band=-1):
        if not curses.has_colors() or curses.COLORS < 256:
            return curses.A_REVERSE if band != -1 else 0
        if (text, band) not in pairs:
            pairs[text, band] = len(pairs) + 1
            curses.init_pair(pairs[text, band], text, band)
        return curses.color_pair(pairs[text, band])

    return colours


def step(agents, start, delta):
    windows = [agent.window for agent in agents]
    index = windows.index(start) + delta if start in windows else 0
    return windows[min(max(index, 0), len(windows) - 1)] if windows else None


def run(screen, cockpit):
    curses.curs_set(0)
    curses.use_default_colors()
    screen.timeout(500)
    tell_terminal(MOUSE % ("h", "h", "h"))
    colours = palette()
    agents, lines, shown, last_shown, refresh_at, top = [], [], "", None, 0, 0
    highlight, hover_ends, hand = None, None, False  # hover_ends is None when the keyboard set the highlight
    theme, answered, hand_name, noted = "unknown", None, None, None
    while True:
        now = time.monotonic()
        height = screen.getmaxyx()[0]
        if now >= refresh_at:
            agents, shown, refresh_at = cockpit.agents(), cockpit.shown(), now + REFRESH_S
            tell_terminal(BACKGROUND)  # asked again each time: the terminal attached, or its mode, may change
            terminal = cockpit.terminal()
            theme, hand_name = pick_theme(terminal, answered), pick_hand(terminal)
            if DEBUG and noted != (terminal, answered, theme, hand_name):
                noted = (terminal, answered, theme, hand_name)
                with open(DEBUG, "a") as log:
                    log.write("%s terminal=%r tmux_osc11=%r theme=%s hand=%s\n" % (
                        time.strftime("%H:%M:%S"), terminal, answered, theme, hand_name))
            if last_shown and last_shown not in [agent.window for agent in agents]:
                cockpit.show(HOME)  # the window shown has closed: back to the first-mate, not to tmux's pick
                shown = cockpit.shown()
            lines = layout(agents, shown)
            if shown != last_shown:
                top = reveal(lines, top, height, shown)  # also when the switch was made inside the factory
            last_shown = shown
            for agent in agents:
                if agent.window == shown:
                    cockpit.head(agent)
        if highlight not in [agent.window for agent in agents] or (hover_ends and now >= hover_ends):
            highlight, hover_ends = None, None
        top = clamp(top, lines, height)
        draw(screen, lines, top, shown, highlight, colours, HOVERS[theme])
        if hand != bool(hover_ends and hand_name):
            hand = bool(hover_ends and hand_name)
            tell_terminal(POINTER % (hand_name if hand else ""))
        key = screen.getch()
        reply = answer(screen) if key == 27 else ""
        mouse = mouse_of(reply)
        if mouse:
            button, y, pressed = mouse
            if button in (WHEEL_UP, WHEEL_DOWN):
                top = clamp(top + (WHEEL_ROWS if button == WHEEL_DOWN else -WHEEL_ROWS), lines, height)
            under = at(lines, top, height, y)
            if button in (WHEEL_UP, WHEEL_DOWN) or button & MOVING:
                highlight = under if under not in ("up", "down") else None  # the list moved under a still mouse
                hover_ends = time.monotonic() + HOVER_S if highlight else None
            elif button == 0 and pressed and under in ("up", "down"):
                top += (height - 2) * (1 if under == "down" else -1)
            elif button == 0 and pressed and under:
                cockpit.show(under)
                highlight, hover_ends, refresh_at = None, None, 0
            elif button == 0 and pressed:
                cockpit.focus_main()
        elif reply:
            answered = theme_of(reply) or answered  # tmux's answer; it is weighed at the next refresh
        elif key in (ord("q"), 27):
            tell_terminal(MOUSE % ("l", "l", "l") + POINTER % "")
            return
        elif key in (curses.KEY_UP, ord("k"), curses.KEY_DOWN, ord("j")):
            highlight = step(agents, highlight or shown, -1 if key in (curses.KEY_UP, ord("k")) else 1)
            hover_ends, top = None, reveal(lines, top, height, highlight)
        elif key in (curses.KEY_PPAGE, curses.KEY_NPAGE):
            top += (height - 2) * (1 if key == curses.KEY_NPAGE else -1)
        elif key in (curses.KEY_HOME, curses.KEY_END):
            top = 0 if key == curses.KEY_HOME else len(lines)
        elif key in (curses.KEY_ENTER, 10, 13) and highlight:
            cockpit.show(highlight)
            highlight, hover_ends, refresh_at = None, None, 0


if __name__ == "__main__":
    if sys.argv[1] == "--background":
        print(ask_background())
        sys.exit(0)
    locale.setlocale(locale.LC_ALL, "")
    curses.wrapper(run, Cockpit(sys.argv[1]))
    tmux(COCKPIT, "kill-server")  # q closes the cockpit; the factory is another server and stays up
