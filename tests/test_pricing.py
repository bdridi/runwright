"""Tests of the price of a response at the API rate: tokens by type, dollars, surcharges."""

import unittest

from runwright import pricing

USAGE = {"input_tokens": 10, "output_tokens": 200, "cache_read_input_tokens": 30_000,
         "cache_creation_input_tokens": 5_000,
         "cache_creation": {"ephemeral_5m_input_tokens": 1_000, "ephemeral_1h_input_tokens": 4_000}}


class PricingTest(unittest.TestCase):
    def test_the_tokens_are_read_by_type(self):
        self.assertEqual(pricing.tokens_of(USAGE), {"input": 10, "output": 200, "cache_write_5m": 1_000,
                                                    "cache_write_1h": 4_000, "cache_read": 30_000})

    def test_a_cache_written_without_detail_counts_as_5_minutes(self):
        tokens = pricing.tokens_of({"input_tokens": 1, "cache_creation_input_tokens": 700})
        self.assertEqual((tokens["cache_write_5m"], tokens["cache_write_1h"]), (700, 0))

    def test_the_dollar_follows_the_price_of_each_type(self):
        tokens = pricing.tokens_of(USAGE)
        expected = (10 * 2.00 + 200 * 10.00 + 1_000 * 2.50 + 4_000 * 4.00 + 30_000 * 0.10) / 1_000_000
        self.assertAlmostEqual(pricing.dollars("claude-sonnet-5-5", tokens, "standard"), expected)

    def test_fast_mode_doubles_opus(self):
        tokens = {"input": 1_000_000, "output": 0, "cache_write_5m": 0, "cache_write_1h": 0, "cache_read": 0}
        self.assertAlmostEqual(pricing.dollars("claude-opus-5-5", tokens, "fast"), 8.00)
        self.assertAlmostEqual(pricing.dollars("claude-sonnet-5-5", tokens, "fast"), 2.00)

    def test_each_type_of_token_has_the_price_of_its_model(self):
        million = 1_000_000
        for model, prices in {"claude-opus-5-6": (4, 20, 5, 8, 0.20), "claude-sonnet-5-6": (2, 10, 2.50, 4, 0.10),
                              "claude-fable-5-2": (8, 40, 10, 16, 0.20)}.items():
            for kind, price in zip(pricing.KINDS, prices):
                with self.subTest(model=model, kind=kind):
                    tokens = {**dict.fromkeys(pricing.KINDS, 0), kind: million}
                    self.assertAlmostEqual(pricing.dollars(model, tokens, "standard"), price)

    def test_fast_mode_doubles_opus_5_6_and_fable_cache_included_but_not_sonnet(self):
        tokens = pricing.tokens_of(USAGE)
        for model, times in {"claude-opus-5-6": 2, "claude-fable-5-2": 2, "claude-sonnet-5-6": 1}.items():
            with self.subTest(model=model):
                self.assertAlmostEqual(pricing.dollars(model, tokens, "fast"),
                                       times * pricing.dollars(model, tokens, "standard"))

    def test_a_long_haiku_prompt_changes_rate(self):
        tokens = {"input": 50_000, "output": 0, "cache_write_5m": 0, "cache_write_1h": 0, "cache_read": 60_000}
        self.assertAlmostEqual(pricing.dollars("claude-haiku-5-5", tokens, None), (50_000 * 0.50 + 60_000 * 0.05) / 1e6)

    def test_a_model_without_a_price_returns_none(self):
        self.assertIsNone(pricing.dollars("claude-unknown-9", pricing.tokens_of(USAGE), None))
        self.assertFalse(pricing.has_price("claude-unknown-9"))
        self.assertTrue(pricing.has_price("claude-opus-5-6"))


if __name__ == "__main__":
    unittest.main()
