"""Multi-provider free sports and league catalog."""
from __future__ import annotations

import json
import os
import time
from urllib.request import Request, urlopen
from urllib.parse import urlencode

TIMEOUT = float(os.getenv("SPORTS_HTTP_TIMEOUT", "12"))
TTL = int(os.getenv("SPORTS_CATALOG_CACHE_TTL", "3600"))

TSDB_BASE = "https://www.thesportsdb.com/api/v1/json"
OLGD_BASE = "https://api.openligadb.de"

_cache = {}

SPORT_NAMES = {
    "fußball": "Soccer",
    "fussball": "Soccer",
    "eishockey": "Ice Hockey",
    "tischtennis": "Table Tennis",
    "frauenfußball": "Women's Soccer",
    "football": "Soccer",
}

def _canonical(name):
    name = str(name or "").strip()
    return SPORT_NAMES.get(name.casefold(), name)


def _request(url):
    req = Request(
        url,
        headers={"User-Agent": "SportsPulse/4.0", "Accept": "application/json"}
    )
    with urlopen(req, timeout=TIMEOUT) as response:
        return json.loads(response.read().decode("utf-8"))


def _fetch(path, params=None):
    key = os.getenv("THESPORTSDB_API_KEY", "123").strip()
    query = f"?{urlencode(params)}" if params else ""
    return _request(f"{TSDB_BASE}/{key}/{path}{query}")


def _fetch_openligadb(path):
    return _request(f"{OLGD_BASE}/{path}")


def _cached(name, loader):
    now = time.monotonic()
    previous = _cache.get(name)

    if previous and now - previous[0] < TTL:
        return previous[1], "cached"

    try:
        value = loader()
        _cache[name] = (now, value)
        return value, "fresh"
    except Exception:
        if previous:
            return previous[1], "stale"
        raise


def _provider_result(name, loader):
    try:
        data, cache_status = loader()
        return data, {
            "provider": name,
            "status": cache_status,
            "error": None,
        }
    except Exception as exc:
        return [], {
            "provider": name,
            "status": "unavailable",
            "error": type(exc).__name__,
        }


def get_sports():
    """Aggregate dynamically discovered sports from free providers."""

    tsdb_rows, tsdb_status = _provider_result(
        "TheSportsDB",
        lambda: _cached(
            "tsdb_sports",
            lambda: _fetch("all_sports.php").get("sports") or []
        )
    )

    olgd_rows, olgd_status = _provider_result(
        "OpenLigaDB",
        lambda: _cached(
            "olgd_sports",
            lambda: _fetch_openligadb("getavailablesports")
        )
    )

    sports = {}
    for row in tsdb_rows:
        name = _canonical(row.get("strSport"))
        if not name or name.casefold() == "test":
            continue

        sports.setdefault(name.casefold(), {
            "id": row.get("idSport"),
            "name": name,
            "format": row.get("strFormat"),
            "provider": ["TheSportsDB"],
        })

    for row in olgd_rows:
        original = row.get("sportName")
        name = _canonical(original)
        if not name or name.casefold() == "test":
            continue

        key = name.casefold()
        if key in sports:
            if "OpenLigaDB" not in sports[key]["provider"]:
                sports[key]["provider"].append("OpenLigaDB")
        else:
            sports[key] = {
                "id": f"openligadb-{row.get('sportId')}",
                "name": name,
                "provider_name": original,
                "format": None,
                "provider": ["OpenLigaDB"],
            }

    result = sorted(sports.values(), key=lambda x: x["name"].casefold())
    statuses = [tsdb_status, olgd_status]

    return {
        "sports": result,
        "count": len(result),
        "provider": "aggregated",
        "providers": statuses,
        "cached": all(x["status"] in ("cached", "stale") for x in statuses),
    }


def get_leagues(sport=None):
    """Aggregate leagues from TheSportsDB and OpenLigaDB."""

    def load_tsdb():
        if sport:
            payload = _fetch("search_all_leagues.php", {"s": sport})
            rows = []
            for key in ("countries", "countrys", "leagues"):
                value = payload.get(key)
                if isinstance(value, list):
                    rows = value
                    break
        else:
            rows = _fetch("all_leagues.php").get("leagues") or []

        flattened = []
        for item in rows:
            if isinstance(item, dict) and item.get("idLeague"):
                flattened.append(item)
            elif isinstance(item, dict):
                flattened.extend(
                    value for value in item.values()
                    if isinstance(value, dict) and value.get("idLeague")
                )
        return flattened

    tsdb_rows, tsdb_status = _provider_result(
        "TheSportsDB",
        lambda: _cached(
            f"tsdb_leagues:{(sport or 'all').casefold()}",
            load_tsdb
        )
    )

    olgd_rows, olgd_status = _provider_result(
        "OpenLigaDB",
        lambda: _cached(
            "olgd_leagues",
            lambda: _fetch_openligadb("getavailableleagues")
        )
    )

    leagues = {}
    wanted = _canonical(sport).casefold() if sport else None

    for row in tsdb_rows:
        name = row.get("strLeague")
        league_sport = _canonical(row.get("strSport"))
        league_id = row.get("idLeague")

        if not name or league_sport.casefold() == "test":
            continue
        if wanted and league_sport.casefold() != wanted:
            continue

        key = ("TheSportsDB", str(league_id or name))
        leagues[key] = {
            "id": league_id,
            "name": name,
            "sport": league_sport,
            "country": row.get("strCountry"),
            "season": row.get("strCurrentSeason"),
            "provider": "TheSportsDB",
        }

    for row in olgd_rows:
        name = row.get("leagueName")
        sport_data = row.get("sport") or {}
        original_sport = sport_data.get("sportName") or "Soccer"
        league_sport = _canonical(original_sport)

        if not name or league_sport.casefold() == "test":
            continue
        if wanted and league_sport.casefold() != wanted:
            continue

        league_id = row.get("leagueId")
        key = ("OpenLigaDB", str(league_id or name))

        leagues[key] = {
            "id": league_id,
            "name": name,
            "sport": league_sport,
            "country": None,
            "season": row.get("leagueSeason"),
            "shortcut": row.get("leagueShortcut"),
            "provider": "OpenLigaDB",
        }

    result = sorted(
        leagues.values(),
        key=lambda x: (x["sport"].casefold(), x["name"].casefold())
    )

    statuses = [tsdb_status, olgd_status]

    return {
        "leagues": result,
        "count": len(result),
        "provider": "aggregated",
        "providers": statuses,
        "cached": all(x["status"] in ("cached", "stale") for x in statuses),
    }


def clear_catalog_cache():
    _cache.clear()
