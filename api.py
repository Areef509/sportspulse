import logging
import re
from pathlib import Path
from threading import Lock
from typing import Literal

from fastapi import FastAPI, HTTPException
from fastapi.responses import FileResponse
from pydantic import BaseModel, Field

import queries


logger = logging.getLogger("uvicorn.error")

BASE_DIR = Path(__file__).resolve().parent

app = FastAPI(
    title="SportsPulse",
    description="Universal multi-sport intelligence platform with dynamically discovered sports and competitions",
    version="3.0.0",
)

CHAT_SESSIONS = {}
CHAT_LOCK = Lock()
MAX_SESSIONS = 500
MAX_HISTORY_MESSAGES = 12


class AssistantRequest(BaseModel):
    question: str = Field(min_length=2, max_length=1000)
    season: Literal[2025, 2026] = 2026
    session_id: str = Field(min_length=16, max_length=64)


@app.get("/")
def home():
    dashboard_path = BASE_DIR / "dashboard.html"

    if not dashboard_path.exists():
        raise HTTPException(
            status_code=404,
            detail="SportsPulse dashboard.html was not found.",
        )

    return FileResponse(dashboard_path)


# Multi-sport event discovery endpoint.
@app.get("/api/sports/events")
def sports_events(q: str = "today's sports events", sport: str | None = None, limit: int = 30):
    if limit < 1 or limit > 100:
        raise HTTPException(status_code=422, detail="limit must be between 1 and 100")
    try:
        from sports_data import fetch_events
        return fetch_events(q, sport=sport, limit=limit)
    except Exception as exc:
        logger.exception("Multi-sport event lookup failed")
        raise HTTPException(status_code=502, detail=f"Sports event provider error: {type(exc).__name__}")


# Dynamically discovered sports and competition catalogs.
@app.get("/api/sports/catalog")
def sports_catalog():
    from sports_catalog import get_sports
    return get_sports()


@app.get("/api/sports/catalog/leagues")
def sports_leagues(sport: str | None = None):
    from sports_catalog import get_leagues
    return get_leagues(sport=sport)


# Register assistant BEFORE the generic /api/{name} route.
@app.post("/api/assistant")
def assistant(payload: AssistantRequest):
    if not re.fullmatch(r"[A-Za-z0-9_-]{16,64}", payload.session_id):
        raise HTTPException(
            status_code=400,
            detail="Invalid session ID.",
        )

    try:
        from ai_assistant import answer_question

        with CHAT_LOCK:
            history = list(CHAT_SESSIONS.get(payload.session_id, []))

        result = answer_question(
            payload.question,
            payload.season,
            conversation_history=history,
        )

        updated_history = history + [
            {
                "role": "user",
                "content": payload.question,
            },
            {
                "role": "assistant",
                "content": result["answer"],
                "data": result.get("data", []),
                "mode": result.get("mode"),
            },
        ]

        with CHAT_LOCK:
            if (
                payload.session_id not in CHAT_SESSIONS
                and len(CHAT_SESSIONS) >= MAX_SESSIONS
            ):
                oldest_session = next(iter(CHAT_SESSIONS))
                del CHAT_SESSIONS[oldest_session]

            CHAT_SESSIONS[payload.session_id] = (
                updated_history[-MAX_HISTORY_MESSAGES:]
            )

        return result

    except ValueError as exc:
        raise HTTPException(
            status_code=400,
            detail=str(exc),
        )

    except RuntimeError as exc:
        logger.exception("SportsPulse AI runtime error")

        raise HTTPException(
            status_code=503,
            detail=str(exc),
        )

    except Exception as exc:
        logger.exception("Unexpected SportsPulse AI error")

        raise HTTPException(
            status_code=500,
            detail=(
                f"SportsPulse AI error: "
                f"{type(exc).__name__}: {str(exc)}"
            ),
        )


@app.get("/api/{name}")
def api(name: str, season: int = 2026, q: str = ""):
    if season not in (2025, 2026):
        raise HTTPException(
            status_code=422,
            detail="Supported seasons are 2025 and 2026."
        )

    if name not in queries.Q:
        raise HTTPException(
            status_code=404,
            detail=f"Unknown analytics query: {name}"
        )

    try:
        return queries.run(name, season=season, q=q[:50])
    except Exception:
        logging.exception("Analytics endpoint failed: %s", name)
        raise HTTPException(
            status_code=500,
            detail="Analytics query failed."
        )
