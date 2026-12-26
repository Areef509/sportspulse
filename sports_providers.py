"""Provider adapter registry for extensible multi-sport event retrieval."""
from __future__ import annotations
from typing import Protocol, Any


class SportsProvider(Protocol):
    name: str

    def events(self, *, start_date: str, end_date: str,
               sport: str | None = None, competition: str | None = None,
               limit: int = 100) -> list[dict[str, Any]]:
        ...


class ProviderRegistry:
    """Small registry; providers are registered explicitly and queried independently."""
    def __init__(self):
        self._providers: dict[str, SportsProvider] = {}

    def register(self, provider: SportsProvider) -> None:
        if not getattr(provider, "name", None):
            raise ValueError("A sports provider must define a name.")
        self._providers[provider.name] = provider

    def get(self, name: str) -> SportsProvider | None:
        return self._providers.get(name)

    def all(self) -> list[SportsProvider]:
        return list(self._providers.values())

    def names(self) -> list[str]:
        return sorted(self._providers)


registry = ProviderRegistry()
