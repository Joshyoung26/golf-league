"""League math. Scores are gross strokes. Low score finishes ahead.

The season runs 25 weeks. The starting average is 10 scores from last
year. The highest and the lowest come out, leaving the middle 8. Each
score posted this year pushes the oldest score off that list of 10.

Each week a golfer plays a match against every other golfer who posted.
A win is one point. A tie splits that point. A score at or under the
average carried into that week is one more point. A missed week is zero.
"""

from __future__ import annotations

SEASON_LENGTH = 25
AVERAGE_WINDOW = 10
PRIOR_SLOTS = list(range(1, 11))
SEASON_WEEKS = list(range(1, SEASON_LENGTH + 1))


def adjusted_average(strokes: list[int]) -> tuple[float | None, str]:
    if not strokes:
        return None, "No scores yet."
    ordered = sorted(int(s) for s in strokes)
    if len(ordered) >= 3:
        used = ordered[1:-1]
        note = f"Middle {len(used)} of {len(ordered)}. The high score and the low score are out."
    else:
        used = ordered
        if len(used) == 1:
            note = "The one round counts. The high and the low come out after 3 rounds."
        else:
            note = f"All {len(used)} rounds count. The high and the low come out after 3 rounds."
    return sum(used) / len(used), note


def week_points(strokes_by_player: dict[int, int]) -> dict[int, float]:
    """Match points for one week. One point per win, half a point per tie."""
    awarded = {player_id: 0.0 for player_id in strokes_by_player}
    ids = list(strokes_by_player)
    for index, left in enumerate(ids):
        for right in ids[index + 1:]:
            left_score = strokes_by_player[left]
            right_score = strokes_by_player[right]
            if left_score < right_score:
                awarded[left] += 1
            elif right_score < left_score:
                awarded[right] += 1
            else:
                awarded[left] += 0.5
                awarded[right] += 0.5
    return awarded


def meets_average(strokes: int, average: float | None) -> bool:
    """True when the score is the average carried into the week, or lower."""
    if average is None:
        return False
    return int(strokes) <= float(format_average(average))


def _slots_for(player_id: int, priors: dict[tuple[int, int], int]) -> dict[int, int]:
    return {slot: strokes for (owner, slot), strokes in priors.items() if owner == player_id}


def _history(prior_slots: dict[int, int], season: dict[int, int], before_week: int | None) -> list[tuple[str, int, int]] | None:
    """Posted scores in order, oldest first. None until last year has all 10.

    Each item is ("prior", slot, strokes) or ("week", week, strokes).
    A missed week is left out, so it does not take a place in the 10.
    """
    if any(slot not in prior_slots for slot in PRIOR_SLOTS):
        return None
    items = [("prior", slot, prior_slots[slot]) for slot in PRIOR_SLOTS]
    for week in SEASON_WEEKS:
        if before_week is not None and week >= before_week:
            break
        if week in season:
            items.append(("week", week, season[week]))
    return items


def _window(prior_slots: dict[int, int], season: dict[int, int], before_week: int | None) -> list[int] | None:
    """Most recent 10 scores older than before_week. None until last year has 10."""
    items = _history(prior_slots, season, before_week)
    if items is None:
        return None
    return [strokes for _kind, _key, strokes in items[-AVERAGE_WINDOW:]]


def scores_in_average(prior_slots: dict[int, int], season: dict[int, int]) -> tuple[set[int], set[int]]:
    """Prior slots and season weeks that are in the current average.

    The pool is the 10 most recent posted scores. One lowest score and one
    highest score of that pool are left out. The other 8 are the average.
    When two scores tie, the older one is the one left out.
    """
    items = _history(prior_slots, season, None)
    if not items:
        return set(), set()
    window = items[-AVERAGE_WINDOW:]
    low = min(strokes for _kind, _key, strokes in window)
    high = max(strokes for _kind, _key, strokes in window)
    drop: set[int] = set()
    for index, (_kind, _key, strokes) in enumerate(window):
        if strokes == low:
            drop.add(index)
            break
    for index, (_kind, _key, strokes) in enumerate(window):
        if index in drop:
            continue
        if strokes == high:
            drop.add(index)
            break
    prior_in: set[int] = set()
    week_in: set[int] = set()
    for index, (kind, key, _strokes) in enumerate(window):
        if index in drop:
            continue
        if kind == "prior":
            prior_in.add(key)
        else:
            week_in.add(key)
    return prior_in, week_in


def targets_by_week(prior_slots: dict[int, int], season: dict[int, int]) -> dict[int, float | None]:
    """The average carried into each week. Later scores do not change an earlier week."""
    targets = {}
    for week in SEASON_WEEKS:
        window = _window(prior_slots, season, week)
        if window is None:
            targets[week] = None
        else:
            targets[week], _note = adjusted_average(window)
    return targets


def _player_card(prior_slots: dict[int, int], season: dict[int, int]) -> dict:
    filled = sum(1 for slot in PRIOR_SLOTS if slot in prior_slots)
    season_scores = {week: season[week] for week in SEASON_WEEKS if week in season}
    targets = targets_by_week(prior_slots, season_scores)
    met = {week: meets_average(strokes, targets[week]) for week, strokes in season_scores.items()}
    if filled < 10:
        return {
            "average": None,
            "starting_average": None,
            "average_note": f"{filled} of 10 last-year scores. The starting average needs all 10.",
            "met": met,
            "week_targets": targets,
        }
    starting, _note = adjusted_average([prior_slots[slot] for slot in PRIOR_SLOTS])
    current, _note = adjusted_average(_window(prior_slots, season_scores, None))
    if season_scores:
        note = f"Middle 8 of the last 10. Started at {format_average(starting)}."
    else:
        note = "Starting average from last year. Middle 8 of 10. The high score and the low score are out."
    return {
        "average": current,
        "starting_average": starting,
        "average_note": note,
        "met": met,
        "week_targets": targets,
    }


def standings(
    players: list[dict],
    scores: dict[tuple[int, int], int],
    priors: dict[tuple[int, int], int] | None = None,
) -> list[dict]:
    """players need id and name. scores map (player id, week) to strokes.

    priors map (player id, slot 1 to 10) to a last-year score. Slot 1 is oldest.
    """
    if priors is None:
        priors = {}
    cards = {}
    seasons = {}
    for player in players:
        season = {
            week: scores[(player["id"], week)]
            for week in SEASON_WEEKS
            if (player["id"], week) in scores
        }
        seasons[player["id"]] = season
        cards[player["id"]] = _player_card(_slots_for(player["id"], priors), season)

    match_totals = {player["id"]: 0.0 for player in players}
    for week in SEASON_WEEKS:
        posted = {
            player["id"]: seasons[player["id"]][week]
            for player in players
            if week in seasons[player["id"]]
        }
        for player_id, points in week_points(posted).items():
            match_totals[player_id] += points

    rows = []
    for player in players:
        card = cards[player["id"]]
        season = seasons[player["id"]]
        average_points = float(sum(1 for week in season if card["met"].get(week)))
        prior_slots = _slots_for(player["id"], priors)
        prior_in, week_in = scores_in_average(prior_slots, season)
        rows.append({
            "id": player["id"],
            "name": player["name"],
            "scores": {week: season.get(week) for week in SEASON_WEEKS},
            "priors": {slot: prior_slots.get(slot) for slot in PRIOR_SLOTS},
            "average": card["average"],
            "starting_average": card["starting_average"],
            "average_note": card["average_note"],
            "met": card["met"],
            "week_targets": card["week_targets"],
            "prior_in": prior_in,
            "week_in": week_in,
            "match_points": match_totals[player["id"]],
            "average_points": average_points,
            "points": match_totals[player["id"]] + average_points,
            "rounds": len(season),
        })
    rows.sort(key=lambda row: (
        -row["points"],
        row["average"] if row["average"] is not None else 1e9,
        row["name"].lower(),
    ))
    previous = None
    rank = 0
    for place, row in enumerate(rows, start=1):
        key = (round(row["points"], 4), None if row["average"] is None else round(row["average"], 4))
        if key != previous:
            rank = place
            previous = key
        row["rank"] = rank
    return rows


def format_points(points: float) -> str:
    if abs(points - round(points)) < 1e-9:
        return str(int(round(points)))
    return f"{points:.1f}"


def format_average(average: float | None) -> str:
    if average is None:
        return "—"
    return f"{average:.1f}"
