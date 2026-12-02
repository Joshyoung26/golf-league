import tempfile
import unittest
from pathlib import Path

from store import League, LeagueError


class StoreTests(unittest.TestCase):
    def setUp(self):
        self.dir = tempfile.TemporaryDirectory()
        self.league = League(Path(self.dir.name) / "league.sqlite")

    def tearDown(self):
        self.dir.cleanup()

    def test_a_golfer_can_join_and_replace_a_score(self):
        ada = self.league.add_player("Ada", "fairway1")
        self.assertEqual(self.league.authenticate("ada", "fairway1")["id"], ada["id"])
        self.assertIsNone(self.league.authenticate("Ada", "wrong-password"))
        self.league.save_score(ada["id"], 1, 88)
        self.league.save_score(ada["id"], 1, 84)
        self.assertEqual(self.league.scores()[(ada["id"], 1)], 84)

    def test_the_eighth_golfer_is_refused(self):
        for number in range(1, 8):
            self.league.add_player(f"Golfer {number}", "fairway1")
        with self.assertRaises(LeagueError):
            self.league.add_player("Golfer 8", "fairway1")

    def test_duplicate_name_is_refused(self):
        self.league.add_player("Ada", "fairway1")
        with self.assertRaises(LeagueError):
            self.league.add_player("ada", "another12")

    def test_a_short_password_is_refused(self):
        with self.assertRaises(ValueError):
            self.league.add_player("Ada", "short")

    def test_last_year_scores_save_and_a_blank_clears_one(self):
        ada = self.league.add_player("Ada", "fairway1")
        slots = {slot: 80 + slot for slot in range(1, 11)}
        self.league.save_priors(ada["id"], slots)
        self.assertEqual(self.league.priors()[(ada["id"], 1)], 81)
        slots[3] = None
        self.league.save_priors(ada["id"], slots)
        self.assertNotIn((ada["id"], 3), self.league.priors())
        self.assertEqual(self.league.priors()[(ada["id"], 10)], 90)


if __name__ == "__main__":
    unittest.main()
