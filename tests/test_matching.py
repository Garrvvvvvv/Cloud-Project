import sys
import unittest
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent / "backend"))
from matching import THRESHOLD, date_similarity, score_pair  # noqa: E402


def item(kind, title, labels, category="Bags", location="Library", day="2026-11-10", desc=""):
    return {"type": kind, "title": title, "labels": labels, "category": category,
            "location": location, "date": day, "description": desc}


class MatchingTests(unittest.TestCase):
    def test_same_bag_matches(self):
        lost = item("lost", "Black Wildcraft backpack", ["backpack", "bag", "black"], desc="black bag with laptop")
        found = item("found", "Black backpack", ["backpack", "bag", "black", "strap"], location="library", day="2026-11-11")
        s, _ = score_pair(lost, found)
        self.assertGreaterEqual(s, THRESHOLD)

    def test_different_items_do_not_match(self):
        lost = item("lost", "Black backpack", ["backpack", "bag", "black"])
        found = item("found", "Blue water bottle", ["bottle", "blue"], category="Water Bottles", location="Hostel H")
        s, _ = score_pair(lost, found)
        self.assertLess(s, THRESHOLD)

    def test_same_place_and_day_alone_is_not_enough(self):
        lost = item("lost", "Calculator", ["calculator"], category="Electronics")
        found = item("found", "Umbrella", ["umbrella"], category="Electronics")
        self.assertEqual(score_pair(lost, found)[0], 0.0)

    def test_found_before_lost_is_impossible(self):
        self.assertEqual(date_similarity("2026-11-20", "2026-11-10"), 0.0)
        self.assertEqual(date_similarity("2026-11-10", "2026-11-11"), 1.0)
        self.assertEqual(date_similarity("2026-11-10", "2026-12-30"), 0.0)

    def test_text_only_matching_without_photos(self):
        lost = item("lost", "Silver Casio watch", [], category="Jewellery & Watches", desc="silver casio wrist watch")
        found = item("found", "Casio watch silver", [], category="Jewellery & Watches", desc="found a silver casio watch")
        self.assertGreaterEqual(score_pair(lost, found)[0], THRESHOLD)

    def test_symmetric(self):
        a = item("lost", "Black backpack", ["backpack", "black"])
        b = item("found", "Backpack", ["backpack", "black", "bag"])
        self.assertEqual(score_pair(a, b)[0], score_pair(b, a)[0])


if __name__ == "__main__":
    unittest.main()
