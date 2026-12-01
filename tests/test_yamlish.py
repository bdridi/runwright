import unittest

from runwright import yamlish
from runwright.yamlish import YamlishError


class TestYamlish(unittest.TestCase):
    def test_lit_un_mapping_imbrique_avec_ses_scalaires(self):
        """Les chaînes, entiers et booléens sont typés, l'imbrication suit l'indentation."""
        data = yamlish.parse("name: quick\nmax: 2\nflag: true\noff: false\nnodes:\n  a:\n    role: dev\n")
        self.assertEqual(data, {"name": "quick", "max": 2, "flag": True, "off": False, "nodes": {"a": {"role": "dev"}}})

    def test_lit_une_liste_de_scalaires(self):
        """Une clé suivie de lignes `- ` donne une liste."""
        self.assertEqual(yamlish.parse("action:\n  - push\n  - open\n"), {"action": ["push", "open"]})

    def test_lit_une_liste_a_la_racine(self):
        """Le document peut être une liste."""
        self.assertEqual(yamlish.parse("- a\n- 3\n"), ["a", 3])

    def test_lit_les_chaines_entre_guillemets(self):
        """Les guillemets protègent les `#` et les `:` et donnent du texte même pour un entier."""
        data = yamlish.parse("a: \"x # y: z\"\nb: 'it''s'\nc: \"12\"\n")
        self.assertEqual(data, {"a": "x # y: z", "b": "it's", "c": "12"})

    def test_ignore_les_commentaires_et_lignes_vides(self):
        """Un commentaire seul ou en fin de ligne disparaît ; un # collé à un mot reste."""
        data = yamlish.parse("# titre\n\na: 1  # fin\nb: c#d\n")
        self.assertEqual(data, {"a": 1, "b": "c#d"})

    def test_lit_une_chaine_multiligne(self):
        """`|` garde les retours à la ligne et retire le retrait commun."""
        data = yamlish.parse("prompt: |\n  one\n    two\n\n  three\nnext: 1\n")
        self.assertEqual(data, {"prompt": "one\n  two\n\nthree\n", "next": 1})

    def test_accepte_un_unique_debut_de_document(self):
        """Un seul `---` en tête est toléré."""
        self.assertEqual(yamlish.parse("---\na: 1\n"), {"a": 1})

    def test_garde_la_ligne_de_chaque_cle(self):
        """Le mapping rendu sait à quelle ligne chaque clé a été écrite."""
        data = yamlish.parse("a: 1\n\nb:\n  c: 2\n")
        self.assertEqual(yamlish.line_of(data, "b"), 3)
        self.assertEqual(yamlish.line_of(data["b"], "c"), 4)

    def test_refuse_les_tabulations(self):
        self._refuse("a:\n\tb: 1\n", 2, "tab")

    def test_refuse_les_accolades(self):
        self._refuse("a: 1\nb: {x: 1}\n", 2, "flow")

    def test_refuse_les_crochets(self):
        self._refuse("a: [1, 2]\n", 1, "flow")

    def test_refuse_les_ancres_et_alias(self):
        self._refuse("a: &x 1\n", 1, "anchor")
        self._refuse("a: 1\nb: *x\n", 2, "anchor")

    def test_refuse_les_tags(self):
        self._refuse("a: !!str 1\n", 1, "tag")

    def test_refuse_les_documents_multiples(self):
        self._refuse("a: 1\n---\nb: 2\n", 2, "multiple documents")

    def test_refuse_une_cle_en_double(self):
        self._refuse("a: 1\na: 2\n", 2, "duplicate")

    def test_refuse_une_indentation_inattendue(self):
        self._refuse("a: 1\n    b: 2\n", 2, "indentation")

    def test_refuse_un_document_vide(self):
        self._refuse("# rien\n", 1, "empty")

    def _refuse(self, text, line, fragment):
        with self.assertRaises(YamlishError) as caught:
            yamlish.parse(text)
        self.assertEqual(caught.exception.line, line)
        self.assertIn(fragment, caught.exception.message)


if __name__ == "__main__":
    unittest.main()
