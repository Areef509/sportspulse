from datetime import date
import sports_data


def test_status_normalization_final_live_and_scheduled():
    assert sports_data._normalize_status("FT") == ("Final", True, "post")
    assert sports_data._normalize_status("NS") == ("Scheduled", False, "pre")
    assert sports_data._normalize_status("1H") == ("In progress", False, "in")


def test_nba_fallback_never_returns_american_football(monkeypatch):
    monkeypatch.setattr(sports_data, "_espn_events", lambda *args: (_ for _ in ()).throw(RuntimeError("ESPN unavailable")))
    captured = {}
    def fake_tsd(day, sport=None):
        captured["sport"] = sport
        return [
            {"event": "Celtics vs Knicks", "sport": "Basketball", "league": "NBA", "date": day.isoformat()},
            {"event": "Seahawks vs Rams", "sport": "American Football", "league": "NFL", "date": day.isoformat()},
        ]
    monkeypatch.setattr(sports_data, "_thesportsdb_events", fake_tsd)
    result = sports_data.fetch_events("NBA games on 2026-12-26", limit=10)
    assert captured["sport"] == "Basketball"
    assert [e["event"] for e in result["events"]] == ["Celtics vs Knicks"]
    assert result["sport_filter"] == "Basketball"


def test_premier_league_fallback_never_returns_nfl(monkeypatch):
    monkeypatch.setattr(sports_data, "_espn_events", lambda *args: (_ for _ in ()).throw(RuntimeError("ESPN unavailable")))
    def fake_tsd(day, sport=None):
        return [
            {"event": "Arsenal vs Chelsea", "sport": "Soccer", "league": "English Premier League", "date": day.isoformat()},
            {"event": "Jets vs Patriots", "sport": "American Football", "league": "NFL", "date": day.isoformat()},
        ]
    monkeypatch.setattr(sports_data, "_thesportsdb_events", fake_tsd)
    result = sports_data.fetch_events("Premier League 2026-12-26", limit=10)
    assert [e["event"] for e in result["events"]] == ["Arsenal vs Chelsea"]


def test_explicit_sport_filter_is_applied(monkeypatch):
    monkeypatch.setattr(sports_data, "_espn_events", lambda alias, start, end: [])

    monkeypatch.setattr(sports_data, "_thesportsdb_events", lambda day, sport=None: [
        {"event": "Cricket match", "sport": "Cricket", "league": "Big Bash", "date": day.isoformat()},
        {"event": "Football match", "sport": "Soccer", "league": "Premier League", "date": day.isoformat()},
    ])

    result = sports_data.fetch_events("Cricket 2026-12-26", sport="Cricket", limit=10)

    assert [e["event"] for e in result["events"]] == ["Cricket match"]


def test_completed_status_from_thesportsdb(monkeypatch):
    monkeypatch.setattr(sports_data, "_get_json", lambda url: {"events": [{
        "strEvent": "Finished game", "strSport": "American Football", "strLeague": "NFL",
        "dateEvent": "2026-12-26", "strStatus": "FT", "intHomeScore": "20", "intAwayScore": "13"
    }]})
    sports_data._CACHE.clear()
    result = sports_data._thesportsdb_events(date(2026, 12, 26), "American Football")
    assert result[0]["status"] == "Final"
    assert result[0]["completed"] is True
