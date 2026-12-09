import unittest

from scoring import adjusted_average, standings, week_points


class AverageTests(unittest.TestCase):
    def test_high_and_low_come_out(self):
        scores = [90, 80, 100, 85, 88, 92, 79, 95, 84, 91]
        average, note = adjusted_average(scores)
        kept = sorted(scores)[1:-1]
        self.assertAlmostEqual(average, sum(kept) / len(kept))
        self.assertEqual(len(kept), 8)
        self.assertNotIn(min(scores), kept)
        self.assertNotIn(max(scores), kept)
        self.assertIn("Middle 8 of 10", note)

    def test_one_tied_high_score_stays(self):
        average, _note = adjusted_average([70, 80, 80])
        self.assertAlmostEqual(average, 80.0)

    def test_two_rounds_keep_both(self):
        average, note = adjusted_average([72, 90])
        self.assertAlmostEqual(average, 81.0)
        self.assertIn("after 3 rounds", note)

    def test_empty_average(self):
        average, note = adjusted_average([])
        self.assertIsNone(average)
        self.assertIn("No scores", note)


class PointTests(unittest.TestCase):
    def test_full_field_is_a_match_against_each_golfer(self):
        posted = {1: 70, 2: 71, 3: 72, 4: 73, 5: 74, 6: 75, 7: 76}
        self.assertEqual(week_points(posted), {1: 6, 2: 5, 3: 4, 4: 3, 5: 2, 6: 1, 7: 0})

    def test_a_tie_splits_the_point(self):
        self.assertEqual(week_points({1: 80, 2: 80, 3: 90}), {1: 1.5, 2: 1.5, 3: 0})

    def test_a_golfer_playing_alone_has_no_match(self):
        self.assertEqual(week_points({4: 88}), {4: 0})

    def test_missed_week_is_absent(self):
        self.assertNotIn(9, week_points({1: 80, 2: 81}))


def _last_year(player_id: int, scores: list[int]) -> dict:
    return {(player_id, slot): strokes for slot, strokes in enumerate(scores, start=1)}


LEVEL = [80, 81, 82, 83, 84, 85, 86, 87, 88, 89]


class StandingTests(unittest.TestCase):
    def test_points_lead_and_the_average_breaks_a_tie(self):
        players = [{"id": 1, "name": "Ada"}, {"id": 2, "name": "Bea"}]
        scores = {
            (1, 1): 70,
            (2, 1): 80,
            (1, 2): 90,
            (2, 2): 75,
            (1, 3): 85,
            (2, 3): 85,
        }
        priors = {**_last_year(1, LEVEL), **_last_year(2, LEVEL)}
        rows = standings(players, scores, priors)
        self.assertEqual([row["name"] for row in rows], ["Bea", "Ada"])
        self.assertEqual(rows[0]["rank"], 1)
        self.assertEqual(rows[1]["rank"], 2)
        self.assertAlmostEqual(rows[0]["points"], 3.5)
        self.assertAlmostEqual(rows[1]["points"], 3.5)
        self.assertAlmostEqual(rows[0]["match_points"], 1.5)
        self.assertAlmostEqual(rows[0]["average_points"], 2)
        self.assertAlmostEqual(rows[0]["average"], 84.75)
        self.assertAlmostEqual(rows[1]["average"], 85.875)
        self.assertAlmostEqual(rows[0]["starting_average"], 84.5)

    def test_a_score_at_the_average_earns_a_point(self):
        players = [{"id": 1, "name": "Ada"}]
        scores = {(1, 1): 85, (1, 2): 90, (1, 3): 85}
        priors = _last_year(1, [85] * 10)
        row = standings(players, scores, priors)[0]
        self.assertAlmostEqual(row["average"], 85.0)
        self.assertAlmostEqual(row["starting_average"], 85.0)
        self.assertAlmostEqual(row["match_points"], 0)
        self.assertEqual(row["met"], {1: True, 2: False, 3: True})
        self.assertAlmostEqual(row["average_points"], 2)
        self.assertAlmostEqual(row["points"], 2)

    def test_week_one_is_judged_on_the_starting_average(self):
        players = [{"id": 1, "name": "Ada"}]
        priors = _last_year(1, LEVEL)
        row = standings(players, {(1, 1): 85}, priors)[0]
        self.assertAlmostEqual(row["starting_average"], 84.5)
        self.assertFalse(row["met"][1])
        self.assertAlmostEqual(row["average_points"], 0)
        self.assertAlmostEqual(row["average"], 85.0)

    def test_the_oldest_last_year_score_drops_off(self):
        players = [{"id": 1, "name": "Ada"}]
        priors = _last_year(1, LEVEL)
        row = standings(players, {(1, 1): 70}, priors)[0]
        kept = sorted([81, 82, 83, 84, 85, 86, 87, 88, 89, 70])[1:-1]
        self.assertAlmostEqual(row["average"], sum(kept) / len(kept))
        self.assertTrue(row["met"][1])
        self.assertNotIn(80, [row["priors"][slot] for slot in range(2, 11)] + [70])

    def test_ten_last_year_scores_are_required(self):
        players = [{"id": 1, "name": "Ada"}]
        priors = _last_year(1, [80, 81, 82])
        row = standings(players, {(1, 1): 70}, priors)[0]
        self.assertIsNone(row["average"])
        self.assertIn("3 of 10", row["average_note"])
        self.assertAlmostEqual(row["average_points"], 0)
        self.assertFalse(row["met"][1])

    def test_the_same_score_splits_the_match_and_meets_the_average(self):
        players = [{"id": 1, "name": "Ada"}, {"id": 2, "name": "Bea"}]
        scores = {(1, 1): 72, (2, 1): 72}
        priors = {**_last_year(1, [72] * 10), **_last_year(2, [72] * 10)}
        rows = standings(players, scores, priors)
        self.assertAlmostEqual(rows[0]["points"], 1.5)
        self.assertAlmostEqual(rows[1]["points"], 1.5)
        self.assertEqual(rows[0]["rank"], 1)
        self.assertEqual(rows[1]["rank"], 1)

    def test_a_long_season_keeps_the_10_most_recent_scores(self):
        players = [{"id": 1, "name": "Ada"}]
        priors = _last_year(1, LEVEL)
        scores = {(1, week): 90 for week in range(1, 11)}
        scores[(1, 11)] = 70
        scores[(1, 25)] = 80
        row = standings(players, scores, priors)[0]
        self.assertEqual(len(row["scores"]), 25)
        self.assertEqual(row["scores"][25], 80)
        self.assertIsNone(row["scores"][24])
        self.assertFalse(row["met"][1])
        self.assertTrue(row["met"][11])
        kept = sorted([90, 90, 90, 90, 90, 90, 90, 90, 70, 80])[1:-1]
        self.assertAlmostEqual(row["average"], sum(kept) / len(kept))
        self.assertEqual(len(row["priors"]), 10)
        self.assertEqual(row["week_in"], {4, 5, 6, 7, 8, 9, 10, 25})
        self.assertEqual(row["prior_in"], set())
        used = [row["scores"][week] for week in row["week_in"]]
        self.assertEqual(len(used), 8)
        self.assertAlmostEqual(sum(used) / len(used), row["average"])

    def test_the_card_marks_the_middle_8_and_leaves_the_rest_out(self):
        players = [{"id": 1, "name": "Ada"}]
        priors = _last_year(1, LEVEL)
        before = standings(players, {}, priors)[0]
        self.assertEqual(before["prior_in"], set(range(2, 10)))
        self.assertEqual(before["week_in"], set())
        self.assertAlmostEqual(sum(before["priors"][slot] for slot in before["prior_in"]) / 8, before["average"])

        row = standings(players, {(1, 1): 70}, priors)[0]
        self.assertEqual(row["prior_in"], set(range(2, 10)))
        self.assertNotIn(1, row["week_in"])
        used = [row["priors"][slot] for slot in row["prior_in"]]
        self.assertEqual(used, [81, 82, 83, 84, 85, 86, 87, 88])
        self.assertAlmostEqual(sum(used) / 8, row["average"])

        tied = standings(players, {}, _last_year(1, [72] * 10))[0]
        self.assertEqual(len(tied["prior_in"]), 8)
        self.assertAlmostEqual(tied["average"], 72.0)

        partial = standings(players, {(1, 1): 70}, _last_year(1, [80, 81, 82]))[0]
        self.assertEqual(partial["prior_in"], set())
        self.assertEqual(partial["week_in"], set())
        self.assertIsNone(partial["week_targets"][1])

    def test_a_late_score_uses_that_weeks_average_for_every_golfer(self):
        players = [{"id": 1, "name": "Ada"}, {"id": 2, "name": "Bea"}]
        priors = {**_last_year(1, LEVEL), **_last_year(2, [90] * 10)}
        scores = {}
        for week in range(2, 12):
            scores[(1, week)] = 70
            scores[(2, week)] = 70
        scores[(1, 1)] = 84
        scores[(2, 1)] = 91
        rows = {row["name"]: row for row in standings(players, scores, priors)}
        ada = rows["Ada"]
        bea = rows["Bea"]
        self.assertAlmostEqual(ada["week_targets"][1], 84.5)
        self.assertAlmostEqual(bea["week_targets"][1], 90.0)
        self.assertTrue(ada["met"][1])
        self.assertFalse(bea["met"][1])
        self.assertAlmostEqual(ada["average"], 70.0)
        self.assertAlmostEqual(bea["average"], 70.0)
        self.assertAlmostEqual(ada["week_targets"][2], 84.875)
        self.assertNotAlmostEqual(ada["week_targets"][2], ada["week_targets"][1])
        self.assertAlmostEqual(ada["match_points"], 1 + 0.5 * 10)
        self.assertAlmostEqual(bea["match_points"], 0.5 * 10)


if __name__ == "__main__":
    unittest.main()
