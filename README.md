# SportsPulse 2.0: Universal Sports Intelligence + NBA Data Engineering
PostgreSQL + PySpark + FastAPI + Groq AI. The existing NBA warehouse covers two historical regular seasons (2025 = 2024-25, 2026 = 2025-26). The upgraded assistant adds multi-sport knowledge, event-provider retrieval and optional sourced web research.

```mermaid
flowchart LR
  A[CSV archives 2024-25] --> B[(Bronze text tables)]
  P[Parquet 2025-26] --> B
  B --> S[(Silver: games, players, teams, events, shots, possessions, stints)]
  S --> G[(Gold views)]
  S --> Q[(quality_results)]
  G --> API[FastAPI] --> D[Dashboard]
  A --> K[PySpark] --> O[Parquet by season]
  P --> K
```


## Universal sports assistant (2.0)
- **Sports knowledge:** conversational explanations across cricket, football, basketball, tennis, Olympic disciplines, motorsports and other indoor/outdoor sports.
- **Past/current/upcoming events:** ESPN public scoreboard adapter for a curated league catalog and TheSportsDB date-schedule adapter for broader sport/date lookups.
- **Current research:** optional Tavily web search (`TAVILY_API_KEY`) for sourced news and time-sensitive sports research.
- **Existing NBA SQL analytics:** preserved as a separate route; non-NBA questions are never sent to the NBA database.
- **API:** `GET /api/sports/events?q=tomorrow%20cricket&sport=Cricket`; AI endpoint remains `POST /api/assistant`.

### Configure providers
Copy `.env.example` to `.env` and set `GROQ_API_KEY`. `THESPORTSDB_API_KEY` can use the documented demo key for basic testing, but a personal key is preferable. Set `TAVILY_API_KEY` to enable current-news and broader web research. Without Tavily, the assistant still answers general sports knowledge and event-provider lookups, but clearly discloses when current research could not be verified.

### Provider limitations
ESPN scoreboard endpoints used here are public, undocumented interfaces and may change. TheSportsDB has plan-specific coverage and request limits. No provider guarantees every national, amateur, Olympic, esports or regional competition. Empty results mean the provider returned no matching records, not that no event exists. For dependable production coverage, add licensed providers per sport/territory and monitor freshness, quotas and data rights.

## Data and attribution
| Files | Source | Rows | Games |
|---|---|---|---|
| nbastats_2024 / shotdetail_2024 | github.com/shufinskiy/nba_data (Apache-2.0 repo) | 574,360 / 219,527 | 1,230 |
| pbp / possessions / lineup_stats _regular_2026 | github.com/ramirobentes/nba_data releases (no licence stated in its README) | 622,187 / 247,585 / 79,202 | 1,230 |

Both derive from NBA feeds; check NBA terms before publishing data. Not affiliated with the NBA.

## Schema
games(game_id PK, season, date, home, away, scores); players; teams; game_events(game_id, event_num); shots(game_id, event_num, player, team, value, made); possessions(game_id, team, period, poss_num); lineup_stints(game_id, team, period, stint); ingestion_jobs; pipeline_runs; quality_results.

## Setup and run (Python 3.12, Java for Spark)
Copy the three 2026 Parquet files into `data/raw/` (keep your originals). PowerShell:

    python -m venv .venv; .venv\Scripts\Activate.ps1
    pip install -r requirements.txt
    createdb -U postgres sportspulse
    $env:DATABASE_URL="postgresql://postgres:YOUR_PASSWORD@localhost:5432/sportspulse"
    python pipeline.py
    python report.py          # writes validation_report.json
    python -m pytest tests    # uses the database in DATABASE_URL
    python -m uvicorn api:app # http://127.0.0.1:8000  (API docs at /docs)
    python spark_job.py

Without DATABASE_URL an embedded PostgreSQL (pgserver) is used. Writing Parquet with Spark on native Windows needs Hadoop winutils (HADOOP_HOME); WSL2 avoids that.

## Behaviour
- Silver/Gold run in one transaction; failures roll back and are logged in pipeline_runs.
- 2025-26 files are skipped when their SHA-256 was already loaded; a changed file reloads the season. 2024-25 bronze is reloaded on each run.

## Validation (Linux run, not yet run on Windows)
- 3 tests pass: per-season counts, rerun idempotency, error-level checks, API responses.
- 2024-25 shot and event fingerprints identical before and after the change.
- Spark: 2025 24,835 player-games, 238,436 FG points; 2026 25,339 and 239,171.

## Known discrepancies (source left unchanged, reported as warnings)
- Possession points differ from final score in 251 team-games. 233 of them had a made technical free throw, and in 177 the gap equals that count. Likely, not proven, cause: technical FTs not attributed to a possession. The rest is unexplained.
- Lineup points differ in 1 team-game (0022500029).
- 2024-25 play-by-play has 2 duplicate keys, dropped in Silver.

## Limits
Player points are field goals only. Season comparison needs 40+ games in both seasons. Possession and lineup analytics exist for 2026 only. Dashboard is plain HTML/JS, not React.

## Screenshots
![Overview](docs/overview_overview.png) ![Players](docs/player_analytics.png) ![Teams](docs/team_analytics.png)
![Explorer](docs/data_explorer.png) ![Quality](docs/data_quality.png) ![Pipeline](docs/pipeline_monitoring.png)
