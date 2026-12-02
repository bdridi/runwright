"""Le budget du moteur : le run tient en 500 lignes de code, satellites compris (AGENTS.md, « Le budget du moteur »).

Le run, c'est `runwright/engine.py` plus tout module de `runwright/` qu'il importe et qui n'existe que pour lui. Les modules
importés par le moteur mais qui servent ailleurs sont déclarés dans PARTAGES : ils ont leur propre objectif et d'autres
lecteurs (actions, publish, launch, monitor, cli). Tout autre module importé par le moteur compte dans le budget : on
ne peut donc pas le soustraire en sortant du code dans un nouveau module (le test le voit).
"""

import ast
import io
import tokenize
import unittest
from pathlib import Path

RUNWRIGHT = Path(__file__).resolve().parent.parent / "runwright"
PLAFOND = 500
LARGEUR = 120
# Importés par le moteur, mais écrits pour tout le monde : scope (actions, publish, workspace), messages (enveloppes
# du contrat), roles (config et prompts, lus par le CLI), routing (adressage, lu par le monitor et la machine),
# issue_block (bloc TOML des issues, lu par actions et launch), trust (niveaux et politiques des gates, résolus par
# launch et par file-issue ; le run ne fait que serrer).
PARTAGES = {"scope", "messages", "roles", "routing", "issue_block", "trust"}


def modules_du_run() -> list[Path]:
    """engine.py et les modules de `runwright/` qu'il importe, hors PARTAGES."""
    arbre = ast.parse((RUNWRIGHT / "engine.py").read_text())
    noms = set()
    for noeud in ast.walk(arbre):
        if isinstance(noeud, ast.ImportFrom) and noeud.module == "runwright":
            noms.update(alias.name for alias in noeud.names)
        elif isinstance(noeud, ast.ImportFrom) and noeud.module and noeud.module.startswith("runwright."):
            noms.add(noeud.module.split(".")[1])
    satellites = sorted(n for n in noms if (RUNWRIGHT / f"{n}.py").exists() and n not in PARTAGES and n != "engine")
    return [RUNWRIGHT / "engine.py"] + [RUNWRIGHT / f"{n}.py" for n in satellites]


def lignes_de_code(chemin: Path) -> int:
    """Les lignes qui portent du code : ni vides, ni commentaires, ni docstrings."""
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


class TestBudgetDuMoteur(unittest.TestCase):
    def test_le_run_tient_dans_le_plafond_satellites_compris(self):
        detail = {chemin.name: lignes_de_code(chemin) for chemin in modules_du_run()}
        self.assertLessEqual(sum(detail.values()), PLAFOND, f"the run is over its budget: {detail}")

    def test_aucune_ligne_ne_depasse_la_largeur(self):
        for chemin in modules_du_run():
            for numero, ligne in enumerate(chemin.read_text().splitlines(), 1):
                self.assertLessEqual(len(ligne), LARGEUR, f"{chemin.name}:{numero} is too long")

    def test_une_seule_instruction_par_ligne(self):
        for chemin in modules_du_run():
            jetons = tokenize.generate_tokens(io.StringIO(chemin.read_text()).readline)
            for jeton in jetons:
                self.assertFalse(jeton.type == tokenize.OP and jeton.string == ";",
                                 f"{chemin.name}:{jeton.start[0]} has several statements on one line")


if __name__ == "__main__":
    unittest.main()
