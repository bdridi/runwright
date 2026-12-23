"""`runwright bridge`: the director's view of every session, on a tmux server of its own (ADR 0011, decision 8).

Two panes: the sidebar on the left (`sidebar.py`); on the right, a client of Runwright's own server, nested, that shows
one session. It is only a view: nothing an agent needs lives here, and closing it stops nothing.
"""

import os
import shlex
import shutil
import subprocess
import sys
from functools import partial

from runwright import machine
from runwright.adapters import tmux
from runwright.config import plugin_root, runwright_home
from runwright.ports.sessions import MACHINE_GROUP, SessionsUnavailable
from runwright.terminal_window import Opened, TerminalWindows

SOCKET, SESSION = "runwright-bridge", "bridge"
WIDTH = 36  # columns of the sidebar
NARROWEST = WIDTH + 1 + 40  # an agent's window takes the width of the main area: less would break its screen
UTF8 = ("-u",)  # of each attach: elsewhere than in a UTF-8 locale, tmux would write the marks and the frame as `_`
MARK = "@bridge_sidebar"  # the pane option that tells the sidebar from the session
TITLE = "@bridge_title"  # the pane option its header shows
SYSTEM_TERMINAL = "Terminal"  # macOS's own
NOTHING_IS_OPEN = "nothing is open: run `runwright setup`"
LEFT_PANE = f"={SESSION}:.{{left}}"
OPTIONS = (("-g", "default-shell", "/bin/sh"), ("-g", "prefix", "None"), ("-g", "prefix2", "None"),
           ("-g", "status", "off"), ("-g", "mouse", "on"), ("-g", "default-terminal", "tmux-256color"),
           ("-s", "escape-time", "0"), ("-s", "extended-keys", "on"), ("-s", "set-clipboard", "on"),
           ("-g", "focus-events", "on"),
           # tmux 3.8 forgets the resizes it has not told a pane yet when a program there enters the alternate screen, as each
           # new client of the factory does: the session would be drawn for another size, for good. Without that screen, what
           # scrolls would pile up in a history nobody reads.
           ("-g", "alternate-screen", "off"), ("-g", "history-limit", "0"),
           # each pane's header is its top border: `sessions`, and the session shown, which the sidebar names
           ("-g", "pane-border-status", "top"), ("-g", "pane-border-lines", "heavy"),
           ("-g", "pane-border-format", f" #[bold]#{{E:{TITLE}}}#[nobold] "),
           ("-g", "pane-border-style", "fg=colour240"), ("-g", "pane-active-border-style", "fg=colour173"))
KEYS = (("F12", "select-pane -t :.+"),  # the way to the sidebar by the keyboard
        ("MouseDrag1Pane",  # copies, when the factory's own tmux does not take the mouse
         'if-shell -F "#{||:#{pane_in_mode},#{mouse_any_flag}}" "send-keys -M" "copy-mode -M"'))
CLICKS = ("MouseDown1Pane", "MouseDown2Pane", "MouseDown3Pane")


def sidebar_command(right_pane: str) -> str:
    """This very version's sidebar, whatever `runwright` the PATH holds."""
    return shlex.join(["exec", sys.executable, str(plugin_root() / "bin" / "runwright"), "sidebar", right_pane])


def terminal_size() -> tuple[int, int]:
    """The columns and lines of the caller's terminal."""
    return os.get_terminal_size(sys.stdin.fileno())


def open_bridge(call=tmux.call, environ=os.environ, isatty=lambda: sys.stdin.isatty(), size=terminal_size,
                factory: str = tmux.SOCKET, view: str = SOCKET, sidebar=sidebar_command) -> int:
    """Show the bridge on the caller's terminal until they leave: the one already open, else a new one."""
    return _Bridge(call, environ, size, factory, view, sidebar).open(isatty())


def terminal_of(config: dict) -> str:
    """The director's terminal application (`[bridge] terminal`), else the system's own."""
    settings = config.get("bridge", {})
    if not isinstance(settings, dict):
        raise SessionsUnavailable(f"`bridge` is not a table in {runwright_home() / 'config.toml'}: write [bridge] and, on the "
                                  f'line below, terminal = "{SYSTEM_TERMINAL}"')
    return str(settings.get("terminal") or SYSTEM_TERMINAL)


def open_in_window(config: dict, windows: TerminalWindows, restart: bool = False, call=tmux.call, environ=os.environ,
                   factory: str = tmux.SOCKET, view: str = SOCKET, say=lambda line: None) -> Opened:
    """Open the bridge, on the first-mate, in a new window of the director's terminal application, unless one is open.

    With `restart`, the open one is closed first: it runs the former code. The message says what was opened, else why
    not and what to type; `say(line)` tells what is awaited, before a wait."""
    ask = partial(call, env=tmux.outside_tmux(environ))
    closed = "the former one is closed; " if restart and ask(["kill-server"], view)[0] == 0 else ""
    try:
        opened = _open_unless_watched(config, windows, ask, factory, view, say) if windows.has_display() \
            else Opened(False, _no_screen(environ, factory))
    except SessionsUnavailable as error:
        raise SessionsUnavailable(f"{closed}{error}") from None
    return opened._replace(message=f"bridge: {'' if opened.opened else closed}{opened.message}")


def _no_screen(environ, factory: str) -> str:
    if _is_inside(factory, environ):
        return ("no screen here: type `runwright bridge` in your own terminal, not in this one: it is a session the bridge "
                "shows")
    return "no screen here: type `runwright bridge` in this terminal"


def _is_inside(factory: str, environ) -> bool:
    """A session of an agent, or a window the director opened beside them."""
    server = os.path.basename(environ.get("TMUX", "").split(",")[0])
    return bool(environ.get("RUNWRIGHT_SESSION")) or server == factory


def _open_unless_watched(config: dict, windows: TerminalWindows, ask, factory: str, view: str, say) -> Opened:
    if ask(["has-session"], factory)[0] != 0:
        raise SessionsUnavailable(NOTHING_IS_OPEN)
    if _is_watched(ask, view):
        return Opened(False, "already open in a window")
    terminal = terminal_of(config)
    ask(["kill-server"], view)  # a view nobody looks at: the new one starts on the first-mate
    return _with_what_to_type(windows.open(terminal, [str(machine.launcher_path()), "bridge"], say))


def _is_watched(ask, view: str) -> bool:
    code, clients = ask(["list-clients"], view)
    return code == 0 and bool(clients.strip())


def _with_what_to_type(opened: Opened) -> Opened:
    by_hand = "type `runwright bridge` in your own terminal"
    remedy = "" if opened.opened else f"; then run `runwright bridge --open` again, or {by_hand}"
    if not opened.opened and not opened.failed:
        remedy = f"; {by_hand}, or set [bridge] terminal in {runwright_home() / 'config.toml'}"
    return opened._replace(message=f"{opened.message}{remedy}")


class _Bridge:
    def __init__(self, call, environ, size, factory: str, view: str, sidebar):
        self._call, self._environ, self._env = call, environ, tmux.outside_tmux(environ)
        self._size, self._factory, self._view, self._sidebar = size, factory, view, sidebar

    def open(self, in_a_terminal: bool) -> int:
        self._refuse_where_it_cannot_open(in_a_terminal)
        self._build_what_is_missing()
        self._fit_terminal()
        self._copy_to_the_clipboard()
        code = subprocess.call(["tmux", *UTF8, "-L", self._view, "attach-session", "-t", f"={SESSION}"], env=self._env)
        return code if self._is_running() else 0

    def _is_running(self) -> bool:
        """Closing the bridge ends its server, which tmux tells as an error: a window opened for it would stay behind."""
        return self._call(["has-session"], self._view, self._env)[0] == 0

    def _refuse_where_it_cannot_open(self, in_a_terminal: bool) -> None:
        if not in_a_terminal:
            raise SessionsUnavailable("the bridge needs a terminal: run it in your own terminal application")
        if _is_inside(self._factory, self._environ):
            raise SessionsUnavailable("open the bridge from your own terminal: this one is a session it shows")
        if self._call(["has-session"], self._factory, self._env)[0] != 0:
            raise SessionsUnavailable(NOTHING_IS_OPEN)
        columns, _ = self._size()
        if columns < NARROWEST:
            raise SessionsUnavailable(f"this terminal has {columns} columns, the bridge needs {NARROWEST}: widen it, or "
                                      "use `runwright attach`")

    def _build_what_is_missing(self) -> None:
        """The two panes, or the one that ended. A sidebar without its session is replaced: it knows no other pane."""
        sessions, sidebars = self._panes()
        if sessions and sidebars:
            return
        if not sessions:
            sessions = [self._open_beside(sidebars[0]) if sidebars else self._start()]
        for sidebar in sidebars:
            self._ask(["kill-pane", "-t", sidebar])
        self._add_sidebar(sessions[0])

    def _panes(self) -> tuple[list[str], list[str]]:
        """The panes of the bridge: those that show a session, those that hold the list."""
        listing = ["list-panes", "-t", f"={SESSION}:", "-F", f"#{{pane_id}} #{{{MARK}}}"]
        code, output = self._call(listing, self._view, self._env)
        panes = [line.split() for line in output.splitlines()] if code == 0 else []
        return [pane[0] for pane in panes if len(pane) == 1], [pane[0] for pane in panes if len(pane) > 1]

    def _open_beside(self, sidebar: str) -> str:
        return self._ask(["split-window", "-h", "-t", sidebar, "-P", "-F", "#{pane_id}", self._client_command()])

    def _start(self) -> str:
        """Start the server with its right pane; return its id. The director's tmux configuration is not read.

        At the size of the terminal: tmux 3.8 forgets to tell a program the resize it is starting in, and the sidebar
        would draw for the former size."""
        columns, lines = self._size()
        options = [word for option in OPTIONS for word in ("set-option", *option, ";")]
        return self._ask(["-f", "/dev/null", "start-server", ";", *options,
                          "new-session", "-d", "-s", SESSION, "-x", str(columns), "-y", str(lines),
                          "-P", "-F", "#{pane_id}", self._client_command()])

    def _client_command(self) -> str:
        """A director who detaches by reflex is attached again; when Runwright's server ends, so does the bridge."""
        factory, view = shlex.quote(self._factory), shlex.quote(self._view)
        return (f"while tmux -L {factory} has-session 2>/dev/null; do "
                f"env -u TMUX -u TMUX_PANE tmux -u -L {factory} attach-session -t ={MACHINE_GROUP} || sleep 1; done; "
                f"tmux -L {view} kill-server")

    def _add_sidebar(self, right_pane: str) -> None:
        width = str(WIDTH)
        # marked in the invocation that opens it: an opening cut in between would leave a list taken for a session
        sidebar = self._ask(["split-window", "-h", "-b", "-d", "-l", width, "-t", right_pane, "-P", "-F", "#{pane_id}",
                             self._sidebar(right_pane), ";", "set-option", "-p", "-t", LEFT_PANE, MARK, "yes", ";",
                             "set-option", "-p", "-t", LEFT_PANE, TITLE, "sessions"])
        # a resize of the terminal, or a pane opened again, would share the columns out between the two panes
        self._ask(["set-hook", "-g", "window-layout-changed", f"resize-pane -t {sidebar} -x {width}"])
        self._bind_keys(right_pane)

    def _bind_keys(self, right_pane: str) -> None:
        """Only the bridge's own keys: tmux's would leave the keyboard in the sidebar after a double click, and offer to
        close or swap the panes. A click on either pane gives the keyboard to the session, then reaches its pane."""
        click = f"copy-mode -q -t {right_pane} ; select-pane -t {right_pane} ; send-keys -M"
        self._ask(["unbind-key", "-a", "-T", "root"])
        for key, command in (*KEYS, *((button, click) for button in CLICKS)):
            self._ask(["bind-key", "-n", key, command])

    def _fit_terminal(self) -> None:
        """At each opening: the bridge outlives the terminal it was opened in. Apple's is asked for no extended keys."""
        features = "xterm*:title" if self._environ.get("TERM_PROGRAM") == "Apple_Terminal" else "xterm*:extkeys"
        self._ask(["set-option", "-s", "terminal-features[20]", features])

    def _copy_to_the_clipboard(self) -> None:
        """Through macOS's own command: Apple's Terminal does not always take what tmux copies."""
        if shutil.which("pbcopy", path=self._environ.get("PATH")):
            self._call(["set-option", "-s", "copy-command", "pbcopy"], self._factory, self._env)

    def _ask(self, args: list[str]) -> str:
        code, output = self._call(args, self._view, self._env)
        if code != 0:
            raise SessionsUnavailable(f"tmux could not open the bridge: {output.strip()}")
        return output.strip()
