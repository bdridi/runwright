"""The engine budget: the run holds in 500 lines of code, satellites included (AGENTS.md, "The engine's budget").

The run is `runwright/engine.py` plus every module of `runwright/` it imports and that exists only for it. The modules
imported by the engine but serving elsewhere are declared in SHARED: they have their own purpose and other readers
(actions, publish, launch, monitor, cli). Any other module imported by the engine counts in the budget: so it cannot
be subtracted by moving code out into a new module (the test sees it).
"""

import ast
import io
import tokenize
import unittest
from pathlib import Path

RUNWRIGHT = Path(__file__).resolve().parent.parent / "runwright"
CEILING = 500
WIDTH = 120
# Imported by the engine, but written for everyone: scope (actions, publish, workspace), messages (envelopes of the
# contract), roles (config and prompts, read by the CLI), routing (addressing, read by the monitor and the machine),
# issue_block (TOML block of the issues, read by actions and launch), trust (levels and gate policies, resolved by
# launch and by file-issue; the run only tightens).
SHARED = {"scope", "messages", "roles", "routing", "issue_block", "trust"}


def run_modules() -> list[Path]:
    """engine.py and the modules of `runwright/` it imports, except SHARED."""
    tree = ast.parse((RUNWRIGHT / "engine.py").read_text())
    name_list = set()
    for node_name in ast.walk(tree):
        if isinstance(node_name, ast.ImportFrom) and node_name.module == "runwright":
            name_list.update(alias.name for alias in node_name.names)
        elif isinstance(node_name, ast.ImportFrom) and node_name.module and node_name.module.startswith("runwright."):
            name_list.add(node_name.module.split(".")[1])
    satellites = sorted(n for n in name_list if (RUNWRIGHT / f"{n}.py").exists() and n not in SHARED and n != "engine")
    return [RUNWRIGHT / "engine.py"] + [RUNWRIGHT / f"{n}.py" for n in satellites]


def code_lines(file_path: Path) -> int:
    """The lines that carry code: neither blank, nor comments, nor docstrings."""
    source = file_path.read_text()
    docstrings = set()
    for node_name in ast.walk(ast.parse(source)):
        if isinstance(node_name, (ast.Module, ast.ClassDef, ast.FunctionDef, ast.AsyncFunctionDef)) and ast.get_docstring(node_name):
            first_one = node_name.body[0]
            docstrings.update(range(first_one.lineno, first_one.end_lineno + 1))
    ignores = {tokenize.COMMENT, tokenize.NL, tokenize.NEWLINE, tokenize.INDENT, tokenize.DEDENT, tokenize.ENDMARKER}
    lines = set()
    for token in tokenize.generate_tokens(io.StringIO(source).readline):
        if token.type not in ignores:
            lines.update(range(token.start[0], token.end[0] + 1))
    return len(lines - docstrings)


class TestEngineBudget(unittest.TestCase):
    def test_the_run_fits_under_the_ceiling_satellites_included(self):
        detail = {file_path.name: code_lines(file_path) for file_path in run_modules()}
        self.assertLessEqual(sum(detail.values()), CEILING, f"the run is over its budget: {detail}")

    def test_no_line_exceeds_the_width(self):
        for file_path in run_modules():
            for number, line in enumerate(file_path.read_text().splitlines(), 1):
                self.assertLessEqual(len(line), WIDTH, f"{file_path.name}:{number} is too long")

    def test_a_single_statement_per_line(self):
        for file_path in run_modules():
            tokens = tokenize.generate_tokens(io.StringIO(file_path.read_text()).readline)
            for token in tokens:
                self.assertFalse(token.type == tokenize.OP and token.string == ";",
                                 f"{file_path.name}:{token.start[0]} has several statements on one line")


if __name__ == "__main__":
    unittest.main()
