"""What of a text a terminal can be shown, and its width in cells, as tmux counts them: a name may hold anything."""

import unicodedata

# tmux draws an emoji and what completes it (a joined emoji, a skin tone) in the two cells of the first one.
JOINER, EMOJI_STYLE, SKIN_TONES = "\u200d", "\ufe0f", range(0x1F3FB, 0x1F400)
WIDE = {"W", "F"}  # the classes of East Asian width that take two cells
OBEYED = {"Cc", "Cf", "Cs", "Zl", "Zp"}  # controls, formats, lone surrogates, separators of lines and paragraphs
NO_CELL = {"Mn", "Me", "Mc", "Cf"}  # the categories drawn over the character before


def printable(text: str) -> str:
    """The text without what a terminal obeys instead of drawing it: its commands, the ends of lines, the marks that turn
    the text round. The joiner of emojis stays."""
    return "".join(character for character in unicodedata.normalize("NFC", text)
                   if character == JOINER or unicodedata.category(character) not in OBEYED)


def fit(text: str, width: int) -> str:
    """The text on exactly that many cells of the terminal, cut or filled, and nothing the terminal would obey."""
    text = printable(text)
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
