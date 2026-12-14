"""Tests of the backlog labels a project declares."""

import tempfile
import unittest
from pathlib import Path

from runwright import backlog

CONFIG = {"backlog": {"label_prefixes": ["journey:", "capability:"]}, "specs": {"dir": "specs"}}


class TestLine(unittest.TestCase):
    def test_the_line_names_the_declared_prefixes(self):
        line = backlog.line(CONFIG)
        self.assertTrue(line.startswith("Backlog labels: use only the repo's existing labels with the prefixes "
                                        "`journey:`, `capability:`"), line)

    def test_no_prefix_no_line(self):
        self.assertEqual("", backlog.line({"backlog": {"label_prefixes": []}}))
        self.assertEqual("", backlog.line({}))


class TestCapabilityLabels(unittest.TestCase):
    def setUp(self):
        self.home = Path(tempfile.mkdtemp())
        folder = self.home / "specs" / "capabilities"
        folder.mkdir(parents=True)
        for name in ("sharing.md", "billing.md", "notes.txt"):
            (folder / name).write_text("x", encoding="utf-8")

    def test_one_sorted_label_per_capability_spec(self):
        self.assertEqual(["capability:billing", "capability:sharing"], backlog.capability_labels(CONFIG, self.home))

    def test_none_without_the_capability_prefix(self):
        config = {**CONFIG, "backlog": {"label_prefixes": ["journey:"]}}
        self.assertEqual([], backlog.capability_labels(config, self.home))

    def test_none_without_the_folder(self):
        self.assertEqual([], backlog.capability_labels(CONFIG, Path(tempfile.mkdtemp())))
