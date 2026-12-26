import sports_catalog


def test_dynamic_sports_catalog_normalizes_provider_rows(monkeypatch):
    sports_catalog.clear_catalog_cache()
    monkeypatch.setattr(sports_catalog, "_fetch", lambda path, params=None: {
        "sports": [
            {"idSport": "1", "strSport": "Cricket", "strFormat": "TeamvsTeam"},
            {"idSport": "2", "strSport": "Tennis", "strFormat": "Individual"}
        ]
    })
    result = sports_catalog.get_sports()
    assert {"Cricket", "Tennis"}.issubset({x["name"] for x in result["sports"]})


def test_dynamic_league_catalog(monkeypatch):
    sports_catalog.clear_catalog_cache()
    monkeypatch.setattr(sports_catalog, "_fetch", lambda path, params=None: {
        "leagues": [
            {"idLeague": "10", "strLeague": "Example League", "strSport": "Handball",
             "strCountry": "Example"}
        ]
    })
    result = sports_catalog.get_leagues()
    assert any(x["sport"] == "Handball" and x["name"] == "Example League" for x in result["leagues"])


def test_unknown_sport_can_be_resolved_from_catalog(monkeypatch):
    import sports_data
    monkeypatch.setattr(sports_catalog, "get_sports", lambda: {
        "sports": [{"name": "Floorball"}, {"name": "Water Polo"}]
    })
    assert sports_data._resolve_dynamic_sport("upcoming Floorball fixtures", None) == "Floorball"
    assert sports_data._resolve_dynamic_sport("Water Polo results", None) == "Water Polo"


def test_provider_registry_is_extensible():
    from sports_providers import ProviderRegistry
    registry = ProviderRegistry()
    provider = type("FakeProvider", (), {"name": "test-provider"})()
    registry.register(provider)
    assert registry.get("test-provider") is provider
    assert registry.names() == ["test-provider"]


