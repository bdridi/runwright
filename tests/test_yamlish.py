import unittest

from runwright import yamlish
from runwright.yamlish import YamlishError


class TestYamlish(unittest.TestCase):
    def test_reads_a_nested_mapping_with_its_scalars(self):
        """Strings, integers and booleans are typed, nesting follows the indentation."""
        data = yamlish.parse("name: quick\nmax: 2\nflag: true\noff: false\nnodes:\n  a:\n    role: dev\n")
        self.assertEqual(data, {"name": "quick", "max": 2, "flag": True, "off": False, "nodes": {"a": {"role": "dev"}}})

    def test_reads_a_list_of_scalars(self):
        """A key followed by `- ` lines gives a list."""
        self.assertEqual(yamlish.parse("action:\n  - push\n  - open\n"), {"action": ["push", "open"]})

    def test_reads_a_list_at_the_root(self):
        """The document can be a list."""
        self.assertEqual(yamlish.parse("- a\n- 3\n"), ["a", 3])

    def test_reads_quoted_strings(self):
        """Quotes protect `#` and `:` and give text even for an integer."""
        data = yamlish.parse("a: \"x # y: z\"\nb: 'it''s'\nc: \"12\"\n")
        self.assertEqual(data, {"a": "x # y: z", "b": "it's", "c": "12"})

    def test_ignores_comments_and_blank_lines(self):
        """A comment alone or at the end of a line disappears; a # glued to a word stays."""
        data = yamlish.parse("# title\n\na: 1  # end\nb: c#d\n")
        self.assertEqual(data, {"a": 1, "b": "c#d"})

    def test_reads_a_multiline_string(self):
        """`|` keeps the line breaks and removes the common indentation."""
        data = yamlish.parse("prompt: |\n  one\n    two\n\n  three\nnext: 1\n")
        self.assertEqual(data, {"prompt": "one\n  two\n\nthree\n", "next": 1})

    def test_accepts_a_single_document_start(self):
        """A single leading `---` is tolerated."""
        self.assertEqual(yamlish.parse("---\na: 1\n"), {"a": 1})

    def test_keeps_the_line_of_each_key(self):
        """The returned mapping knows on which line each key was written."""
        data = yamlish.parse("a: 1\n\nb:\n  c: 2\n")
        self.assertEqual(yamlish.line_of(data, "b"), 3)
        self.assertEqual(yamlish.line_of(data["b"], "c"), 4)

    def test_refuses_tabs(self):
        self._refuse("a:\n\tb: 1\n", 2, "tab")

    def test_refuses_braces(self):
        self._refuse("a: 1\nb: {x: 1}\n", 2, "flow")

    def test_refuses_brackets(self):
        self._refuse("a: [1, 2]\n", 1, "flow")

    def test_refuses_anchors_and_aliases(self):
        self._refuse("a: &x 1\n", 1, "anchor")
        self._refuse("a: 1\nb: *x\n", 2, "anchor")

    def test_refuses_tags(self):
        self._refuse("a: !!str 1\n", 1, "tag")

    def test_refuses_multiple_documents(self):
        self._refuse("a: 1\n---\nb: 2\n", 2, "multiple documents")

    def test_refuses_a_duplicate_key(self):
        self._refuse("a: 1\na: 2\n", 2, "duplicate")

    def test_refuses_an_unexpected_indentation(self):
        self._refuse("a: 1\n    b: 2\n", 2, "indentation")

    def test_refuses_an_empty_document(self):
        self._refuse("# nothing\n", 1, "empty")

    def _refuse(self, text, line, fragment):
        with self.assertRaises(YamlishError) as caught:
            yamlish.parse(text)
        self.assertEqual(caught.exception.line, line)
        self.assertIn(fragment, caught.exception.message)


if __name__ == "__main__":
    unittest.main()
