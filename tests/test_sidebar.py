"""The bridge's sidebar (specs/features/bridge-sidebar.md): its list, its view and its choices, without a screen."""

import curses
import io
import re
import unittest
from types import SimpleNamespace
from unittest import mock

from runwright import sidebar
from runwright.cells import cells
from runwright.ports.sessions import SessionsUnavailable
from tests import no_real_window  # noqa: F401 (no test of this module reaches a real application)

EXAMPLE = """\
 @0    machine:keeper
tmux:0000aaaa @1 %1 claude sonnet machine:first-mate
tmux:0000bbbb @2 %2   machine:monitor
tmux:0000cccc @3 %3   machine:dashboard
tmux:0000dddd @4 %4   orchard:run build-12-913a
tmux:0000eeee @5 %6 claude opus orchard:developer build-12-913a
tmux:0000ffff @6 %7 claude  flownest:captain #40
"""


def layout(entries, shown="@1") -> list[sidebar.Line]:
    return sidebar.layout(entries, shown)


def drawn(lines, top=0, height=20, width=35, shown="@1", lit=None) -> list[str]:
    return ["".join(segment.text for segment in row).rstrip()
            for row in sidebar.render(lines, top, height, width, shown, lit)]


def is_lit(segment: sidebar.Segment) -> bool:
    return segment.lit


def row_of(window: str) -> int:
    """The row of a session's name in the example's list, counted from 1 like the reports of the mouse."""
    lines = layout(sidebar.entries(EXAMPLE))
    return next(row for row, line in enumerate(lines, 1) if line.kind == "name" and line.entry.window == window)


class FakeServers:
    """The two tmux servers: the factory's windows and the one its nested client shows; records `(socket, args)`."""

    def __init__(self, listing=EXAMPLE):
        self.windows = listing.splitlines(keepends=True)
        self.width = 83  # of the main area
        self.shown = "@0"  # the keeper, as when the client has just attached; "" without a client
        self.calls: list[tuple[str, list[str]]] = []
        self.envs: list[dict] = []

    def __call__(self, args, socket, env):
        self.calls.append((socket, args))
        self.envs.append(env)
        if "detach-client" in args:
            return self.replaced_client(args)
        return 0, getattr(self, args[0].replace("-", "_"), lambda args: "")(args)

    def display_message(self, args):
        return f"{self.width}\n" if "#{pane_width}" in args else "/dev/ttys042\n"

    def list_windows(self, args):
        return "".join(self.windows)

    def list_clients(self, args):
        return "/dev/ttys001 @4\n" + (f"/dev/ttys042 {self.shown}\n" if self.shown else "")

    def replaced_client(self, args):
        """The nested client gives its terminal to another one, attached to a window or to the one of a pane."""
        if not self.shown:
            return 1, "can't find client: /dev/ttys042"
        target = args[-1].split(" ")[-1]
        self.shown = next(line.split(" ")[1] for line in self.windows if target in line.split(" "))
        return 0, ""

    def close(self, window: str, picked: str) -> None:
        """The session closes; tmux shows another one of its own choice."""
        self.windows = [line for line in self.windows if line.split(" ")[1] != window]
        self.shown = picked

    def headers(self) -> list[str]:
        """What the header said, one after the other, without its styles."""
        titles = [args[-1] for _, args in self.calls if "@bridge_title" in args]
        return [re.sub(r"#\[[^]]*\]", "", title) for title in titles]

    def switches(self) -> list[str]:
        """What the new clients were attached to."""
        return [args[-1].split(" ")[-1] for _, args in self.calls if "detach-client" in args]


def factory_on(servers, first_mate="tmux:0000aaaa", environ=None) -> sidebar.Factory:
    agents = [{"name": "monitor", "terminal": "tmux:0000bbbb"}, {"name": "first-mate", "terminal": first_mate}]
    ports = SimpleNamespace(store=SimpleNamespace(agents=lambda: agents))
    return sidebar.Factory("%0", servers, ports, environ or {"PATH": "/bin"}, sleep=lambda seconds: None)


class ListTest(unittest.TestCase):
    def setUp(self):
        self.entries = sidebar.entries(EXAMPLE)
        self.lines = layout(self.entries)

    def test_c1_the_sessions_stand_under_their_project_the_machines_first(self):
        self.assertEqual(drawn(self.lines), [
            "machine",
            "╭─────────────────────────────────╮",
            "│ ✻ first-mate                    │",
            "│   sonnet                        │",
            "╰─────────────────────────────────╯",
            "  ▪ monitor", "", "  ▪ dashboard", "",
            "flownest", "", "  ✻ captain #40", "",
            "orchard", "", "  ▪ build-12-913a run", "", "  ✻ build-12-913a developer", "    opus", ""])

    def test_c1_the_mark_is_that_of_the_agent_tool(self):
        for cli, mark in (("claude", "✻"), ("codex", "◆"), ("", "▪"), ("another", "▪")):
            with self.subTest(cli=cli):
                [_, _, row, _] = drawn(layout([sidebar.Entry("machine", "@1", "first-mate", cli=cli)], None), shown=None)
                self.assertEqual(row, f"  {mark} first-mate")

    def test_c1_a_model_longer_than_the_sidebar_is_cut(self):
        [_, _, _, row, _] = drawn(layout([sidebar.Entry("machine", "@1", "first-mate", cli="claude", model="m" * 60)]))
        self.assertEqual(row, f"│   {'m' * 29}…│")

    def test_only_the_end_of_a_line_ends_a_session(self):
        names = [f"captain a{separator}b" for separator in "\u2028\u2029\x85\x0b\x0c\x1c\r"]
        listing = "".join(f"tmux:{number} @{number} %{number} claude opus shop:{name}\n" for number, name in enumerate(names))
        self.assertEqual([entry.label for entry in sidebar.entries(listing)], names)

    def test_a_line_that_cannot_be_read_does_not_hide_the_others(self):
        self.assertEqual(sidebar.entries(f"tmux:1 @9 %9 claude\n\nx\n{EXAMPLE}"), self.entries)

    def test_c1_a_session_without_an_agent_tool_nor_a_model_does_not_shift_what_follows(self):
        [first_mate, monitor, _, captain, *_] = self.entries
        self.assertEqual((first_mate.cli, first_mate.model), ("claude", "sonnet"))
        self.assertEqual((monitor.cli, monitor.model, monitor.group, monitor.label), ("", "", "machine", "monitor"))
        self.assertEqual((captain.cli, captain.model, captain.group, captain.label), ("claude", "", "flownest", "captain #40"))

    def test_c1_a_window_without_a_handle_is_not_a_session(self):
        self.assertNotIn("@0", [entry.window for entry in self.entries])

    def test_an_entry_knows_the_handle_and_the_pane_of_its_agent(self):
        self.assertEqual(self.entries[0], sidebar.Entry("machine", "@1", "first-mate", "tmux:0000aaaa", "%1", "claude", "sonnet"))

    def test_a_window_whose_agents_pane_was_closed_by_hand_stays_listed(self):
        [entry] = sidebar.entries("tmux:0000eeee @5  claude opus orchard:developer build-12-913a\n")
        self.assertEqual((entry.window, entry.pane), ("@5", ""))

    def test_only_a_run_and_its_workers_are_named_by_the_run_first(self):
        for name, label in (("run shape-req-eca2", "shape-req-eca2 run"),
                            ("reviewer strict-quick-7-00ff", "strict-quick-7-00ff reviewer"),
                            ("captain #40", "captain #40"), ("trust claude api", "trust claude api"),
                            ("a b: c", "a b: c")):
            with self.subTest(name=name):
                self.assertEqual(sidebar.label(name), label)

    def test_a_long_name_is_cut_at_the_width(self):
        [_, _, row, *_] = drawn(layout(sidebar.entries("tmux:1 @1 %1 claude  shop:reviewer strict-quick-712-00ff\n")),
                             width=27)
        self.assertEqual(row, "│ ✻ strict-quick-712-00ff…│")

    def test_every_row_fills_the_width(self):
        rows = sidebar.render(self.lines, 0, 20, 35, "@1", None)
        self.assertEqual({sum(len(segment.text) for segment in row) for row in rows}, {35})


class HeaderTest(unittest.TestCase):
    def test_c3_it_names_the_mark_the_session_its_project_and_its_model(self):
        headers = {entry.window: sidebar.header(entry, 80) for entry in sidebar.entries(EXAMPLE)}
        self.assertEqual(headers["@5"], "#[fg=colour173]✻#[default] build-12-913a developer · orchard · opus")
        self.assertEqual(headers["@1"], "#[fg=colour173]✻#[default] first-mate · machine · sonnet")
        self.assertEqual(headers["@2"], "#[fg=colour245]▪#[default] monitor · machine")

    def test_c3_what_tmux_would_expand_in_a_name_is_kept_as_it_is(self):
        self.assertEqual(sidebar.header(sidebar.Entry("orchard", "@1", "captain #40 #{pid} 100%H", cli="claude"), 80),
                         "#[fg=colour173]✻#[default] captain ##40 ##{pid} 100%%H · orchard")


    def test_c3_a_long_title_is_cut_rather_than_the_project_and_the_model(self):
        captain = sidebar.Entry("orchard", "@1", "captain Ship 🚀 the wishlist", cli="claude", model="opus")
        for width, said in ((47, "✻ captain Ship 🚀 the wishlist · orchard · opus"), (46, "✻ captain Ship 🚀 the wishli… · orchard · opus"),
                            (5, "✻ captain S… · orchard · opus")):
            with self.subTest(width=width):
                self.assertEqual(sidebar.header(captain, width), said.replace("✻", "#[fg=colour173]✻#[default]"))


class CommandsInANameTest(unittest.TestCase):
    """A model comes from a project's configuration, a name from the title of an issue: the terminal runs none of it."""
    HOSTILE = "a\033[2J\033]52;c;eA==\a\x9b31m\u202eb"

    def setUp(self):
        self.entry = sidebar.Entry(self.HOSTILE, "@1", self.HOSTILE, cli=self.HOSTILE, model=self.HOSTILE)

    def test_a_row_only_carries_the_commands_of_the_list(self):
        rows = sidebar.render(layout([self.entry]), 0, 20, 35, "@1", "@1")
        scrolled = sidebar.render(layout([self.entry]), 2, 4, 35, "@1", None)
        for row in rows + scrolled:
            with mock.patch.object(curses, "has_colors", lambda: False):
                told = re.sub(r"\033\[[\d;]*[mG]", "", sidebar.painted(row, 35, sidebar.Palette()))
            self.assertFalse(set(told) & set("\033\a\x9b\u202e"), ascii(told))

    def test_the_header_carries_none(self):
        self.assertEqual(sidebar.header(self.entry, 200), "#[fg=colour245]▪#[default] " + " · ".join(["a[2J]52;c;eA==31mb"] * 3))


class OutlineTest(unittest.TestCase):
    """The frame of the session shown."""

    def setUp(self):
        self.entries = sidebar.entries(EXAMPLE)

    def rows(self, shown, lit=None) -> list[list[sidebar.Segment]]:
        return sidebar.render(layout(self.entries, shown), 0, 30, 35, shown, lit)

    def framed(self, shown) -> list[str]:
        """What stands inside the frame."""
        rows = ["".join(segment.text for segment in row) for row in self.rows(shown)]
        top, bottom = rows.index(f"╭{'─' * 33}╮"), rows.index(f"╰{'─' * 33}╯")
        self.assertEqual({(row[0], row[-1]) for row in rows[top + 1:bottom]}, {("│", "│")})
        self.assertFalse(any(set("╭│╰") & set(row) for row in rows[:top] + rows[bottom + 1:]))
        return [row.strip("│ ") for row in rows[top + 1:bottom]]

    def test_c2_the_frame_is_around_the_lines_of_the_session_shown_and_moves_with_it(self):
        self.assertEqual(self.framed("@1"), ["✻ first-mate", "sonnet"])
        self.assertEqual(self.framed("@5"), ["✻ build-12-913a developer", "opus"])  # the last one of the list
        self.assertEqual(self.framed("@2"), ["▪ monitor"])

    def test_c2_no_line_moves_when_another_session_is_shown(self):
        def names(shown):
            lines = layout(self.entries, shown)
            return [(row, line) for row, line in enumerate(lines) if line.kind in ("heading", "name", "model")]
        for shown in (None, "", *(entry.window for entry in self.entries)):
            with self.subTest(shown=shown):
                self.assertEqual(len(layout(self.entries, shown)), 20)
                self.assertEqual(names(shown), names("@1"))

    def test_c2_the_band_of_the_mouse_never_covers_the_frame(self):
        name, model = self.rows("@5", lit="@5")[17:19]
        for row in (name, model):
            self.assertEqual([(row[0].text, row[-1].text), {segment.lit for segment in row[1:-1]}], [("│", "│"), {True}])
        lit = [segment for row in self.rows("@5", lit="@5") for segment in row if segment.lit]
        self.assertEqual((len(lit), "outline" in {segment.style for segment in lit}), (3, False))

    def test_c2_the_frame_the_project_and_the_model_are_as_wide_whatever_they_hold(self):
        entry = sidebar.Entry("日本語" * 9, "@1", "captain 🚀 " + "日本語" * 9, cli="claude", model="é" * 40)
        for height in (20, 4):
            rows = sidebar.render(layout([entry]), 6 - height if height < 6 else 0, height, 35, "@1", None)
            self.assertEqual({cells("".join(segment.text for segment in row)) for row in rows}, {35})

    def test_c2_the_edges_of_the_frame_are_nothing_to_click(self):
        lines = layout(self.entries, "@5")
        self.assertEqual([sidebar.at(lines, 0, 30, row) for row in range(16, 20)], [None, "@5", "@5", None])
        self.assertEqual([lines[16].kind, lines[19].kind], ["top", "bottom"])

    def test_c2_the_whole_frame_is_in_view_after_a_scroll(self):
        for height in (9, 12):
            for start in (0, 6, 11):
                for entry in self.entries:
                    lines = layout(self.entries, entry.window)
                    rows = drawn(lines, sidebar.reveal(lines, start, height, entry.window), height, shown=entry.window)
                    self.assertEqual(sum(row.startswith(("╭", "╰")) for row in rows), 2, (height, start, entry.label, rows))


class ViewTest(unittest.TestCase):
    def setUp(self):
        self.lines = layout(sidebar.entries(EXAMPLE))

    def test_c2_a_row_is_its_session_and_a_project_or_an_empty_row_is_nothing(self):
        self.assertEqual([sidebar.at(self.lines, 0, 20, y) for y in range(21)],
                         [None, None, "@1", "@1", None, "@2", None, "@3", None, None, None, "@6", None,
                          None, None, "@4", None, "@5", "@5", None, None])

    def test_a_list_that_fits_never_scrolls(self):
        self.assertEqual([sidebar.clamp(top, self.lines, 20) for top in (-3, 0, 4)], [0, 0, 0])

    def test_a_list_longer_than_the_height_scrolls_to_the_session_asked(self):
        top = sidebar.reveal(self.lines, 0, 8, "@5")
        self.assertIn("@5", [sidebar.at(self.lines, top, 8, y) for y in range(8)])
        self.assertEqual(sidebar.reveal(self.lines, top, 8, "@1"), 0)


class ChoiceTest(unittest.TestCase):
    def setUp(self):
        self.entries = sidebar.entries(EXAMPLE)
        self.selection = sidebar.Selection()

    def test_c2_the_arrows_go_from_session_to_session_and_stop_at_both_ends(self):
        self.assertEqual(sidebar.step(self.entries, "@3", 1), "@6")  # over the name of the project
        self.assertEqual(sidebar.step(self.entries, "@6", -1), "@3")
        self.assertEqual(sidebar.step(self.entries, "@1", -1), "@1")
        self.assertEqual(sidebar.step(self.entries, "@5", 1), "@5")

    def test_c2_the_arrows_start_at_the_first_session_when_theirs_has_closed(self):
        self.assertEqual(sidebar.step(self.entries, "@99", 1), "@1")
        self.assertIsNone(sidebar.step([], "@1", 1))

    def test_c2_a_line_lit_by_the_keys_stays_lit_until_another_choice(self):
        self.selection.moved_by_keys("@2")
        self.assertEqual(self.selection.current(now=10_000), "@2")
        self.selection.clear()
        self.assertIsNone(self.selection.current(now=10_000))


class HoverTest(unittest.TestCase):
    def setUp(self):
        self.lines = layout(sidebar.entries(EXAMPLE))
        self.selection = sidebar.Selection()

    def lit(self, now) -> list[str]:
        rows = sidebar.render(self.lines, 0, 20, 35, "@1", self.selection.current(now))
        return ["".join(segment.text for segment in row if segment.lit).strip() for row in rows if any(map(is_lit, row))]

    def test_c5_the_line_under_the_mouse_is_lit_and_goes_out_after_the_last_move(self):
        self.selection.hovered("@5", now=100)
        self.assertEqual(self.lit(now=101.4), ["✻ build-12-913a developer", "opus"])
        self.selection.hovered("@5", now=101.4)
        self.assertEqual(self.lit(now=102.8), ["✻ build-12-913a developer", "opus"])
        self.assertEqual(self.lit(now=102.9), [])

    def test_c5_nothing_is_lit_over_a_project_nor_an_empty_row(self):
        for y in (0, 4, 25):
            self.selection.hovered("@5", now=100)
            self.selection.hovered(sidebar.at(self.lines, 0, 20, y), now=100)
            self.assertEqual(self.lit(now=100), [])

    def test_c5_the_lit_line_is_not_the_mark_of_the_session_shown(self):
        self.selection.hovered("@2", now=100)
        self.assertEqual(self.lit(now=100), ["▪ monitor"])
        self.assertEqual(drawn(self.lines, lit="@2"), drawn(self.lines))

    def test_a_key_after_a_move_lights_its_line_for_good(self):
        self.selection.hovered("@2", now=100)
        self.selection.moved_by_keys("@3")
        self.assertEqual(self.selection.current(now=200), "@3")


class ColoursTest(unittest.TestCase):
    def palette(self, colours: int) -> sidebar.Palette:
        for patch in (mock.patch.object(curses, "has_colors", lambda: colours > 0),
                      mock.patch.object(curses, "COLORS", colours, create=True)):
            patch.start()
            self.addCleanup(patch.stop)
        return sidebar.Palette()

    def drawn_as(self, style: str, colours: int = 256, lit: bool = False) -> str:
        return sidebar.attributes(sidebar.Segment("", style, lit), self.palette(colours))

    def test_c5_the_band_follows_the_background_of_the_terminal(self):
        palette = self.palette(256)
        for theme, band in (("unknown", "38;5;16;48;5;250"), ("light", "38;5;16;48;5;253"), ("dark", "38;5;231;48;5;238")):
            palette.theme = theme
            self.assertEqual(sidebar.attributes(sidebar.Segment("monitor", "plain", lit=True), palette), band)

    def test_c5_without_256_colours_the_band_is_in_reverse_video(self):
        for colours in (0, 8):
            self.assertEqual(self.drawn_as("plain", colours, lit=True), sidebar.REVERSE)

    def test_c1_each_agent_tool_has_its_colour_and_a_model_is_dimmed(self):
        styles = {"tool:claude": "38;5;173", "tool:codex": "38;5;110", "tool:": "38;5;245", "outline": "38;5;173",
                  "model": sidebar.DIM, "more": sidebar.DIM, "heading": sidebar.BOLD, "plain": sidebar.PLAIN}
        self.assertEqual({style: self.drawn_as(style) for style in styles}, styles)

    def test_c4_without_colours_the_marks_the_models_and_the_frame_are_still_there(self):
        for colours in (0, 8):
            for style in ("tool:claude", "tool:codex", "tool:", "outline", "plain"):
                self.assertEqual(self.drawn_as(style, colours), sidebar.PLAIN)

    def test_c2_the_frame_and_the_marks_are_put_at_their_column(self):
        rows = sidebar.render(layout(sidebar.entries(EXAMPLE)), 0, 30, 35, "@1", None)
        [name] = [row for row in rows if len(row) == 4 and "first-mate" in row[2].text]
        self.assertTrue(sidebar.painted(name, 35, self.palette(256)).endswith("\033[35G\033[0;38;5;173m│"))
        more = [sidebar.Segment("machine".ljust(27), "heading"), sidebar.Segment("▲ 2 more", "more")]
        self.assertIn("\033[28G\033[0;2m▲ 2 more", sidebar.painted(more, 35, self.palette(256)))

    def test_c5_the_terminals_answer_says_its_background(self):
        for reply, theme in (("]11;rgb:ffff/ffff/ffff", "light"), ("]11;rgb:0000/0000/0000", "dark"),
                             ("]11;rgb:1e1e/2a2a/ffff", "dark"), ("]11;rgb:ff/ff/f0", "light"),
                             ("]11;rgb:ffff/ff", None), ("]11;rgb:zz/zz/zz", None), ("[<0;1;1M", None), ("", None)):
            with self.subTest(reply=reply):
                self.assertEqual(sidebar.theme_of(reply), theme)


class LongListTest(unittest.TestCase):
    """Forty sessions in eight projects: 96 lines, on a pane of 20 rows."""
    HEIGHT = 20

    def setUp(self):
        self.entries = [sidebar.Entry(f"project-{project}", f"@{project}{number}", f"session {project}{number}")
                        for project in range(8) for number in range(5)]
        self.lines = layout(self.entries, None)

    def rows(self, top) -> list[str]:
        return drawn(self.lines, top, self.HEIGHT, shown=None)

    def test_c6_the_marks_say_what_is_hidden_and_the_project_stays_at_the_top(self):
        for top, (above, below) in ((0, (0, 32)), (2, (1, 31)), (50, (21, 11)), (76, (32, 0))):
            with self.subTest(top=top):
                rows = self.rows(top)
                self.assertEqual(sidebar.hidden(self.lines, top, self.HEIGHT), (above, below))
                self.assertEqual(above + below + sum("session" in row for row in rows), 40)
                self.assertEqual(rows[0], f"project-{top // 12}".ljust(35 - len(f"▲ {above} more")) + f"▲ {above} more"
                                 if above else "project-0")
                self.assertEqual(rows[-1].strip(), f"▼ {below} more" if below else "")
                self.assertEqual(len(rows), self.HEIGHT)

    def test_c6_the_marks_are_dimmed_and_the_project_bold(self):
        rows = sidebar.render(self.lines, 50, self.HEIGHT, 35, None, None)
        self.assertEqual([segment.style for segment in rows[0]], ["heading", "more"])
        self.assertEqual([segment.style for segment in rows[-1]], ["more"])

    def test_c6_every_row_is_what_is_drawn_on_it_wherever_the_list_is(self):
        labels = {entry.label: entry.window for entry in self.entries}
        for top in (0, 3, 18, 28, 76):
            rows = self.rows(top)
            for y, row in enumerate(rows):
                said = sidebar.UP if "▲" in row else sidebar.DOWN if "▼" in row else labels.get(row.strip(" ▪"))
                self.assertEqual(sidebar.at(self.lines, top, self.HEIGHT, y), said, (top, y, row))

    def test_c6_a_session_out_of_view_is_brought_between_the_marks(self):
        for start in (0, 40, 76):
            for entry in self.entries:
                top = sidebar.reveal(self.lines, start, self.HEIGHT, entry.window)
                self.assertIn(entry.label, [row.strip(" ▪") for row in self.rows(top)], (start, entry.label))
        self.assertEqual(sidebar.reveal(self.lines, 30, self.HEIGHT, "@31"), 30)  # in view: nothing moves

    def test_the_list_scrolls_no_further_than_the_session_and_its_two_free_rows(self):
        row = next(row for row, line in enumerate(self.lines) if line.kind == "name" and line.entry.window == "@20")
        self.assertEqual(sidebar.reveal(self.lines, len(self.lines), self.HEIGHT, "@20"), row - 2)
        self.assertEqual(sidebar.reveal(self.lines, 0, self.HEIGHT, "@20"), row + 3 - self.HEIGHT)

    def test_c6_a_scroll_stops_at_both_ends(self):
        self.assertEqual([sidebar.clamp(top, self.lines, self.HEIGHT) for top in (-3, 5, 76, 80, 99)], [0, 5, 76, 76, 76])

    def test_a_report_of_the_mouse_is_read(self):
        for reply, mouse in (("[<0;5;7M", (sidebar.LEFT, 6, True)), ("[<0;5;7m", (sidebar.LEFT, 6, False)),
                             ("[<64;5;1M", (sidebar.WHEEL_UP, 0, True)), ("[<65;5;1M", (sidebar.WHEEL_DOWN, 0, True)),
                             ("[<0;5M", None), ("[A", None), ("]11;rgb:ffff/ffff/ffff", None), ("", None)):
            with self.subTest(reply=reply):
                self.assertEqual(sidebar.mouse_of(reply), mouse)
        self.assertTrue(sidebar.mouse_of("[<35;5;7M").button & sidebar.MOVED)


class FactoryTest(unittest.TestCase):
    def setUp(self):
        self.servers = FakeServers()
        self.factory = factory_on(self.servers)

    def refreshed(self, last_shown):
        listed, shown = sidebar.refreshed(self.factory, last_shown)
        self.entries = listed
        return shown

    def test_c2_a_session_is_shown_by_a_new_client_so_that_no_question_of_the_former_one_is_left(self):
        [developer] = [entry for entry in sidebar.entries(EXAMPLE) if entry.window == "@5"]
        self.servers.calls.clear()
        self.assertTrue(self.factory.show(developer))
        self.assertEqual(self.servers.calls, [
            ("runwright", ["copy-mode", "-q", "-t", "%6", ";", "detach-client", "-t", "/dev/ttys042",
                           "-E", "exec tmux -u -L runwright attach-session -t %6"])])

    def test_c3_the_header_is_set_on_the_main_area_when_it_changes_only(self):
        self.servers.calls.clear()
        for title in ("one", "one", "two"):
            self.factory.title(title)
        self.assertEqual(self.servers.calls, [
            ("runwright-bridge", ["set-option", "-p", "-t", "%0", "@bridge_title", title]) for title in ("one", "two")])

    def test_c3_a_header_tmux_did_not_take_is_set_again(self):
        self.servers.set_option = mock.Mock(side_effect=[SessionsUnavailable("tmux did not answer"), ""])
        with self.assertRaises(SessionsUnavailable):
            self.factory.title("one")
        self.factory.title("one")
        self.assertEqual(self.servers.set_option.call_count, 2)

    def test_c3_a_header_that_ends_with_a_semicolon_is_not_the_end_of_the_command(self):
        self.factory.title("captain · shop;")
        self.assertEqual(self.servers.calls[-1][1][-1], "captain · shop\\;")

    def test_c3_the_header_has_the_room_of_the_main_area_less_its_border(self):
        self.assertEqual(self.factory.header_room(), 79)

    def test_c2_a_client_on_its_way_is_waited_for(self):
        self.servers.shown, waited = "", []

        def sleep(seconds):
            waited.append(seconds)
            self.servers.shown = "@0" if len(waited) == 3 else ""
        self.factory = factory_on(self.servers)
        self.factory._sleep = sleep
        self.assertTrue(self.factory.show(sidebar.entries(EXAMPLE)[1]))
        self.assertEqual((len(waited), self.servers.shown), (3, "@2"))

    def test_a_client_that_does_not_come_is_not_waited_for_long(self):
        self.servers.shown, waited = "", []
        self.factory._sleep = waited.append
        self.assertFalse(self.factory.show(sidebar.entries(EXAMPLE)[1]))
        self.assertLess(sum(waited), 1)

    def test_a_window_whose_agents_pane_was_closed_is_shown_as_it_is(self):
        self.factory.show(sidebar.Entry("orchard", "@5", "developer", "tmux:0000eeee"))
        self.assertEqual(self.servers.switches(), ["@5"])

    def test_the_session_shown_is_that_of_the_bridges_own_client(self):
        self.servers.shown = "@3"
        self.assertEqual(self.factory.shown(), "@3")
        self.servers.shown = ""
        self.assertEqual(self.factory.shown(), "")

    def test_a_client_that_shows_nothing_yet_does_not_hide_the_bridges_own(self):
        self.servers.list_clients = lambda args: "/dev/ttys001 \n\n/dev/ttys042 @3\n"
        self.assertEqual(self.factory.shown(), "@3")

    def test_the_tmux_of_the_sidebars_own_pane_never_reaches_tmux(self):
        environ = {"PATH": "/bin", "TMUX": "/tmp/tmux-1/runwright-bridge,1,0", "TMUX_PANE": "%1"}
        sidebar.refreshed(factory_on(self.servers, environ=environ), None)
        self.assertEqual({tuple(env) for env in self.servers.envs}, {("PATH",)})

    def test_c1_the_first_mate_is_shown_at_the_start(self):
        self.assertEqual(self.refreshed(None), "@1")
        self.assertEqual(self.servers.switches(), ["%1"])

    def test_c1_without_a_recorded_first_mate_the_machines_first_session_is_shown(self):
        self.factory = factory_on(self.servers, first_mate=None)
        self.servers.windows.pop(1)
        self.assertEqual(self.refreshed(None), "@2")

    def test_the_first_mate_is_shown_as_soon_as_the_client_is_there(self):
        self.servers.shown = ""
        self.assertIsNone(self.refreshed(None))
        self.servers.shown = "@0"
        self.assertEqual(self.refreshed(None), "@1")

    def test_c2_the_session_chosen_stays_marked_while_its_client_is_on_its_way(self):
        self.servers.shown = ""
        self.assertEqual(self.refreshed("@5"), "@5")

    def test_c3_the_list_follows_the_sessions(self):
        self.servers.windows.append("tmux:00001111 @7 %8 claude opus orchard:reviewer build-12-913a\n")
        self.servers.close("@6", picked="@1")
        self.refreshed("@1")
        self.assertIn("build-12-913a reviewer", [entry.label for entry in self.entries])
        self.assertNotIn("captain #40", [entry.label for entry in self.entries])
        self.assertEqual(self.servers.switches(), [])

    def test_c3_the_first_mate_is_shown_when_the_session_shown_closes(self):
        self.servers.close("@5", picked="@4")
        self.assertEqual(self.refreshed("@5"), "@1")
        self.assertEqual(self.servers.switches(), ["%1"])

    def test_c3_also_when_the_director_kept_a_pane_beside_the_agent_that_closed(self):
        self.servers.windows[5] = " @5  claude opus orchard:developer build-12-913a\n"
        self.servers.shown = "@5"
        self.assertEqual(self.refreshed("@5"), "@1")

    def test_a_window_the_director_opens_by_hand_is_left_on_screen(self):
        self.servers.windows.append(" @8    orchard:zsh\n")
        self.servers.shown = "@8"
        self.assertEqual(self.refreshed("@4"), "")
        self.servers.shown = ""
        self.assertEqual(self.refreshed(""), "")
        self.servers.shown = "@8"
        self.assertEqual(self.refreshed(""), "")
        self.assertEqual(self.servers.switches(), [])

    def test_nothing_is_shown_when_no_session_is_open(self):
        self.servers.windows = [" @0    machine:keeper\n"]
        self.assertIsNone(self.refreshed(None))
        self.assertEqual((self.entries, self.servers.switches()), ([], []))


class StubScreen:
    """A pane, by default shorter than the example's list: feeds the keys, keeps the rows it showed at each turn. As
    curses does, it is cleared by the first `refresh`, or the first read of a key, that follows a resize."""

    def __init__(self, keys, height=6):
        self.keys, self.height = list(keys), height
        self.painted = [""] * height  # what each row was last told, styles included
        self.drawn: list[list[str]] = []
        self.waits: list[int] = []  # the milliseconds given to `getch`, one after the other
        self.happening = lambda: None  # what happens while a key is waited for
        self.resized = False

    def write(self, sequence):
        for y, row in re.findall(r"\033\[(\d+);1H(.*?)\033\[K", sequence):
            self.painted[int(y) - 1] = row

    def getch(self):
        self.refresh()
        self.drawn.append([re.sub(r"\033\[[\d;]*[mG]", "", row).rstrip() for row in self.painted])
        self.happening()
        key = self.keys.pop(0)
        self.resized = self.resized or key == curses.KEY_RESIZE
        return key

    def lit(self) -> list[str]:
        """The texts under the band, in reverse video."""
        return [text.strip() for row in self.painted for text in re.findall(r"\033\[0;7m([^\033]*)", row)]

    def getmaxyx(self):
        return self.height, 36

    def refresh(self):
        if self.resized:
            self.painted, self.resized = [""] * self.height, False

    def timeout(self, milliseconds):
        self.waits.append(milliseconds)


NOTHING = -1  # what `getch` answers when nothing came in time


def report(text: str) -> list[int]:
    return [ord(character) for character in f"\033[<{text}"]


class RunTest(unittest.TestCase):
    def setUp(self):
        self.servers, self.written, self.now = FakeServers(), [], 100.0
        self.curses = {name: mock.patch.object(curses, name).start()
                       for name in ("curs_set", "use_default_colors", "raw", "mousemask", "has_colors", "flushinp")}
        self.curses["has_colors"].return_value = False
        self.addCleanup(mock.patch.stopall)

    def play(self, *keys, height=6) -> StubScreen:
        """Feed the keys, then `q`; one more turn is drawn before it."""
        screen = StubScreen([*keys, ord("q")], height)
        self.run_on(screen)
        self.assertEqual(screen.keys, [])
        return screen

    def run_on(self, screen, clock=None) -> None:
        def write(sequence):
            self.written.append(sequence)
            screen.write(sequence)
        sidebar.run(screen, factory_on(self.servers), write, clock or (lambda: self.now))

    def test_c2_the_arrows_and_enter_show_a_session(self):
        screen = self.play(curses.KEY_DOWN, ord("j"), curses.KEY_UP, 13, height=20)
        self.assertEqual(self.servers.switches(), ["%1", "%2"])
        self.assertIn("│ ▪ monitor                       │", screen.drawn[-1])

    def test_c2_a_click_shows_the_session_on_its_row(self):
        row = row_of("@5")
        screen = self.play(*report(f"0;5;{row}M"), *report(f"0;5;{row}m"), height=20)
        self.assertEqual(self.servers.switches(), ["%1", "%6"])
        self.assertIn("│ ✻ build-12-913a developer       │", screen.drawn[-1])

    def test_c2_the_frame_follows_a_click_before_the_list_is_read_again(self):
        screen = self.play(*report(f"0;5;{row_of('@2')}M"), height=20)
        self.assertEqual(sum(args[0] == "list-windows" for _, args in self.servers.calls), 1)
        first_mate = screen.drawn[-1].index("  ✻ first-mate")
        self.assertEqual([row[:1] for row in screen.drawn[-1][first_mate - 1:first_mate + 6]], ["", " ", " ", "╭", "│", "╰", " "])

    def test_c2_the_session_shown_stays_in_view_in_a_terminal_made_shorter(self):
        screen = StubScreen([*report(f"0;5;{row_of('@5')}M"), curses.KEY_RESIZE, ord("q")], 20)

        def shorter():
            if screen.keys[0] == curses.KEY_RESIZE:
                screen.height = 8
        screen.happening = shorter
        self.run_on(screen)
        self.assertIn("│ ✻ build-12-913a developer       │", screen.drawn[-1])

    def test_c1_a_click_on_a_model_shows_its_session(self):
        self.play(*report(f"0;5;{row_of('@5') + 1}M"), height=20)
        self.assertEqual(self.servers.switches(), ["%1", "%6"])

    def test_c2_a_click_beside_the_sessions_shows_nothing(self):
        for y in (1, 5, 25):
            self.play(*report(f"0;5;{y}M"), height=20)
        self.assertEqual(set(self.servers.switches()), {"%1"})

    def test_c2_enter_gives_the_keyboard_and_what_was_typed_meanwhile_is_no_command(self):
        self.play(curses.KEY_DOWN, 13, height=20)
        focus = ("runwright-bridge", ["copy-mode", "-q", "-t", "%0", ";", "select-pane", "-t", "%0"])
        self.assertEqual(self.servers.calls.count(focus), 1)
        self.curses["flushinp"].assert_called_once_with()

    def first_row(self, *keys) -> str:
        """The first row of a pane of 8 rows, after the keys: what is hidden above tells how far the list moved."""
        return self.play(*keys, height=8).drawn[-1][0]

    def test_c6_the_page_keys_and_the_wheel_scroll(self):
        down, up = report("65;5;3M"), report("64;5;3M")
        two = f"machine{'▲ 2 more':>28}"
        for keys, first_row in (([], "machine"), ([curses.KEY_NPAGE], two),
                                ([curses.KEY_NPAGE, curses.KEY_PPAGE], "machine"),
                                (down, f"machine{'▲ 1 more':>28}"), ([*down, *up], "machine"),
                                ([curses.KEY_END], f"flownest{'▲ 4 more':>27}"),
                                ([curses.KEY_END, curses.KEY_HOME], "machine")):
            with self.subTest(keys=keys):
                self.assertEqual(self.first_row(*keys), first_row)

    def test_c6_a_click_on_a_mark_scrolls_one_page_and_shows_nothing(self):
        below, above = report("0;5;8M"), report("0;5;1M")
        self.assertEqual(self.first_row(*below), f"machine{'▲ 2 more':>28}")
        self.assertEqual(self.first_row(*below, *above), "machine")
        self.assertEqual(set(self.servers.switches()), {"%1"})

    def test_c6_the_line_under_a_still_mouse_is_lit_when_the_list_moves_under_it(self):
        self.assertEqual(self.play(*report("65;5;3M"), height=8).lit(), ["▪", "monitor"])

    def test_c6_a_line_clicked_after_a_scroll_is_the_one_under_the_mouse(self):
        screen = self.play(curses.KEY_END, *report("0;5;4M"))
        self.assertEqual(self.servers.switches()[-1], "%6")
        self.assertIn("│ ✻ build-12-913a developer       │", screen.drawn[-1])

    def test_c6_the_list_scrolls_to_a_session_chosen_inside_the_factory(self):
        screen = StubScreen([NOTHING, NOTHING, ord("q")])

        def chosen():
            self.servers.shown, self.now = "@5", self.now + 2
        screen.happening = chosen
        self.run_on(screen)
        self.assertIn("│ ✻ build-12-913a developer       │", screen.drawn[-1])
        self.assertEqual(self.servers.headers(),
                         ["✻ first-mate · machine · sonnet", "✻ build-12-913a developer · orchard · opus"])

    def test_c3_the_header_follows_a_click_at_once(self):
        self.play(*report(f"0;5;{row_of('@4')}M"), height=20)
        self.assertEqual(self.servers.headers(), ["✻ first-mate · machine · sonnet", "▪ build-12-913a run · orchard"])

    def test_c3_the_header_is_empty_over_a_window_that_is_not_listed(self):
        self.servers.windows.append(" @8    orchard:zsh\n")
        screen = StubScreen([NOTHING, ord("q")], 20)

        def chosen():
            self.servers.shown, self.now = "@8", self.now + 2
        screen.happening = chosen
        self.run_on(screen)
        self.assertEqual(self.servers.headers(), ["✻ first-mate · machine · sonnet", ""])

    def test_c5_the_mouse_is_asked_for_once_and_given_back_and_curses_never_reads_it(self):
        self.play(curses.KEY_NPAGE, *report("65;5;3M"))
        self.assertEqual([self.written.count(sidebar.MOUSE_ON), self.written.count(sidebar.MOUSE_OFF)], [1, 1])
        self.assertEqual((self.written[0], self.written[-1]), (sidebar.MOUSE_ON, sidebar.MOUSE_OFF))
        self.curses["mousemask"].assert_not_called()

    def test_the_mouse_is_given_back_when_the_sidebar_fails(self):
        with self.assertRaises(IndexError):
            self.run_on(StubScreen([]))
        self.assertEqual(self.written[-1], sidebar.MOUSE_OFF)

    def test_c5_the_background_is_asked_at_each_refresh_and_its_answer_read(self):
        with mock.patch.object(sidebar.Palette, "band", autospec=True, side_effect=lambda palette: "7") as band:
            answer = [ord(character) for character in "\033]11;rgb:ffff/ffff/ffff\033\\"]
            self.play(*report("35;5;3M"), *answer, height=20)
            self.assertEqual({call.args[0].theme for call in band.call_args_list}, {"light"})
        self.assertEqual(self.written.count(sidebar.ASK_BACKGROUND), 1)

    def test_c2_the_choice_goes_out_once_it_is_shown(self):
        self.assertEqual("".join(self.play(curses.KEY_DOWN, height=20).lit()), "▪monitor")
        self.assertEqual(self.play(curses.KEY_DOWN, 13, height=20).lit(), [])

    def test_no_key_can_stop_the_sidebar_as_a_program(self):
        self.play()
        self.curses["raw"].assert_called_once_with()

    def test_what_follows_an_escape_is_not_waited_for_like_a_key(self):
        screen = self.play(27, NOTHING)
        self.assertEqual(screen.waits, [sidebar.KEY_WAIT, sidebar.REPLY_WAIT, sidebar.KEY_WAIT])
        self.assertLessEqual(sidebar.REPLY_WAIT, 100)  # the list is frozen meanwhile

    def test_c3_the_sessions_are_read_again_within_a_second(self):
        def listed(seconds) -> int:
            self.servers.calls.clear()
            screen = StubScreen([NOTHING, ord("q")])
            self.run_on(screen, lambda: self.now + seconds * len(screen.drawn))
            return sum(args[0] == "list-windows" for _, args in self.servers.calls)
        self.assertEqual((listed(0.5), listed(1)), (1, 2))

    def test_an_escape_alone_does_nothing(self):
        self.play(27, NOTHING, height=20)
        self.assertEqual(self.servers.switches(), ["%1"])

    def test_a_tmux_that_does_not_answer_is_asked_again(self):
        listing, failures = self.servers.list_windows, [SessionsUnavailable("tmux did not answer")]

        def fail_once(args):
            if failures:
                raise failures.pop()
            return listing(args)
        self.servers.list_windows = fail_once
        screen = StubScreen([NOTHING, NOTHING, ord("q")], 20)
        self.run_on(screen, lambda: self.now + 3 * len(screen.drawn))
        self.assertEqual((screen.drawn[0][0], screen.drawn[-1][0]), ("", "machine"))

    def rows_told(self, *keys) -> list[int]:
        """How many rows the terminal was told at each turn that told some."""
        self.written.clear()
        self.play(*keys, height=20)
        return [count for sequence in self.written if (count := sequence.count(";1H"))]

    def test_only_the_rows_that_change_are_told_and_all_of_them_after_a_resize(self):
        self.assertEqual(self.rows_told(NOTHING), [20])
        self.assertEqual(self.rows_told(curses.KEY_DOWN), [20, 1])
        self.assertEqual(self.rows_told(curses.KEY_RESIZE), [20, 20])

    def test_c1_the_marks_are_told_in_utf_8_whatever_the_locale(self):
        latin = io.TextIOWrapper(io.BytesIO(), encoding="iso8859-1")
        with mock.patch.object(sidebar.sys, "stdout", latin):
            sidebar._to_terminal("✻")
        self.assertEqual(latin.buffer.getvalue(), "✻".encode())

    def test_q_closes_the_bridge_and_never_the_factory(self):
        with mock.patch.object(sidebar.curses, "wrapper") as wrapper, \
                mock.patch.object(sidebar.tmux, "call", self.servers):
            sidebar.main("%0", SimpleNamespace(store=None))
        wrapper.assert_called_once()
        self.assertEqual(self.servers.calls[-1], ("runwright-bridge", ["kill-server"]))


if __name__ == "__main__":
    unittest.main()
