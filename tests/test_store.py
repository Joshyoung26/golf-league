import sqlite3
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

    def test_any_number_of_golfers_can_join_and_the_first_is_admin(self):
        first = self.league.add_player("Golfer 1", "fairway1")
        self.assertTrue(first["admin"])
        for number in range(2, 9):
            person = self.league.add_player(f"Golfer {number}", "fairway1")
            self.assertFalse(person["admin"])
        self.assertEqual(self.league.player_count(), 8)
        self.assertTrue(self.league.authenticate("Golfer 1", "fairway1")["admin"])
        self.assertFalse(self.league.authenticate("Golfer 8", "fairway1")["admin"])

    def test_the_admin_can_take_a_week_off_the_card(self):
        ada = self.league.add_player("Ada", "fairway1")
        self.league.save_score(ada["id"], 1, 88)
        self.league.clear_score(ada["id"], 1)
        self.assertNotIn((ada["id"], 1), self.league.scores())

    def test_an_older_card_makes_the_first_golfer_admin(self):
        path = Path(self.dir.name) / "old.sqlite"
        conn = sqlite3.connect(path)
        conn.execute(
            """
            CREATE TABLE players (
                id INTEGER PRIMARY KEY,
                name TEXT NOT NULL COLLATE NOCASE UNIQUE,
                salt BLOB NOT NULL,
                password_hash TEXT NOT NULL,
                created_at TEXT NOT NULL
            )
            """
        )
        conn.execute(
            "INSERT INTO players (name, salt, password_hash, created_at) VALUES (?, ?, ?, ?)",
            ("Ada", b"salt", "hash", "2020-01-01"),
        )
        conn.execute(
            "INSERT INTO players (name, salt, password_hash, created_at) VALUES (?, ?, ?, ?)",
            ("Bea", b"salt", "hash", "2020-01-02"),
        )
        conn.commit()
        conn.close()
        league = League(path)
        ada = league.player(1)
        bea = league.player(2)
        self.assertEqual(ada["name"], "Ada")
        self.assertTrue(ada["admin"])
        self.assertFalse(bea["admin"])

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
