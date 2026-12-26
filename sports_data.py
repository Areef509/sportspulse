"""Multi-sport event retrieval with strict sport/league filtering.

ESPN is preferred for supported leagues. TheSportsDB is used as a fallback
for broader sport coverage. Results are never silently mixed across sports.
"""
from __future__ import annotations

import json
import logging
import os
import re
import time
from datetime import date, datetime, timedelta
from urllib.error import HTTPError
from urllib.parse import urlencode
from urllib.request import Request, urlopen

log = logging.getLogger(__name__)
TIMEOUT = float(os.getenv("SPORTS_HTTP_TIMEOUT", "12"))
USER_AGENT = "SportsPulse/2.1 (+multi-sport event discovery)"
_CACHE: dict[tuple[str, str], tuple[float, list[dict]]] = {}
CACHE_TTL = int(os.getenv("SPORTS_CACHE_TTL", "60"))

# alias: (ESPN sport, ESPN league, normalized sport, display league)
LEAGUES = {
    "nba": ("basketball", "nba", "Basketball", "NBA"),
    "wnba": ("basketball", "wnba", "Basketball", "WNBA"),
    "ncaa basketball": ("basketball", "mens-college-basketball", "Basketball", "NCAA Basketball"),
    "nfl": ("football", "nfl", "American Football", "NFL"),
    "college football": ("football", "college-football", "American Football", "NCAA Football"),
    "mlb": ("baseball", "mlb", "Baseball", "MLB"),
    "nhl": ("hockey", "nhl", "Ice Hockey", "NHL"),
    "premier league": ("soccer", "eng.1", "Soccer", "English Premier League"),
    "epl": ("soccer", "eng.1", "Soccer", "English Premier League"),
    "la liga": ("soccer", "esp.1", "Soccer", "La Liga"),
    "bundesliga": ("soccer", "ger.1", "Soccer", "Bundesliga"),
    "serie a": ("soccer", "ita.1", "Soccer", "Serie A"),
    "ligue 1": ("soccer", "fra.1", "Soccer", "Ligue 1"),
    "champions league": ("soccer", "uefa.champions", "Soccer", "UEFA Champions League"),
    "mls": ("soccer", "usa.1", "Soccer", "MLS"),
    "international soccer": ("soccer", "fifa.world", "Soccer", "International Football"),
    "cricket": ("cricket", "icc", "Cricket", "International Cricket"),
    "formula 1": ("racing", "f1", "Motorsports", "Formula 1"),
    "f1": ("racing", "f1", "Motorsports", "Formula 1"),
}

SPORT_ALIASES = {
    "american football": "American Football", "nfl": "American Football",
    "college football": "American Football", "football": "Soccer", "soccer": "Soccer",
    "premier league": "Soccer", "epl": "Soccer", "la liga": "Soccer",
    "bundesliga": "Soccer", "serie a": "Soccer", "ligue 1": "Soccer",
    "champions league": "Soccer", "cricket": "Cricket", "nba": "Basketball",
    "wnba": "Basketball", "basketball": "Basketball", "ncaa basketball": "Basketball",
    "tennis": "Tennis", "badminton": "Badminton", "hockey": "Hockey",
    "field hockey": "Field Hockey", "ice hockey": "Ice Hockey", "nhl": "Ice Hockey",
    "baseball": "Baseball", "mlb": "Baseball", "rugby": "Rugby", "volleyball": "Volleyball",
    "golf": "Golf", "athletics": "Athletics", "track": "Athletics", "swimming": "Swimming",
    "boxing": "Boxing", "wrestling": "Wrestling", "gymnastics": "Gymnastics",
    "cycling": "Cycling", "motorsport": "Motorsport", "formula 1": "Motorsport", "f1": "Motorsport",
    "mma": "MMA", "table tennis": "Table Tennis", "olympics": "Olympics",
    "esports": "Esports", "lacrosse": "Lacrosse", "handball": "Handball", "kabaddi": "Kabaddi",
}


def _contains_phrase(text: str, phrase: str) -> bool:
    return re.search(r"(?<![a-z0-9])" + re.escape(phrase.lower()) + r"(?![a-z0-9])", text.lower()) is not None


def _get_json(url: str) -> dict:
    req = Request(url, headers={"User-Agent": USER_AGENT, "Accept": "application/json"})
    with urlopen(req, timeout=TIMEOUT) as response:
        if response.status != 200:
            raise RuntimeError(f"Sports provider returned HTTP {response.status}")
        return json.loads(response.read().decode("utf-8"))


def infer_dates(question: str, today: date | None = None) -> tuple[date, date, str]:
    today = today or datetime.now().astimezone().date()
    q = question.lower()

    # Explicit date range first.
    match = re.search(
        r"\b(20\d{2}-\d{2}-\d{2})\s*(?:to|through|until|[-–—])\s*(20\d{2}-\d{2}-\d{2})\b",
        q,
    )
    if match:
        start_date = date.fromisoformat(match.group(1))
        end_date = date.fromisoformat(match.group(2))
        if end_date < start_date:
            raise ValueError("End date cannot be earlier than start date.")
        return start_date, end_date, f"{start_date} to {end_date}"

    # Explicit single date.
    match = re.search(r"\b(20\d{2}-\d{2}-\d{2})\b", q)
    if match:
        d = date.fromisoformat(match.group(1))
        return d, d, d.isoformat()

    if "yesterday" in q:
        d = today - timedelta(days=1)
        return d, d, "yesterday"
    if "tomorrow" in q:
        d = today + timedelta(days=1)
        return d, d, "tomorrow"
    if any(x in q for x in ("last week", "past week")):
        return today - timedelta(days=7), today, "the past 7 days"
    if any(x in q for x in ("past results", "recent results", "last matches")):
        return today - timedelta(days=7), today, "the past 7 days"
    if "this week" in q:
        return today, today + timedelta(days=6-today.weekday()), "the rest of this week"
    if any(x in q for x in ("next week", "coming week", "upcoming", "next match", "next game", "fixtures")):
        return today, today + timedelta(days=7), "the next 7 days"
    return today, today, "today"
def _normalize_status(raw: str | None) -> tuple[str, bool | None, str]:
    value = (raw or "").strip().upper()
    if value in {"FT", "AET", "PEN", "FINAL", "FINISHED", "POST", "COMPLETED"}:
        return "Final", True, "post"
    if value in {"NS", "SCHEDULED", "NOT STARTED", "TBD", ""}:
        return "Scheduled", False, "pre"
    if value in {"LIVE", "IN PLAY", "IN_PROGRESS", "1H", "2H", "HT", "ET", "P", "Q1", "Q2", "Q3", "Q4", "OT"}:
        return "In progress", False, "in"
    return raw or "Status unavailable", None, "unknown"


def _event_from_espn(event: dict, league_name: str, sport_name: str) -> dict:
    competitions = event.get("competitions") or []
    competition = competitions[0] if competitions else {}
    teams = []
    for item in competition.get("competitors") or []:
        team = item.get("team") or {}
        teams.append({"name": team.get("displayName") or team.get("name") or "Unknown",
                      "abbreviation": team.get("abbreviation"), "score": item.get("score"),
                      "home_away": item.get("homeAway"), "winner": item.get("winner")})
    status_obj = ((event.get("status") or {}).get("type") or {})
    status, completed, state = _normalize_status(status_obj.get("name") or status_obj.get("description"))
    if status_obj.get("completed") is True:
        completed, state, status = True, "post", "Final"
    elif status_obj.get("state") == "in":
        completed, state, status = False, "in", "In progress"
    venue = competition.get("venue") or {}
    links = event.get("links") or []
    return {"event": event.get("name") or event.get("shortName") or "Event", "sport": sport_name,
            "league": league_name, "date": event.get("date"), "status": status, "state": state,
            "completed": completed, "competitors": teams, "venue": venue.get("fullName"),
            "city": (venue.get("address") or {}).get("city"), "provider": "ESPN public scoreboard",
            "source_url": links[0].get("href") if links else None}


def _espn_cricket_events(start: date, end: date) -> list[dict]:
    """Fetch Cricket fixtures from ESPN's cricket-specific header endpoint."""
    dates = start.strftime("%Y%m%d")
    if end != start:
        dates += "-" + end.strftime("%Y%m%d")

    params = {
        "sport": "cricket",
        "region": "in",
        "tz": "Asia/Calcutta",
    }
    url = (
        "https://site.api.espn.com/apis/personalized/v2/"
        f"scoreboard/header?{urlencode(params)}"
    )
    payload = _get_json(url)

    events = []
    for sport_block in payload.get("sports", []):
        for league_block in sport_block.get("leagues", []):
            league_name = league_block.get("name") or "Cricket"

            for event in league_block.get("events", []):
                raw_date = event.get("date")
                if not raw_date:
                    continue

                try:
                    event_date = datetime.fromisoformat(
                        str(raw_date).replace("Z", "+00:00")
                    ).date()
                except (TypeError, ValueError):
                    continue

                if not start <= event_date <= end:
                    continue

                competitors = []
                for item in event.get("competitors") or []:
                    competitors.append({
                        "name": item.get("displayName") or item.get("name") or "Unknown",
                        "abbreviation": item.get("abbreviation"),
                        "score": item.get("score"),
                        "home_away": item.get("homeAway"),
                        "winner": item.get("winner"),
                    })

                full_status = event.get("fullStatus") or {}
                status_type = full_status.get("type") or {}
                state = status_type.get("state") or event.get("status") or "unknown"
                status = (
                    status_type.get("detail")
                    or status_type.get("description")
                    or event.get("summary")
                    or str(state).title()
                )
                completed = state == "post"
                if completed:
                    status = "Final"
                elif state == "in":
                    status = "In progress"
                elif state == "pre":
                    status = "Scheduled"

                links = event.get("links") or []
                source_url = event.get("link")
                if not source_url:
                    for link in links:
                        if "summary" in (link.get("rel") or []):
                            source_url = link.get("href")
                            break
                if not source_url and links:
                    source_url = links[0].get("href")

                events.append({
                    "event": event.get("name") or event.get("shortName") or "Cricket match",
                    "sport": "Cricket",
                    "league": league_name,
                    "date": raw_date,
                    "status": status,
                    "state": state,
                    "completed": completed,
                    "competitors": competitors,
                    "venue": event.get("location"),
                    "city": None,
                    "provider": "ESPN public scoreboard",
                    "source_url": source_url,
                })

    return events


def _espn_events(alias: str, start: date, end: date) -> list[dict]:
    if alias == "cricket":
        return _espn_cricket_events(start, end)

    sport, league, sport_name, league_name = LEAGUES[alias]
    events = []
    current = start

    # ESPN's site scoreboard rejects date ranges; request one day at a time.
    while current <= end:
        params = urlencode({
            "dates": current.strftime("%Y%m%d"),
            "limit": 100,
        })
        url = (
            f"https://site.api.espn.com/apis/site/v2/"
            f"sports/{sport}/{league}/scoreboard?{params}"
        )
        payload = _get_json(url)

        for event in payload.get("events", []):
            events.append(
                _event_from_espn(event, league_name, sport_name)
            )

        current += timedelta(days=1)

    return events
def _thesportsdb_events(day: date, sport: str | None = None) -> list[dict]:
    cache_key = (day.isoformat(), (sport or "").casefold())
    cached = _CACHE.get(cache_key)
    if cached and time.monotonic() - cached[0] < CACHE_TTL:
        return cached[1]
    key = os.getenv("THESPORTSDB_API_KEY", "123").strip()
    params = {"d": day.isoformat()}
    if sport:
        params["s"] = sport
    url = f"https://www.thesportsdb.com/api/v1/json/{key}/eventsday.php?{urlencode(params)}"
    try:
        payload = _get_json(url)
    except HTTPError as exc:
        if exc.code == 429:
            raise RuntimeError("TheSportsDB rate limit reached (HTTP 429); retry later") from exc
        raise
    events = []
    for e in payload.get("events") or []:
        status, completed, state = _normalize_status(e.get("strStatus"))
        if e.get("strStatus") in (None, "") and (e.get("intHomeScore") is not None or e.get("intAwayScore") is not None):
            # Scores alone do not prove a match is complete; preserve unknown status.
            status, completed, state = "Status unavailable", None, "unknown"
        events.append({"event": e.get("strEvent") or "Event", "sport": e.get("strSport") or "Unknown",
                       "league": e.get("strLeague") or "Unknown", "date": e.get("dateEvent") or e.get("strTimestamp"),
                       "status": status, "state": state, "completed": completed,
                       "competitors": [{"name": e.get("strHomeTeam"), "score": e.get("intHomeScore"), "home_away": "home"},
                                       {"name": e.get("strAwayTeam"), "score": e.get("intAwayScore"), "home_away": "away"}],
                       "venue": e.get("strVenue"), "city": e.get("strCity"), "provider": "TheSportsDB",
                       "source_url": e.get("strWebsite") or e.get("strEventAlternate")})
    _CACHE[cache_key] = (time.monotonic(), events)
    return events


def _sport_matches(event_sport: str, requested_sport: str | None) -> bool:
    if not requested_sport:
        return True
    wanted = requested_sport.casefold()
    actual = (event_sport or "").casefold()
    if wanted == actual:
        return True
    aliases = {
        "soccer": {"soccer", "football"}, "football": {"soccer", "football"},
        "basketball": {"basketball"}, "american football": {"american football", "football"},
        "ice hockey": {"ice hockey", "hockey"}, "hockey": {"hockey", "ice hockey", "field hockey"},
        "motorsport": {"motorsport", "motorsports", "racing"},
    }
    return actual in aliases.get(wanted, {wanted})


def _league_matches(event_league: str, alias: str | None) -> bool:
    if not alias:
        return True
    expected = LEAGUES[alias][3].casefold()
    actual = (event_league or "").casefold()
    # Common provider naming variations.
    if alias in {"premier league", "epl"}:
        return "premier league" in actual
    if alias == "cricket":
        return "cricket" in actual or "test championship" in actual or "big bash" in actual or "super smash" in actual
    return expected in actual or actual in expected


def _infer_requested_sport(question: str, explicit_sport: str | None, alias: str | None) -> str | None:
    if alias:
        return LEAGUES[alias][2]
    if explicit_sport:
        return SPORT_ALIASES.get(explicit_sport.strip().lower(), explicit_sport.strip())
    q = question.lower()
    # Longest phrases first avoids matching generic 'football' inside 'American football'.
    for phrase, normalized in sorted(SPORT_ALIASES.items(), key=lambda item: len(item[0]), reverse=True):
        if _contains_phrase(q, phrase):
            return normalized
    return None


def _resolve_dynamic_sport(question: str, requested_sport: str | None) -> str | None:
    """Resolve sports absent from local aliases using the live provider catalog."""
    try:
        from sports_catalog import get_sports
        names = [item.get("name") for item in get_sports().get("sports", []) if item.get("name")]
        if requested_sport:
            wanted = requested_sport.casefold().strip()
            for name in names:
                if name.casefold() == wanted:
                    return name
            matches = [name for name in names if wanted in name.casefold() or name.casefold() in wanted]
            if len(matches) == 1:
                return matches[0]
        matches = [name for name in names if _contains_phrase(question, name)]
        return max(matches, key=len) if matches else requested_sport
    except Exception as exc:
        log.debug("Dynamic sport catalog unavailable: %s", exc)
        return requested_sport




def _openligadb_events(start: date, end: date, requested_sport: str | None,
                       alias: str | None = None) -> tuple[list[dict], list[str]]:
    """Fetch date-filtered fixtures from OpenLigaDB using its latest league seasons."""
    from urllib.parse import quote
    import sports_catalog

    events: list[dict] = []
    errors: list[str] = []
    events: list[dict] = []
    consecutive_errors = 0

    if not requested_sport:
        return events, errors

    try:
        catalog = sports_catalog.get_leagues(sport=requested_sport)
        leagues = catalog.get("leagues", [])

        # Keep only OpenLigaDB leagues with usable identifiers.
        candidates = [
            row for row in leagues
            if row.get("provider") == "OpenLigaDB"
            and row.get("shortcut")
            and row.get("season") is not None
            and _sport_matches(row.get("sport", ""), requested_sport)
        ]

        # For a named competition, do not mix unrelated leagues.
        if alias:
            candidates = [
                row for row in candidates
                if _league_matches(row.get("name", ""), alias)
            ]

        # Keep the newest season for each competition shortcut.
        latest = {}
        for row in candidates:
            shortcut = str(row["shortcut"]).strip()
            try:
                season = int(row["season"])
            except (TypeError, ValueError):
                continue

            if not shortcut:
                continue

            previous = latest.get(shortcut)
            if previous is None or season > int(previous["season"]):
                latest[shortcut] = row

        # Bound provider requests to avoid excessive latency.
        selected = sorted(
            latest.values(),
            key=lambda row: (str(row.get("name", "")).casefold(),
                             -int(row["season"]))
        )[:12]

        for league in selected:
            shortcut = quote(str(league["shortcut"]), safe="")
            season = quote(str(league["season"]), safe="")
            url = f"https://api.openligadb.de/getmatchdata/{shortcut}/{season}"

            try:
                req = Request(
                    url,
                    headers={
                        "User-Agent": USER_AGENT,
                        "Accept": "application/json",
                    },
                )
                with urlopen(req, timeout=TIMEOUT) as response:
                    matches = json.loads(response.read().decode("utf-8"))

                if not isinstance(matches, list):
                    continue

                for match in matches:
                    raw_date = (
                        match.get("matchDateTimeUTC")
                        or match.get("matchDateTime")
                    )
                    if not raw_date:
                        continue

                    try:
                        match_dt = datetime.fromisoformat(
                            str(raw_date).replace("Z", "+00:00")
                        )
                        match_day = match_dt.date()
                    except (TypeError, ValueError):
                        continue

                    if not start <= match_day <= end:
                        continue

                    team1 = match.get("team1") or {}
                    team2 = match.get("team2") or {}
                    home = team1.get("teamName") or team1.get("shortName")
                    away = team2.get("teamName") or team2.get("shortName")

                    if not home or not away:
                        continue

                    results = match.get("matchResults") or []
                    result = max(
                        results,
                        key=lambda item: item.get("resultOrderID", 0)
                        if isinstance(item, dict) else 0,
                        default={},
                    )
                    score1 = result.get("pointsTeam1")
                    score2 = result.get("pointsTeam2")

                    finished = bool(match.get("matchIsFinished"))
                    status = "Final" if finished else "Scheduled"

                    events.append({
                        "event": f"{home} vs {away}",
                        "date": match_day.isoformat(),
                        "time": match_dt.isoformat(),
                        "sport": requested_sport,
                        "league": league.get("name"),
                        "status": status,
                        "completed": finished,
                        "home_team": home,
                        "away_team": away,
                        "home_score": score1,
                        "away_score": score2,
                        "provider": "OpenLigaDB",
                        "event_id": match.get("matchID"),
                    })

            except Exception as exc:
                errors.append(
                    f"OpenLigaDB {league.get('name')}: {type(exc).__name__}"
                )
                log.warning(
                    "OpenLigaDB lookup failed for %s: %s",
                    league.get("name"), exc
                )

    except Exception as exc:
        errors.append(f"OpenLigaDB catalog: {type(exc).__name__}")
        log.warning("OpenLigaDB catalog lookup failed: %s", exc)

    return events, errors



def _handballapi_events(start: date, end: date) -> tuple[list[dict], list[str]]:
    """Fetch upcoming Handball fixtures from HandballAPI using a free API key."""
    api_key = os.getenv("HANDBALL_API_KEY", "").strip()
    if not api_key:
        return [], ["HandballAPI skipped: HANDBALL_API_KEY is not configured"]

    days = min(max((end - date.today()).days, 1), 14)
    url = "https://api.handballapi.com/v1/fixtures?" + urlencode({
        "days": days, "status": "scheduled", "per_page": 200
    })
    req = Request(url, headers={
        "Authorization": f"Bearer {api_key}",
        "Accept": "application/json",
        "User-Agent": USER_AGENT,
    })

    try:
        with urlopen(req, timeout=TIMEOUT) as response:
            payload = json.loads(response.read().decode("utf-8"))

        events = []
        for row in payload.get("data", []):
            raw_date = row.get("date_utc") or row.get("kickoff_local")
            if not raw_date:
                continue

            dt = datetime.fromisoformat(str(raw_date).replace("Z", "+00:00"))
            if not start <= dt.date() <= end:
                continue

            home, away = row.get("home") or {}, row.get("away") or {}
            if not home.get("name") or not away.get("name"):
                continue

            status = str(row.get("status", "scheduled")).lower()
            events.append({
                "event": f"{home['name']} vs {away['name']}",
                "date": dt.date().isoformat(),
                "time": dt.isoformat(),
                "sport": "Handball",
                "league": (row.get("competition") or {}).get("name", "Handball"),
                "status": status.title(),
                "completed": False,
                "home_team": home["name"],
                "away_team": away["name"],
                "home_score": home.get("goals"),
                "away_score": away.get("goals"),
                "provider": "HandballAPI",
                "event_id": row.get("id"),
            })

        return events, []
    except Exception as exc:
        log.warning("HandballAPI fixture lookup failed: %s", exc)
        return [], [f"HandballAPI: {type(exc).__name__}"]


def fetch_events(question: str, sport: str | None = None, limit: int = 30) -> dict:
    start, end, label = infer_dates(question)
    q = question.lower()
    alias = next((a for a in sorted(LEAGUES, key=len, reverse=True) if _contains_phrase(q, a)), None)
    requested_sport = _infer_requested_sport(question, sport, alias)
    # Catalog lookup expands support beyond the built-in common-name hints.
    if not alias:
        requested_sport = _resolve_dynamic_sport(question, requested_sport)
    errors: list[str] = []
    events: list[dict] = []
    consecutive_errors = 0

        # Prefer ESPN for its curated supported competitions.
    if alias:
        try:
            espn_events = _espn_events(alias, start, end)
            espn_events = [
                e for e in espn_events
                if _sport_matches(e.get("sport", ""), requested_sport)
            ]

            if espn_events:
                return {
                    "events": espn_events[:limit],
                    "provider": "ESPN public scoreboard",
                    "time_window": label,
                    "sport_filter": requested_sport,
                    "errors": [],
                    "coverage_note": "ESPN schedule coverage varies by league and region.",
                }

            log.info("ESPN returned no matching events for %s; trying fallback providers.", alias)

        except Exception as exc:
            errors.append(f"ESPN {alias}: {type(exc).__name__}")
            log.warning("ESPN lookup failed for %s: %s", alias, exc)
    # Aggregate ESPN basketball leagues for generic Basketball queries.
    if not alias and requested_sport and requested_sport.casefold() == "basketball":
        basketball_events = []
        seen_basketball = set()

        for basketball_alias in ("nba", "wnba", "ncaa basketball"):
            try:
                league_events = _espn_events(basketball_alias, start, end)

                for event in league_events:
                    if not _sport_matches(event.get("sport", ""), "Basketball"):
                        continue

                    key = (
                        str(event.get("event", "")).casefold(),
                        str(event.get("date", "")),
                        str(event.get("league", "")).casefold(),
                    )
                    if key not in seen_basketball:
                        seen_basketball.add(key)
                        basketball_events.append(event)

            except Exception as exc:
                errors.append(
                    f"ESPN {basketball_alias}: {type(exc).__name__}"
                )
                log.warning(
                    "ESPN basketball lookup failed for %s: %s",
                    basketball_alias,
                    exc,
                )

        if basketball_events:
            basketball_events.sort(
                key=lambda event: str(event.get("date", ""))
            )
            return {
                "events": basketball_events[:limit],
                "provider": "ESPN public scoreboard (NBA, WNBA, NCAA)",
                "time_window": label,
                "sport_filter": "Basketball",
                "errors": errors,
                "coverage_note": (
                    "Combined ESPN schedules for NBA, WNBA and NCAA Basketball. "
                    "League and seasonal coverage varies."
                ),
            }

    # Avoid broad all-sports fallback when a specific sport was requested.
    day_count = min((end - start).days, 7)
    for offset in range(day_count + 1):
        day = start + timedelta(days=offset)
        try:
            batch = _thesportsdb_events(day, requested_sport)
            batch = [e for e in batch if _sport_matches(e.get("sport", ""), requested_sport)]
            if alias:
                batch = [e for e in batch if _league_matches(e.get("league", ""), alias)]
            events.extend(batch)
            consecutive_errors = 0
        except Exception as exc:
            errors.append(f"{day.isoformat()}: {str(exc) if "rate limit" in str(exc).lower() else type(exc).__name__}")
            consecutive_errors += 1
            # Stop promptly on rate limits/forbidden responses or repeated provider failures.
            if "rate limit" in str(exc).lower() or (isinstance(exc, HTTPError) and exc.code in {403, 429}) or consecutive_errors >= 2:
                break

    unique, seen = [], set()
    for event in events:
        key = (event.get("event"), event.get("date"), event.get("league"))
        if key not in seen:
            seen.add(key); unique.append(event)
    # Dedicated Handball provider before the historical OpenLigaDB fallback.
    if not unique and requested_sport and requested_sport.casefold() == "handball":
        handball_events, handball_errors = _handballapi_events(start, end)
        errors.extend(handball_errors)
        if handball_events:
            return {
                "events": handball_events[:limit],
                "provider": "HandballAPI",
                "time_window": label,
                "sport_filter": requested_sport,
                "errors": errors,
                "coverage_note": "HandballAPI upcoming fixtures; free-key coverage and request limits apply.",
            }

    # OpenLigaDB is the final fallback; preserve matching TheSportsDB results.
    if not unique:
        # OpenLigaDB provides free fixtures for supported leagues and sports.
        try:
            olgd_events, olgd_errors = _openligadb_events(
                start, end, requested_sport, alias
            )
            errors.extend(olgd_errors)
            if olgd_events:
                unique, seen = [], set()
                for event in olgd_events:
                    key = (event.get("event"), event.get("date"), event.get("league"))
                    if key not in seen:
                        seen.add(key)
                        unique.append(event)

                return {
                    "events": unique[:limit],
                    "provider": "OpenLigaDB",
                    "time_window": label,
                    "sport_filter": requested_sport,
                    "errors": errors,
                    "coverage_note": (
                        "OpenLigaDB fixtures are available only for its listed "
                        "competitions and seasons."
                    ),
                }
        except Exception as exc:
            errors.append(f"OpenLigaDB: {type(exc).__name__}")
            log.warning("OpenLigaDB event lookup failed: %s", exc)


        for event in olgd_events if "olgd_events" in locals() else []:
            key = (event.get("event"), event.get("date"), event.get("league"))
            if key not in seen:
                seen.add(key)
                unique.append(event)

    return {"events": unique[:limit], "provider": "TheSportsDB" if unique else "No matching provider events",
            "time_window": label, "sport_filter": requested_sport or "All sports", "errors": errors,
            "coverage_note": "Results are strictly filtered to the requested sport/league. Provider coverage and rate limits apply; no matching results do not prove that no event exists."}
