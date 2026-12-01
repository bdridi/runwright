"""Parseur du sous-ensemble YAML des workflows (docs/architecture.md §2).

Accepté : mappings et listes `- ` en blocs indentés par espaces, scalaires nus ou entre guillemets, entiers,
`true`/`false`, commentaires `#`, chaînes multilignes `|`.
Refusé avec son numéro de ligne : tabulations, `{`, `[`, ancres, tags, documents multiples.
"""

import re


class YamlishError(ValueError):
    """Une construction refusée ou mal formée ; porte le numéro de ligne (à partir de 1)."""

    def __init__(self, line: int, message: str):
        super().__init__(f"line {line}: {message}")
        self.line = line
        self.message = message


class LineDict(dict):
    """Un mapping qui se souvient de la ligne de chaque clé (`lines[clé]`)."""

    def __init__(self):
        super().__init__()
        self.lines: dict[str, int] = {}


class LineList(list):
    """Une liste qui se souvient de la ligne de chaque élément (`lines[i]`)."""

    def __init__(self):
        super().__init__()
        self.lines: list[int] = []


def parse(text: str) -> dict | list:
    """Lit un texte et rend le mapping ou la liste de premier niveau."""
    return _Parser(text).parse_document()


def line_of(container, key, default: int = 0) -> int:
    """Ligne d'une clé (mapping) ou d'un indice (liste), `default` si inconnue."""
    lines = getattr(container, "lines", None)
    if isinstance(lines, dict):
        return lines.get(key, default)
    if isinstance(lines, list) and isinstance(key, int) and 0 <= key < len(lines):
        return lines[key]
    return default


class _Parser:
    def __init__(self, text: str):
        self.raw = text.split("\n")
        self.pos = 0  # indice (0-based) de la prochaine ligne à lire

    def parse_document(self) -> dict | list:
        self._reject_forbidden_lines()
        self._skip_document_start()
        first = self._peek()
        if first is None:
            raise YamlishError(1, "empty document")
        number, indent, _ = first
        if indent != 0:
            raise YamlishError(number, "the document must start at column 0")
        result = self._block(0)
        leftover = self._peek()
        if leftover is not None:
            raise YamlishError(leftover[0], "unexpected indentation")
        return result

    # -- contrôles préalables -------------------------------------------------

    def _reject_forbidden_lines(self) -> None:
        markers = 0
        for index, line in enumerate(self.raw):
            number = index + 1
            if "\t" in line:
                raise YamlishError(number, "tabs are not allowed, indent with spaces")
            if line.rstrip() == "---":
                markers += 1
                if markers > 1 or any(self._is_content(earlier) for earlier in self.raw[:index]):
                    raise YamlishError(number, "multiple documents are not supported")

    @staticmethod
    def _is_content(line: str) -> bool:
        stripped = line.strip()
        return bool(stripped) and not stripped.startswith("#")

    def _skip_document_start(self) -> None:
        while self.pos < len(self.raw) and not self._is_content(self.raw[self.pos]):
            self.pos += 1
        if self.pos < len(self.raw) and self.raw[self.pos].rstrip() == "---":
            self.pos += 1

    # -- lecture ligne à ligne -----------------------------------------------

    def _peek(self):
        """Prochaine ligne utile : (numéro, indentation, texte sans commentaire), sans la consommer."""
        index = self.pos
        while index < len(self.raw):
            line = self.raw[index]
            if self._is_content(line):
                return index + 1, _indent_of(line), _strip_comment(line).strip()
            index += 1
        return None

    def _consume(self) -> tuple[int, int, str]:
        number, indent, text = self._peek()
        self.pos = number  # numéro 1-based = indice de la ligne suivante
        return number, indent, text

    # -- blocs ---------------------------------------------------------------

    def _block(self, indent: int):
        _, _, text = self._peek()
        if text == "-" or text.startswith("- "):
            return self._list(indent)
        return self._mapping(indent)

    def _mapping(self, indent: int) -> LineDict:
        result = LineDict()
        while (line := self._peek()) is not None and line[1] == indent:
            number, _, text = self._consume()
            if text == "-" or text.startswith("- "):
                raise YamlishError(number, "a list item cannot sit inside a mapping")
            key, rest = _split_key(number, text)
            if key in result:
                raise YamlishError(number, f"duplicate key '{key}'")
            result[key] = self._value(number, indent, rest)
            result.lines[key] = number
        self._reject_stray_indent(indent)
        return result

    def _list(self, indent: int) -> LineList:
        result = LineList()
        while (line := self._peek()) is not None and line[1] == indent:
            number, _, text = self._consume()
            if not (text == "-" or text.startswith("- ")):
                raise YamlishError(number, "expected a list item starting with '- '")
            item = text[1:].strip()
            if item and _looks_like_mapping(item):
                raise YamlishError(number, "a mapping inside a list item is not supported")
            result.append(self._value(number, indent, item))
            result.lines.append(number)
        self._reject_stray_indent(indent)
        return result

    def _reject_stray_indent(self, indent: int) -> None:
        line = self._peek()
        if line is not None and line[1] > indent:
            raise YamlishError(line[0], "unexpected indentation")

    def _value(self, number: int, indent: int, rest: str):
        if rest == "":
            return self._nested_block(indent)
        if rest == "|":
            return self._multiline(indent)
        return _scalar(number, rest)

    def _nested_block(self, parent_indent: int):
        following = self._peek()
        if following is None or following[1] <= parent_indent:
            return None
        return self._block(following[1])

    def _multiline(self, parent_indent: int) -> str:
        """Corps d'un `|` : les lignes plus indentées que le parent, retrait commun enlevé."""
        body = []
        while self.pos < len(self.raw):
            line = self.raw[self.pos]
            if line.strip() and _indent_of(line) <= parent_indent:
                break
            body.append(line)
            self.pos += 1
        while body and not body[-1].strip():
            body.pop()
        filled = [line for line in body if line.strip()]
        margin = min((_indent_of(line) for line in filled), default=0)
        return "\n".join(line[margin:] for line in body) + "\n" if body else ""


# -- fonctions de texte ------------------------------------------------------

def _indent_of(line: str) -> int:
    return len(line) - len(line.lstrip(" "))


def _strip_comment(line: str) -> str:
    """Retire un commentaire `#` (en début de mot) hors des guillemets."""
    quote = None
    for index, char in enumerate(line):
        if quote:
            if char == quote:
                quote = None
        elif char in "\"'" and (index == 0 or line[index - 1] in " :-"):
            quote = char
        elif char == "#" and (index == 0 or line[index - 1] == " "):
            return line[:index].rstrip()
    return line.rstrip()


def _split_key(number: int, text: str) -> tuple[str, str]:
    match = re.match(r"^([^\s:#\"'][^:]*?):(?:\s+(.*))?$", text)
    if match is None:
        raise YamlishError(number, f"expected 'key: value', got '{text}'")
    return match.group(1), (match.group(2) or "").strip()


def _looks_like_mapping(item: str) -> bool:
    if item[0] in "\"'":
        return False
    return re.match(r"^[^\s:#][^:]*?:(\s|$)", item) is not None


def _scalar(number: int, text: str):
    _reject_special(number, text)
    if text[0] in "\"'":
        return _quoted(number, text)
    if text == "true":
        return True
    if text == "false":
        return False
    if re.fullmatch(r"-?\d+", text):
        return int(text)
    return text


def _reject_special(number: int, text: str) -> None:
    first = text[0]
    if first in "{[":
        raise YamlishError(number, "flow collections ({ or [) are not supported, use indented blocks")
    if first in "&*":
        raise YamlishError(number, "anchors and aliases (& or *) are not supported")
    if first == "!":
        raise YamlishError(number, "tags (!) are not supported")
    if first in "|>" and text != "|":
        raise YamlishError(number, f"block scalar style '{text}' is not supported, only '|'")


def _quoted(number: int, text: str) -> str:
    quote = text[0]
    if len(text) < 2 or text[-1] != quote:
        raise YamlishError(number, "unterminated quoted string")
    inner = text[1:-1]
    if quote == "'":
        return inner.replace("''", "'")
    return re.sub(r"\\(.)", lambda m: {"n": "\n", "t": "\t"}.get(m.group(1), m.group(1)), inner)
