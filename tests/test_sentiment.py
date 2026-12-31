import unittest

from run_sentiment import breakdown, classify_notes


class SentimentGateTests(unittest.TestCase):
    def test_requires_supported_polarity_without_conflict_and_preserves_blank_notes(self):
        notes = [{"free_text_note": text} for text in ("", "agreement", "context", "conflict", "mixed", "weak")]
        direct = {
            "agreement": ("neutral", .9, .06),
            "context": ("neutral", .7, .2),
            "conflict": ("neutral", .9, .06),
            "mixed": ("negative", .9, .06),
            "weak": ("neutral", .65, .2),
        }
        context = {
            "agreement": ("neutral", .9, .2),
            "context": ("negative", .9, .1),
            "conflict": ("negative", .9, .1),
            "mixed": ("negative", .9, .8),
            "weak": ("neutral", .5, .4),
        }
        rows = classify_notes(notes, direct, context, minimum=.8)
        self.assertEqual(breakdown(rows), {"total": 6, "negative": 1, "neutral": 1, "positive": 0, "unknown": 4})
        self.assertEqual(
            [row["review_reason"] for row in rows],
            ["empty_note", "", "", "conflicting_signals", "conflicting_signals", "below_score_threshold"],
        )
        self.assertTrue(all("free_text_note" not in row for row in rows))
