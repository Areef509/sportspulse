
import json
import logging
import os
import re
from decimal import Decimal
from typing import Any
from datetime import date, datetime

from dotenv import load_dotenv
from openai import OpenAI

import queries


load_dotenv()

logger = logging.getLogger(__name__)

MODEL = os.getenv("GROQ_MODEL", "openai/gpt-oss-120b")
GROQ_BASE_URL = os.getenv(
    "GROQ_BASE_URL",
    "https://api.groq.com/openai/v1",
)

MAX_HISTORY_MESSAGES = 12
MAX_HISTORY_CONTENT = 2000
MAX_ANALYTICS_ROWS = 15

ALLOWED_MODES = {
    "conversation", "sports_knowledge", "sports_events", "sports_research",
    "analytics", "basketball_knowledge", "live_information",
}

ALLOWED_QUERIES = {
    "overview",
    "top_players",
    "player_efficiency",
    "team_scoring",
    "home_away",
    "possession_efficiency",
    "lineups",
    "rolling",
    "season_compare",
    "search",
    "quality",
    "pipeline",
}

QUERY_DESCRIPTIONS = {
    "overview": "Season coverage, game counts, date ranges and shot counts.",
    "top_players": "Top players ranked by field-goal points.",
    "player_efficiency": "Player field-goal efficiency, including eFG%.",
    "team_scoring": "Team scoring averages, opponent points and wins.",
    "home_away": "Home versus away scoring and win percentage.",
    "possession_efficiency": "Team points per 100 recorded possessions.",
    "lineups": "Lineup possession totals and net ratings.",
    "rolling": "Five-game rolling scoring trends for the leading scorer.",
    "season_compare": "Player scoring comparisons between 2024-25 and 2025-26.",
    "search": "Search for a player and retrieve season scoring statistics.",
    "quality": "Data-quality check results.",
    "pipeline": "Recent pipeline execution history and status.",
}


# ---------------------------------------------------------
# GROQ CLIENT
# ---------------------------------------------------------

def get_groq_client() -> OpenAI:
    """
    Create the Groq client using the OpenAI-compatible API.
    """

    api_key = os.getenv("GROQ_API_KEY")

    if not api_key:
        raise RuntimeError(
            "GROQ_API_KEY is missing. Configure it in the .env file."
        )

    return OpenAI(
        api_key=api_key,
        base_url=GROQ_BASE_URL,
        timeout=60.0,
        max_retries=2,
    )


# ---------------------------------------------------------
# RESPONSE HELPERS
# ---------------------------------------------------------

def extract_response_text(response: Any) -> str:
    """
    Extract generated text from an OpenAI-compatible Responses API result.
    """

    output_text = getattr(response, "output_text", None)

    if output_text:
        return output_text.strip()

    # Fallback for compatible responses without output_text.
    output = getattr(response, "output", None)

    if output:
        parts = []

        for item in output:
            for content in getattr(item, "content", []):
                text_value = getattr(content, "text", None)

                if text_value:
                    parts.append(text_value)

        if parts:
            return "\n".join(parts).strip()

    raise RuntimeError("The AI provider returned an empty response.")


def make_json_safe(value: Any) -> Any:
    """
    Convert database values into JSON-serializable values.
    """

    if isinstance(value, dict):
        return {
            str(key): make_json_safe(item)
            for key, item in value.items()
        }

    if isinstance(value, (list, tuple)):
        return [make_json_safe(item) for item in value]

    if isinstance(value, Decimal):
        return float(value)

    if isinstance(value, (datetime, date)):
        return value.isoformat()

    if isinstance(value, bytes):
        return value.decode("utf-8", errors="replace")

    return value


# ---------------------------------------------------------
# CONVERSATION HISTORY
# ---------------------------------------------------------

def clean_history(
    conversation_history: list | None = None,
) -> list[dict]:
    """
    Validate and limit conversation history.

    Only user and assistant messages are retained.
    """

    if not isinstance(conversation_history, list):
        return []

    cleaned = []

    for message in conversation_history[-MAX_HISTORY_MESSAGES:]:
        if not isinstance(message, dict):
            continue

        role = message.get("role")
        content = message.get("content")

        if role not in {"user", "assistant"}:
            continue

        if not isinstance(content, str) or not content.strip():
            continue

        cleaned_message = {
            "role": role,
            "content": content[:MAX_HISTORY_CONTENT],
        }

        # Include earlier database results as context.
        if role == "assistant" and isinstance(message.get("data"), list):
            cleaned_message["data"] = make_json_safe(
                message["data"][:5]
            )

        cleaned.append(cleaned_message)

    return cleaned


def format_history(
    conversation_history: list | None = None,
) -> str:
    """
    Convert conversation history into readable context for the AI.
    """

    history = clean_history(conversation_history)

    if not history:
        return "No previous conversation."

    formatted = []

    for message in history:
        role = message["role"].upper()
        content = message["content"]

        formatted.append(f"{role}: {content}")

        data = message.get("data")

        if data:
            formatted.append(
                "PREVIOUS DATABASE RESULTS: "
                + json.dumps(data, ensure_ascii=False, default=str)
            )

    return "\n".join(formatted)


# ---------------------------------------------------------
# QUESTION CLASSIFICATION
# ---------------------------------------------------------

def classify_question(
    client: OpenAI,
    question: str,
    conversation_history: list | None = None,
) -> dict:
    """Route any sport question to knowledge, event data, web research or NBA SQL."""
    history_context = format_history(conversation_history)
    available_queries = json.dumps(QUERY_DESCRIPTIONS, indent=2)
    instructions = """
You are the intent router for SportsPulse, a universal multi-sport assistant.
It can discuss all sports and competitions, retrieve supported event schedules,
use optional current-web research, and run its existing NBA historical SQL analytics.

MODES:
- conversation: greetings and non-sports casual conversation.
- sports_knowledge: rules, tactics, history, athletes, competitions, explanations,
  records and general questions about ANY sport (indoor/outdoor/Olympic/professional/amateur).
- sports_events: past/current/upcoming match, race, tournament or event schedules,
  scores and fixtures. Choose this for date-based events and live score requests.
- sports_research: latest sports news, current athlete/team status, recent transfers,
  current rankings, injury reports, recent records or other time-sensitive facts
  not answered by a schedule lookup.
- analytics: ONLY when asking for statistics supported by the SportsPulse NBA database.

NBA DATABASE QUERIES (only for the analytics mode):
{available_queries}

RULES:
- The SportsPulse NBA SQL database is historical and covers 2024-25 and 2025-26 only.
- Do not route non-NBA questions to NBA SQL.
- If the user asks for a match, fixture, score, result, schedule, or upcoming event,
  choose sports_events regardless of sport.
- If the user asks latest/current news, current standings/rankings, injury status,
  transfers or athlete updates, choose sports_research.
- Use sports_knowledge for explanatory questions, rules, history, comparisons of
  concepts, and general sport knowledge.
- Understand follow-ups using the conversation history. Resolve pronouns and
  references from earlier turns when possible.
- Do not assume the user means basketball unless context indicates it.

Return only valid JSON:
{"mode":"sports_knowledge","query_name":null,"search_term":""}
For analytics choose an allowed query_name. For other modes query_name=null.
For player search, search_term is the player name; otherwise empty.
""".replace("{available_queries}", available_queries)
    response = client.responses.create(
        model=MODEL,
        instructions=instructions,
        input=f"CONVERSATION HISTORY:\n{history_context}\n\nLATEST USER QUESTION:\n{question}",
    )
    raw_text = extract_response_text(response)
    try:
        cleaned = re.sub(r"^```(?:json)?\s*|\s*```$", "", raw_text.strip(), flags=re.I)
        result = json.loads(cleaned)
    except json.JSONDecodeError:
        logger.warning("Classifier returned invalid JSON: %s", raw_text[:500])
        return {"mode": "sports_knowledge", "query_name": None, "search_term": ""}
    mode = result.get("mode")
    if mode not in ALLOWED_MODES:
        mode = "sports_knowledge"
    query_name = result.get("query_name")
    search_term = result.get("search_term") if isinstance(result.get("search_term"), str) else ""
    if mode == "analytics":
        if query_name not in ALLOWED_QUERIES:
            return {"mode": "sports_knowledge", "query_name": None, "search_term": ""}
        search_term = search_term.strip()[:50]
        if query_name == "search" and not search_term:
            search_term = question[:50]
    else:
        query_name, search_term = None, ""
    # Backward compatibility for a classifier response from an older prompt.
    if mode == "basketball_knowledge":
        mode = "sports_knowledge"
    if mode == "live_information":
        mode = "sports_events"
    return {"mode": mode, "query_name": query_name, "search_term": search_term}


# ---------------------------------------------------------
# CONVERSATIONAL ANSWER
# ---------------------------------------------------------

def generate_conversational_answer(
    client: OpenAI,
    question: str,
    mode: str,
    conversation_history: list | None = None,
) -> str:
    """Natural multi-sport knowledge answers; current facts are not fabricated."""
    history_context = format_history(conversation_history)
    instructions = """
You are SportsPulse AI, a friendly, highly capable UNIVERSAL SPORTS assistant.
You can discuss cricket, football/soccer, basketball, tennis, badminton, athletics,
Olympic and Paralympic sports, motorsports, baseball, hockey, rugby, volleyball,
swimming, combat sports, esports, national leagues and international competitions.

BEHAVIOUR:
- Answer naturally, conversationally and directly. Do not sound like a rigid FAQ bot.
- Handle rules, tactics, history, athletes, teams, tournaments, records, training
  concepts and cross-sport explanations at an appropriate level.
- Ask one concise clarifying question only when the sport, competition, country,
  season or athlete is genuinely ambiguous and materially changes the answer.
- Use conversation history for follow-ups.
- Distinguish established facts from opinion, analysis and prediction.
- Predictions must be framed probabilistically; never guarantee outcomes.
- Do not invent scores, fixtures, statistics, injuries, transfers, rankings or news.
- For current/live/upcoming facts, explain that they need live provider verification
  unless verified event/search data is supplied in the input.
- If a detail may have changed recently, state the limitation instead of guessing.

ABOUT SPORTSPULSE:
The platform currently has a working historical NBA analytics pipeline for the
2024-25 and 2025-26 regular seasons. Other sports are being served through separate
multi-sport event and web-retrieval providers; do not claim universal exhaustive
coverage or guaranteed live data for every league.

Be helpful, knowledgeable, warm and concise. Use tables only when they genuinely help.
"""
    response = client.responses.create(
        model=MODEL,
        instructions=instructions,
        input=f"CONVERSATION HISTORY:\n{history_context}\n\nUSER QUESTION:\n{question}",
    )
    return extract_response_text(response)


def generate_grounded_sports_answer(
    client: OpenAI,
    question: str,
    mode: str,
    retrieved: dict,
    conversation_history: list | None = None,
) -> str:
    """Answer using provider data when present; disclose gaps and provenance."""
    history_context = format_history(conversation_history)
    instructions = """
You are SportsPulse AI, a natural multi-sport intelligence assistant.
Use the supplied provider data as the source of truth for current scores, event
status, schedules, news and time-sensitive claims.

STRICT REQUIREMENTS:
- Never fabricate an event, score, status, venue, date, news item or source.
- If no event records were returned, say that the connected provider did not return
  matching records; do NOT say no games exist.
- Mention provider coverage limitations when relevant.
- Clearly distinguish completed results, live/in-progress events and scheduled events.
- Preserve time zones when supplied; do not silently convert or invent a local time.
- For web research, summarize only supplied snippets and include source links as Markdown.
- Separate sourced facts from your own analysis. Do not infer injuries or outcomes.
- Use history for follow-up references, but prefer fresh provider records over old data.
- Be conversational and concise, with useful tables for multiple fixtures.
"""
    payload = {
        "question": question,
        "retrieval_mode": mode,
        "retrieved_provider_data": retrieved,
        "conversation_history": history_context,
    }
    response = client.responses.create(model=MODEL, instructions=instructions,
        input=json.dumps(payload, ensure_ascii=False, default=str))
    return extract_response_text(response)


# ---------------------------------------------------------
# ANALYTICS ANSWER
# ---------------------------------------------------------

def generate_analytics_answer(
    client: OpenAI,
    question: str,
    season: int,
    query_name: str,
    data: list,
    conversation_history: list | None = None,
) -> str:
    """
    Generate an explanation based strictly on SQL query results.
    """

    history_context = format_history(conversation_history)

    safe_data = make_json_safe(data[:MAX_ANALYTICS_ROWS])

    if not safe_data:
        return (
            "I couldn't find matching records in the SportsPulse "
            "database for that question. Try a different player, "
            "team or query."
        )

    instructions = """
You are SportsPulse AI, an NBA analytics assistant.

You have received actual database query results from SportsPulse.

YOUR TASK:
Answer the user's question using ONLY the supplied database results.

STRICT RULES:

1. Never invent statistics or database records.
2. Never introduce facts that are not present in the results.
3. Do not claim that historical data is live.
4. If the results do not contain enough information,
   clearly explain the limitation.
5. Distinguish field-goal points from total points.
6. Explain percentages and rankings accurately.
7. Do not interpret missing values as zero.
8. Do not claim statistical significance without evidence.
9. Do not invent causes for player or team performance.
10. Keep the answer understandable and concise.

SPORTSPULSE DATA DEFINITIONS:

- fg_points means points scored from field goals represented
  in the relevant dataset. It is not necessarily total points.
- eFG% accounts for the additional value of made three-point
  field goals.
- pts_per_100 represents points per 100 recorded possessions
  according to the supplied query.
- net_rating is the lineup's offensive rating minus its
  opponent rating as calculated by the supplied query.
- win_pct is the win percentage calculated by the query.

Use conversation history to understand follow-up questions.

Present the most relevant findings first.
Use bullet points when they improve readability.
"""

    user_input = {
        "question": question,
        "selected_season": season,
        "database_query": query_name,
        "database_results": safe_data,
        "conversation_history": history_context,
    }

    response = client.responses.create(
        model=MODEL,
        instructions=instructions,
        input=json.dumps(
            user_input,
            ensure_ascii=False,
            default=str,
        ),
    )

    return extract_response_text(response)


# ---------------------------------------------------------
# MAIN QUESTION HANDLER
# ---------------------------------------------------------

def answer_question(
    question: str,
    season: int = 2026,
    conversation_history: list | None = None,
) -> dict:
    """
    Main SportsPulse AI entry point.

    Returns:
    {
        "answer": str,
        "data": list,
        "query": str | None,
        "mode": str,
        "season": int
    }
    """

    question = question.strip()

    if len(question) < 2:
        raise ValueError("Please enter a valid question.")

    if len(question) > 1000:
        raise ValueError("Question must not exceed 1000 characters.")

    if season not in (2025, 2026):
        raise ValueError("Supported seasons are 2025 and 2026.")

    history = clean_history(conversation_history)

    client = get_groq_client()

    classification = classify_question(
        client,
        question,
        conversation_history=history,
    )

    mode = classification["mode"]
    query_name = classification["query_name"]
    search_term = classification["search_term"]

    # -----------------------------------------------------
    # GENERAL CONVERSATION / UNIVERSAL SPORTS KNOWLEDGE
    # -----------------------------------------------------

    if mode in {"conversation", "sports_knowledge", "basketball_knowledge"}:
        answer = generate_conversational_answer(
            client, question, "sports_knowledge" if mode != "conversation" else mode,
            conversation_history=history,
        )
        return {"answer": answer, "data": [], "query": None,
                "mode": "sports_knowledge" if mode == "basketball_knowledge" else mode,
                "season": season, "sources": []}

    # -----------------------------------------------------
    # MULTI-SPORT EVENTS: PAST / LIVE / UPCOMING
    # -----------------------------------------------------

    if mode in {"sports_events", "live_information"}:
        from sports_data import fetch_events
        retrieved = fetch_events(question)
        answer = generate_grounded_sports_answer(
            client, question, "sports_events", retrieved,
            conversation_history=history,
        )
        return {"answer": answer, "data": retrieved.get("events", []),
                "query": "sports_events", "mode": "sports_events",
                "season": season, "sources": [
                    {"provider": retrieved.get("provider"), "coverage_note": retrieved.get("coverage_note")}
                ]}

    # -----------------------------------------------------
    # CURRENT SPORTS RESEARCH / NEWS
    # -----------------------------------------------------

    if mode == "sports_research":
        from sports_research import search_sports_web
        retrieved = search_sports_web(question)
        if not retrieved.get("configured"):
            answer = generate_conversational_answer(
                client, question, "sports_knowledge", conversation_history=history,
            )
            answer += "\n\n**Current-information note:** I could not verify this against live web sources because TAVILY_API_KEY is not configured."
            return {"answer": answer, "data": [], "query": "sports_research",
                    "mode": "sports_research_unverified", "season": season, "sources": []}
        answer = generate_grounded_sports_answer(
            client, question, "sports_research", retrieved,
            conversation_history=history,
        )
        return {"answer": answer, "data": retrieved.get("results", []),
                "query": "sports_research", "mode": "sports_research",
                "season": season, "sources": retrieved.get("results", [])}

    # -----------------------------------------------------
    # DATABASE ANALYTICS
    # -----------------------------------------------------

    if mode == "analytics":

        if query_name not in ALLOWED_QUERIES:
            raise RuntimeError(
                "The requested analytics query is not supported."
            )

        try:
            # Search uses the extracted player name.
            # Other queries use the selected season.
            database_results = queries.run(
                query_name,
                season=season,
                q=search_term,
            )

        except Exception as exc:
            logger.exception(
                "Database analytics query failed: %s",
                query_name,
            )

            raise RuntimeError(
                f"Unable to retrieve analytics data: {exc}"
            ) from exc

        safe_results = make_json_safe(
            database_results[:MAX_ANALYTICS_ROWS]
        )

        answer = generate_analytics_answer(
            client=client,
            question=question,
            season=season,
            query_name=query_name,
            data=safe_results,
            conversation_history=history,
        )

        return {
            "answer": answer,
            "data": safe_results,
            "query": query_name,
            "mode": "analytics",
            "season": season,
            "sources": [{"provider": "SportsPulse PostgreSQL historical NBA dataset"}],
        }

    # -----------------------------------------------------
    # FALLBACK
    # -----------------------------------------------------

    return {
        "answer": (
            "I couldn't determine the right way to handle "
            "that question. Please try rephrasing it."
        ),
        "data": [],
        "query": None,
        "mode": "conversation",
        "season": season,
    }
