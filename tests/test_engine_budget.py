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
PLAFOND = 500
LARGEUR = 120
# Imported by the engine, but written for everyone: scope (actions, publish, workspace), messages (envelopes of the
# contract), roles (config and prompts, read by the CLI), routing (addressing, read by the monitor and the machine),
# issue_block (TOML block of the issues, read by actions and launch), trust (levels and gate policies, resolved by
# launch and by file-issue; the run only tightens).
SHARED = {"scope", "messages", "roles", "routing", "issue_block", "trust"}


def run_modules() -> list[Path]:
    """engine.py and the modules of `runwright/` it imports, except SHARED."""
    arbre = ast.parse((RUNWRIGHT / "engine.py").read_text())
    noms = set()
    for noeud in ast.walk(arbre):
        if isinstance(noeud, ast.ImportFrom) and noeud.module == "runwright":
            noms.update(alias.name for alias in noeud.names)
        elif isinstance(noeud, ast.ImportFrom) and noeud.module and noeud.module.startswith("runwright."):
            noms.add(noeud.module.split(".")[1])
    satellites = sorted(n for n in noms if (RUNWRIGHT / f"{n}.py").exists() and n not in SHARED and n != "engine")
    return [RUNWRIGHT / "engine.py"] + [RUNWRIGHT / f"{n}.py" for n in satellites]


def code_lines(chemin: Path) -> int:
    """The lines that carry code: neither blank, nor comments, nor docstrings."""
    source = chemin.read_text()
    docstrings = set()
    for noeud in ast.walk(ast.parse(source)):
        if isinstance(noeud, (ast.Module, ast.ClassDef, ast.FunctionDef, ast.AsyncFunctionDef)) and ast.get_docstring(noeud):
            premier = noeud.body[0]
            docstrings.update(range(premier.lineno, premier.end_lineno + 1))
    ignores = {tokenize.COMMENT, tokenize.NL, tokenize.NEWLINE, tokenize.INDENT, tokenize.DEDENT, tokenize.ENDMARKER}
    lignes = set()
    for jeton in tokenize.generate_tokens(io.StringIO(source).readline):
        if jeton.type not in ignores:
            lignes.update(range(jeton.start[0], jeton.end[0] + 1))
    return len(lignes - docstrings)


class TestEngineBudget(unittest.TestCase):
    def test_the_run_fits_under_the_ceiling_satellites_included(self):
        detail = {chemin.name: code_lines(chemin) for chemin in run_modules()}
        self.assertLessEqual(sum(detail.values()), PLAFOND, f"the run is over its budget: {detail}")

    def test_no_line_exceeds_the_width(self):
        for chemin in run_modules():
            for numero, ligne in enumerate(chemin.read_text().splitlines(), 1):
                self.assertLessEqual(len(ligne), LARGEUR, f"{chemin.name}:{numero} is too long")

    def test_a_single_statement_per_line(self):
        for chemin in run_modules():
            jetons = tokenize.generate_tokens(io.StringIO(chemin.read_text()).readline)
            for jeton in jetons:
                self.assertFalse(jeton.type == tokenize.OP and jeton.string == ";",
                                 f"{chemin.name}:{jeton.start[0]} has several statements on one line")


if __name__ == "__main__":
    unittest.main()
