from datetime import date
from sports_data import infer_dates, SPORT_ALIASES, LEAGUES


def test_sports_catalog_covers_multiple_categories():
    assert "cricket" in SPORT_ALIASES
    assert "tennis" in SPORT_ALIASES
    assert "olympics" in SPORT_ALIASES
    assert "formula 1" in LEAGUES
    assert "premier league" in LEAGUES


def test_relative_event_dates():
    today = date(2026, 12, 26)
    assert infer_dates("matches tomorrow", today) == (date(2026, 12, 27), date(2026, 12, 27), "tomorrow")
    assert infer_dates("results yesterday", today) == (date(2026, 12, 25), date(2026, 12, 25), "yesterday")


def test_next_week_range():
    start, end, label = infer_dates("upcoming matches next week", date(2026, 12, 26))
    assert start == date(2026, 12, 26)
    assert end == date(2027, 1, 2)
    assert label == "the next 7 days"


def test_upcoming_defaults_to_seven_day_window():
    start, end, label = infer_dates("show upcoming fixtures", date(2026, 12, 26))
    assert (end - start).days == 7
    assert label == "the next 7 days"


def test_espn_event_normalization():
    from sports_data import _event_from_espn
    event = _event_from_espn({
        "name": "Boston Celtics at New York Knicks",
        "date": "2026-12-26T23:00Z",
        "status": {"type": {"description": "Final", "state": "post", "completed": True}},
        "competitions": [{"competitors": [
            {"team": {"displayName": "Boston Celtics", "abbreviation": "BOS"}, "score": "110", "homeAway": "away"},
            {"team": {"displayName": "New York Knicks", "abbreviation": "NYK"}, "score": "104", "homeAway": "home"}
        ]}]
    }, "NBA", "Basketball")
    assert event["status"] == "Final"
    assert event["competitors"][0]["score"] == "110"
