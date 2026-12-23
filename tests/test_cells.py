"""The width of a text in the cells of a terminal, as tmux draws it."""

import unittest

from runwright.cells import cells, fit, printable


class CellsTest(unittest.TestCase):
    """A name is counted in the cells of the terminal: the title of an issue holds accents and emojis."""

    def test_a_character_takes_the_cells_tmux_draws_it_on(self):
        for text, width in (("build", 5), ("日本", 4), ("한", 2), ("🚀", 2), ("✅", 2), ("e\u0301te\u0301", 3), ("❤", 1),
                            ("❤\ufe0f", 2), ("⚡\ufe0f", 2), ("1\ufe0f\u20e3", 2), ("👩\u200d💻", 2), ("👍🏽", 2), ("👍 🏽", 5),
                            ("🇫🇷", 2), ("🏳\ufe0f\u200d🌈", 2), ("👩💻", 4), ("a\u200db", 2), ("नमस्ते", 4), ("…│✻", 3), ("", 0)):
            with self.subTest(text=text):
                self.assertEqual(cells(text), width)

    def test_nothing_that_commands_the_terminal_or_turns_the_text_round_is_left(self):
        for text, left in (("a\033[2Jb", "a[2Jb"), ("a\x9b2Jb", "a2Jb"), ("\033]52;c;eA==\a", "]52;c;eA=="), ("a\tb\r\n\x7f", "ab"),
                           ("a\u202eb\u2066c\u200f", "abc"), ("a\u2028b\u2029c\x85", "abc"), ("👩\u200d💻 ❤\ufe0f", "👩\u200d💻 ❤\ufe0f")):
            with self.subTest(text=text):
                self.assertEqual(printable(text), left)
                self.assertEqual(fit(text, 20).rstrip(), left)

    def test_a_text_is_cut_and_filled_to_the_cells_asked(self):
        for text, fitted in (("🚀 ship", "🚀 ship  "), ("日本語日本語", "日本語日…"), ("a日本語日本", "a日本語… "),
                             ("e\u0301te\u0301", "été      "), ("👩\u200d💻👩\u200d💻👩\u200d💻👩\u200d💻👩\u200d💻", "👩\u200d💻" * 4 + "…"),
                             ("123456789", "123456789"), ("1234567890", "12345678…")):
            with self.subTest(text=text):
                self.assertEqual(fit(text, 9), fitted)
                self.assertEqual(cells(fit(text, 9)), 9)
        self.assertEqual(fit("日本", 1), "…")


if __name__ == "__main__":
    unittest.main()
