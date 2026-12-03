import pytest
pytest.importorskip('searoute')

from backend.app import main


def test_route_cache_key_is_stable_and_sensitive_to_buffer():
    start = (-74.005, 40.684)
    end = (72.95, 18.95)
    key = main._route_cache_key(start, end, 250)
    assert key == main._route_cache_key(start, end, 250)
    assert key != main._route_cache_key(start, end, 500)


def test_route_cache_expires_and_evicts(monkeypatch):
    monkeypatch.setattr(main, "_ROUTE_CACHE_TTL_SECONDS", 10)
    monkeypatch.setattr(main.time, "time", lambda: 100.0)
    main._route_cache.clear()
    main._store_route("a", {"type": "Feature", "properties": {}})
    assert main._cached_route("a") is not None
    monkeypatch.setattr(main.time, "time", lambda: 111.0)
    assert main._cached_route("a") is None


def test_route_cache_is_bounded(monkeypatch):
    main._route_cache.clear()
    monkeypatch.setattr(main.time, "time", lambda: 100.0)
    for i in range(256):
        main._store_route(str(i), {"type": "Feature", "properties": {}})
    monkeypatch.setattr(main.time, "time", lambda: 101.0)
    main._store_route("new", {"type": "Feature", "properties": {}})
    assert len(main._route_cache) == 256
    assert "0" not in main._route_cache
    assert "new" in main._route_cache
