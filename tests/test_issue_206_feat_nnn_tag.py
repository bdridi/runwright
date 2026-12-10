"""A criterion is tagged with what an item really has, never a `FEAT-NNN` the product skill forbids
(bdridi/runwright#206)."""

import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
HARNESS = sorted((ROOT / "philosophy").rglob("*.md")) + sorted((ROOT / "skills").rglob("*.md"))


class FeatNnnTagTest(unittest.TestCase):
    def test_no_rule_nor_skill_tags_a_criterion_with_feat_nnn(self):
        prescribing = [str(path.relative_to(ROOT)) for path in HARNESS
                       if "@FEAT-NNN" in path.read_text(encoding="utf-8")]
        self.assertEqual([], prescribing)


if __name__ == "__main__":
    unittest.main()
