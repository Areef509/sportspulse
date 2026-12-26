"""Optional web retrieval for current sports research via Tavily."""
from __future__ import annotations
import json, os
from urllib.request import Request, urlopen
from urllib.error import HTTPError, URLError


def search_sports_web(query: str, max_results: int = 6) -> dict:
    key = os.getenv("TAVILY_API_KEY", "").strip()
    if not key:
        return {"configured": False, "results": [], "message": "TAVILY_API_KEY is not configured; current news and non-event facts cannot be independently web-verified."}
    body = json.dumps({"query": query, "search_depth": "basic", "topic": "news", "max_results": max_results, "include_answer": False}).encode()
    req = Request("https://api.tavily.com/search", data=body, method="POST", headers={"Authorization": f"Bearer {key}", "Content-Type": "application/json", "Accept": "application/json"})
    try:
        with urlopen(req, timeout=15) as response:
            payload = json.loads(response.read().decode())
    except Exception as exc:
        return {"configured": True, "results": [], "message": f"Web search provider failed: {type(exc).__name__}."}
    results = []
    for item in payload.get("results", [])[:max_results]:
        results.append({"title": item.get("title"), "url": item.get("url"), "content": item.get("content"), "published_date": item.get("published_date")})
    return {"configured": True, "results": results, "provider": "Tavily Search"}
