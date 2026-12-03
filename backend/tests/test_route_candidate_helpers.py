import pytest

pytest.importorskip("fastapi")
pytest.importorskip("searoute")

from backend.app.main import _route_candidate, _haversine_nm


def test_haversine_zero_distance():
    assert _haversine_nm((72.8, 18.9), (72.8, 18.9)) == pytest.approx(0.0)


def test_port_candidate_passes_hashable_coordinate_tuples(monkeypatch):
    import backend.app.main as main

    captured = {}

    def fake_searoute(origin, destination, **kwargs):
        captured["origin"] = origin
        captured["destination"] = destination
        captured["kwargs"] = kwargs
        return {"type": "Feature", "geometry": {"type": "LineString", "coordinates": []}, "properties": {}}

    monkeypatch.setattr(main.sr, "searoute", fake_searoute)
    _route_candidate([72.8, 18.9], [103.8, 1.2], (), include_ports=True)

    assert captured["origin"] == (72.8, 18.9)
    assert captured["destination"] == (103.8, 1.2)
    assert captured["kwargs"]["include_ports"] is True
    assert captured["kwargs"]["port_params"] == {"only_terminals": True}
