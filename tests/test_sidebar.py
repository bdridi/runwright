"""The bridge's sidebar (specs/features/bridge-sidebar.md): its list, its view and its choices, without a screen."""

import curses
import unittest
from unittest import mock

from runwright import sidebar

EXAMPLE = """\
 @0  machine:keeper
tmux:0000aaaa @1 %1 machine:first-mate
tmux:0000bbbb @2 %2 machine:monitor
tmux:0000cccc @3 %3 machine:dashboard
tmux:0000dddd @4 %4 orchard:run build-12-913a
tmux:0000eeee @5 %6 orchard:developer build-12-913a
tmux:0000ffff @6 %7 flownest:captain #40
"""


def drawn(lines, top=0, height=20, width=27, shown="@1", lit=None) -> list[str]:
    return ["".join(segment.text for segment in row).rstrip()
            for row in sidebar.render(lines, top, height, width, shown, lit)]


class ListTest(unittest.TestCase):
    def setUp(self):
        self.entries = sidebar.entries(EXAMPLE)
        self.lines = sidebar.layout(self.entries)

    def test_c1_the_sessions_stand_under_their_project_the_machines_first(self):
        self.assertEqual(drawn(self.lines), ["machine", "> first-mate", "  monitor", "  dashboard",
                                             "flownest", "  captain #40",
                                             "orchard", "  build-12-913a  run", "  build-12-913a  developer"])

    def test_c1_a_window_without_a_handle_is_not_a_session(self):
        self.assertNotIn("@0", [entry.window for entry in self.entries])

    def test_an_entry_knows_the_handle_and_the_pane_of_its_agent(self):
        self.assertEqual(self.entries[0], sidebar.Entry("machine", "@1", "first-mate", "tmux:0000aaaa", "%1"))

    def test_a_window_whose_agents_pane_was_closed_by_hand_stays_listed(self):
        [entry] = sidebar.entries("tmux:0000eeee @5  orchard:developer build-12-913a\n")
        self.assertEqual((entry.window, entry.pane), ("@5", ""))

    def test_only_a_run_and_its_workers_are_named_by_the_run_first(self):
        for name, label in (("run shape-req-eca2", "shape-req-eca2  run"),
                            ("reviewer strict-quick-7-00ff", "strict-quick-7-00ff  reviewer"),
                            ("captain #40", "captain #40"), ("trust claude api", "trust claude api"),
                            ("a b: c", "a b: c")):
            with self.subTest(name=name):
                self.assertEqual(sidebar.label(name), label)

    def test_a_long_name_is_cut_at_the_width(self):
        [_, row, *_] = drawn(sidebar.layout(sidebar.entries("tmux:1 @1 %1 machine:reviewer strict-quick-712-00ff\n")))
        self.assertEqual(row, "> strict-quick-712-00ff  r…")
        self.assertEqual(len(row), 27)

    def test_every_row_fills_the_width(self):
        rows = sidebar.render(self.lines, 0, 20, 27, "@1", None)
        self.assertEqual({sum(len(segment.text) for segment in row) for row in rows}, {27})


class ViewTest(unittest.TestCase):
    def setUp(self):
        self.lines = sidebar.layout(sidebar.entries(EXAMPLE))

    def test_c2_a_row_is_its_session_and_a_project_or_an_empty_row_is_nothing(self):
        self.assertEqual([sidebar.at(self.lines, 0, 20, y) for y in range(10)],
                         [None, "@1", "@2", "@3", None, "@6", None, "@4", "@5", None])

    def test_a_list_that_fits_never_scrolls(self):
        self.assertEqual([sidebar.clamp(top, self.lines, 20) for top in (-3, 0, 4)], [0, 0, 0])

    def test_a_list_longer_than_the_height_scrolls_to_the_session_asked(self):
        top = sidebar.reveal(self.lines, 0, 5, "@5")
        self.assertIn("@5", [sidebar.at(self.lines, top, 5, y) for y in range(5)])
        self.assertEqual(sidebar.reveal(self.lines, top, 5, "@1"), 0)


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
        self.lines = sidebar.layout(sidebar.entries(EXAMPLE))
        self.selection = sidebar.Selection()

    def lit(self, now) -> list[str]:
        rows = sidebar.render(self.lines, 0, 20, 27, "@1", self.selection.current(now))
        return [segment.text.strip() for row in rows for segment in row if segment.lit]

    def test_c5_the_line_under_the_mouse_is_lit_and_goes_out_after_the_last_move(self):
        self.selection.hovered("@5", now=100)
        self.assertEqual(self.lit(now=101.4), ["build-12-913a  developer"])
        self.selection.hovered("@5", now=101.4)
        self.assertEqual(self.lit(now=102.8), ["build-12-913a  developer"])
        self.assertEqual(self.lit(now=102.9), [])

    def test_c5_nothing_is_lit_over_a_project_nor_an_empty_row(self):
        for y in (0, 15):
            self.selection.hovered("@5", now=100)
            self.selection.hovered(sidebar.at(self.lines, 0, 20, y), now=100)
            self.assertEqual(self.lit(now=100), [])

    def test_c5_the_lit_line_is_not_the_mark_of_the_session_shown(self):
        self.selection.hovered("@2", now=100)
        self.assertEqual(self.lit(now=100), ["monitor"])
        self.assertEqual(drawn(self.lines, lit="@2")[1:3], ["> first-mate", "  monitor"])

    def test_a_key_after_a_move_lights_its_line_for_good(self):
        self.selection.hovered("@2", now=100)
        self.selection.moved_by_keys("@3")
        self.assertEqual(self.selection.current(now=200), "@3")


class ColoursTest(unittest.TestCase):
    def palette(self, colours: int) -> sidebar.Palette:
        for name, double in (("has_colors", lambda: colours > 0), ("init_pair", self.pairs_made),
                             ("color_pair", lambda number: number << 8)):
            patch = mock.patch.object(curses, name, double)
            patch.start()
            self.addCleanup(patch.stop)
        patch = mock.patch.object(curses, "COLORS", colours, create=True)
        patch.start()
        self.addCleanup(patch.stop)
        return sidebar.Palette()

    def setUp(self):
        self.pairs: dict[int, tuple[int, int]] = {}
        self.lit = sidebar.Segment("monitor", "plain", lit=True)

    def pairs_made(self, number, text, background):
        self.pairs[number] = (text, background)

    def test_c5_the_band_follows_the_background_of_the_terminal(self):
        palette = self.palette(256)
        for theme, band in (("unknown", (16, 250)), ("light", (16, 253)), ("dark", (231, 238)), ("light", (16, 253))):
            palette.theme = theme
            self.assertEqual(self.pairs[sidebar.attributes(self.lit, palette) >> 8], band)
        self.assertEqual(len(self.pairs), 3)  # each pair is made once

    def test_c5_without_256_colours_the_band_is_in_reverse_video(self):
        for colours in (0, 8):
            self.assertEqual(sidebar.attributes(self.lit, self.palette(colours)), curses.A_REVERSE)

    def test_a_projects_name_is_bold_and_a_session_plain(self):
        palette = self.palette(256)
        self.assertEqual([sidebar.attributes(sidebar.Segment("", style), palette) for style in ("heading", "plain", "shown")],
                         [curses.A_BOLD, curses.A_NORMAL, curses.A_NORMAL])

    def test_c5_the_terminals_answer_says_its_background(self):
        for reply, theme in (("]11;rgb:ffff/ffff/ffff", "light"), ("]11;rgb:0000/0000/0000", "dark"),
                             ("]11;rgb:1e1e/2a2a/ffff", "dark"), ("]11;rgb:ff/ff/f0", "light"),
                             ("]11;rgb:ffff/ff", None), ("]11;rgb:zz/zz/zz", None), ("[<0;1;1M", None), ("", None)):
            with self.subTest(reply=reply):
                self.assertEqual(sidebar.theme_of(reply), theme)


class LongListTest(unittest.TestCase):
    """Forty sessions in eight projects: 48 lines, on a pane of 20 rows."""
    HEIGHT = 20

    def setUp(self):
        self.entries = [sidebar.Entry(f"project-{project}", f"@{project}{number}", f"session {project}{number}")
                        for project in range(8) for number in range(5)]
        self.lines = sidebar.layout(self.entries)

    def rows(self, top) -> list[str]:
        return drawn(self.lines, top, self.HEIGHT, shown=None)

    def test_c6_the_marks_say_what_is_hidden_and_the_project_stays_at_the_top(self):
        for top, (above, below) in ((0, (0, 25)), (1, (1, 24)), (25, (21, 4)), (28, (24, 0))):
            with self.subTest(top=top):
                rows = self.rows(top)
                self.assertEqual(sidebar.hidden(self.lines, top, self.HEIGHT), (above, below))
                self.assertEqual(above + below + sum("session" in row for row in rows), 40)
                self.assertEqual(rows[0], f"project-{top // 6}".ljust(27 - len(f"▲ {above} more")) + f"▲ {above} more"
                                 if above else "project-0")
                self.assertEqual(rows[-1].strip(), f"▼ {below} more" if below else "session 74")
                self.assertEqual(len(rows), self.HEIGHT)

    def test_c6_the_marks_are_dimmed_and_the_project_bold(self):
        rows = sidebar.render(self.lines, 25, self.HEIGHT, 27, None, None)
        self.assertEqual([segment.style for segment in rows[0]], ["heading", "more"])
        self.assertEqual([segment.style for segment in rows[-1]], ["more"])

    def test_c6_every_row_is_what_is_drawn_on_it_wherever_the_list_is(self):
        labels = {entry.label: entry.window for entry in self.entries}
        for top in (0, 3, 18, 28):
            rows = self.rows(top)
            for y, row in enumerate(rows):
                said = sidebar.UP if "▲" in row else sidebar.DOWN if "▼" in row else labels.get(row.strip())
                self.assertEqual(sidebar.at(self.lines, top, self.HEIGHT, y), said, (top, y, row))

    def test_c6_a_session_out_of_view_is_brought_between_the_marks(self):
        for start in (0, 14, 28):
            for entry in self.entries:
                top = sidebar.reveal(self.lines, start, self.HEIGHT, entry.window)
                self.assertIn(entry.label, [row.strip() for row in self.rows(top)], (start, entry.label))
        self.assertEqual(sidebar.reveal(self.lines, 14, self.HEIGHT, "@31"), 14)  # in view: nothing moves

    def test_c6_a_scroll_stops_at_both_ends(self):
        self.assertEqual([sidebar.clamp(top, self.lines, self.HEIGHT) for top in (-3, 5, 28, 31, 99)], [0, 5, 28, 28, 28])

    def test_a_report_of_the_mouse_is_read(self):
        for reply, mouse in (("[<0;5;7M", (sidebar.LEFT, 6, True)), ("[<0;5;7m", (sidebar.LEFT, 6, False)),
                             ("[<64;5;1M", (sidebar.WHEEL_UP, 0, True)), ("[<65;5;1M", (sidebar.WHEEL_DOWN, 0, True)),
                             ("[<0;5M", None), ("[A", None), ("]11;rgb:ffff/ffff/ffff", None), ("", None)):
            with self.subTest(reply=reply):
                self.assertEqual(sidebar.mouse_of(reply), mouse)
        self.assertTrue(sidebar.mouse_of("[<35;5;7M").button & sidebar.MOVED)


if __name__ == "__main__":
    unittest.main()
