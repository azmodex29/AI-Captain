import json

from shapely.geometry import box

from backend.app.maritime_graph import (
    add_verified_waterways,
    build_land_safe_marnet,
    validate_port_approach,
    resolve_chart_port_approach,
    resolve_catalogue_port_to_graph_node,
)


class FakeKDTree:
    def query(self, point):
        return tuple(point)


class FakeMarnet:
    def __init__(self):
        self.kdtree = FakeKDTree()
        self.edges = []
        self.updated = False

    def add_edge(self, u, v, **attrs):
        self.edges.append((u, v, attrs))
        self.kdtree.added = getattr(self.kdtree, "added", set())
        self.kdtree.added.update((u, v))

    def update_kdtree(self):
        raise AssertionError("update_kdtree must not be called for igraph compatibility")


def _feature(properties, coordinates):
    return {
        "type": "Feature",
        "properties": properties,
        "geometry": {"type": "LineString", "coordinates": coordinates},
    }


def test_imports_only_verified_land_safe_bidirectional_waterway(tmp_path):
    props = {
        "name": "Test fairway",
        "routing_status": "verified",
        "navigable": True,
        "direction": "both",
        "source": "Test authority",
        "source_id": "FAIRWAY-001",
        "waterway": "fairway",
    }
    payload = {
        "type": "FeatureCollection",
        "features": [_feature(props, [[10.0, 10.0], [11.0, 10.0], [12.0, 10.0]])],
    }
    path = tmp_path / "waterways.geojson"
    path.write_text(json.dumps(payload), encoding="utf-8")
    graph = FakeMarnet()

    report = add_verified_waterways(graph, box(-5, -5, -4, -4), path)

    assert report["features_seen"] == 1
    assert report["features_added"] == 1
    assert report["edges_added"] == 2
    assert len(graph.edges) == 2
    assert graph.updated is False


def test_rejects_unverified_waterway(tmp_path):
    payload = {
        "type": "FeatureCollection",
        "features": [_feature(
            {"name": "Unverified", "navigable": True, "source": "OSM", "source_id": "way/1"},
            [[10.0, 10.0], [11.0, 10.0]],
        )],
    }
    path = tmp_path / "waterways.geojson"
    path.write_text(json.dumps(payload), encoding="utf-8")
    graph = FakeMarnet()

    report = add_verified_waterways(graph, box(-5, -5, -4, -4), path)

    assert report["features_added"] == 0
    assert "routing_status" in report["features_rejected"][0]["reason"]
    assert graph.edges == []


def test_rejects_waterway_centreline_that_intersects_land(tmp_path):
    props = {
        "name": "Land crossing",
        "routing_status": "verified",
        "navigable": True,
        "direction": "both",
        "source": "Test authority",
        "source_id": "BAD-001",
    }
    payload = {
        "type": "FeatureCollection",
        "features": [_feature(props, [[0.0, 0.0], [3.0, 0.0]])],
    }
    path = tmp_path / "waterways.geojson"
    path.write_text(json.dumps(payload), encoding="utf-8")
    graph = FakeMarnet()

    report = add_verified_waterways(graph, box(1.0, -1.0, 2.0, 1.0), path)

    assert report["features_added"] == 0
    assert "intersects land" in report["features_rejected"][0]["reason"]
    assert graph.edges == []



class FakeGraphForScreening:
    def __init__(self):
        self._nodes = []
        self._edges = []
        self.kdtree = FakeKDTree()

    def add_node(self, node, **attrs):
        if node not in self._nodes:
            self._nodes.append(node)

    def add_edge(self, u, v, **attrs):
        self.add_node(u)
        self.add_node(v)
        self._edges.append((u, v, attrs))

    def nodes(self, data=False):
        if data:
            return [(node, {}) for node in self._nodes]
        return list(self._nodes)

    def edges(self, data=False):
        if data:
            return list(self._edges)
        return [(u, v) for u, v, _ in self._edges]

    def number_of_nodes(self):
        return len(self._nodes)

    def number_of_edges(self):
        return len(self._edges)


def test_land_screening_removes_crossing_edges_before_pathfinding():
    graph = FakeGraphForScreening()
    a, b, c, d = (0.0, 0.0), (3.0, 0.0), (0.0, 3.0), (3.0, 3.0)
    graph.add_edge(a, b, weight=3.0)  # crosses land
    graph.add_edge(c, d, weight=3.0)  # open water
    safe, report = build_land_safe_marnet(graph, box(1.0, -1.0, 2.0, 1.0))
    assert safe.number_of_edges() == 1
    assert report["land_crossing_edges_removed"] == 1
    assert safe.edges()[0][:2] == (c, d)


def test_port_approach_is_rejected_when_connector_crosses_land():
    graph = FakeGraphForScreening()
    offshore = (3.0, 0.0)
    graph.add_node(offshore)
    graph.kdtree.query = lambda _point: offshore
    try:
        validate_port_approach(graph, (0.0, 0.0), box(1.0, -1.0, 2.0, 1.0), "Source")
    except ValueError as exc:
        assert "no land-safe connection" in str(exc)
    else:
        raise AssertionError("A land-crossing port approach must be rejected.")


def test_port_approach_ignores_stale_kdtree_and_uses_surviving_graph_nodes():
    graph = FakeGraphForScreening()
    stale_land_node = (1.5, 0.0)
    safe_node = (0.0, 1.0)
    graph.add_node(safe_node)
    # Simulate an adapter KD-tree that still points to an old, filtered node.
    graph.kdtree.query = lambda _point: stale_land_node

    snap = validate_port_approach(
        graph,
        (0.0, 0.0),
        box(1.0, -1.0, 2.0, 1.0),
        "Source",
        max_connector_nm=100,
    )

    assert snap == safe_node


def test_port_approach_fails_when_no_surviving_node_has_land_free_connector():
    graph = FakeGraphForScreening()
    graph.add_node((3.0, 0.0))
    try:
        validate_port_approach(
            graph,
            (0.0, 0.0),
            box(1.0, -1.0, 2.0, 1.0),
            "Source",
            max_connector_nm=500,
        )
    except ValueError as exc:
        assert "no land-safe connection" in str(exc)
        assert "chart-sourced" in str(exc)
    else:
        raise AssertionError("A connector crossing land must not be accepted.")


def test_chart_port_approach_requires_exact_verified_record(tmp_path):
    graph = FakeGraphForScreening()
    graph.add_node((11.0, 10.0))
    path = tmp_path / "port_approaches.geojson"
    path.write_text(json.dumps({"type": "FeatureCollection", "features": []}), encoding="utf-8")
    try:
        resolve_chart_port_approach({"code": "WPI-123", "name": "Example Port", "lon": 1.0, "lat": 1.0}, "Source", box(-5, -5, -4, -4), graph, path)
    except ValueError as exc:
        assert "no chart-sourced approach record" in str(exc)
    else:
        raise AssertionError("A land-based catalogue point must not be accepted without a chart approach record.")


def test_chart_port_approach_accepts_provenance_complete_water_geometry(tmp_path):
    graph = FakeGraphForScreening()
    graph.add_node((11.0, 10.0))
    feature = {
        "type": "Feature",
        "properties": {
            "port_code": "WPI-123", "routing_status": "verified",
            "source": "Test hydrographic office", "source_id": "CHART-123",
            "chart_edition": "2026-01", "verified_on": "2026-12-01",
            "water_position": [10.0, 10.0],
        },
        "geometry": {"type": "LineString", "coordinates": [[10.0, 10.0], [10.5, 10.0], [11.0, 10.0]]},
    }
    path = tmp_path / "port_approaches.geojson"
    path.write_text(json.dumps({"type": "FeatureCollection", "features": [feature]}), encoding="utf-8")
    result = resolve_chart_port_approach({"code": "WPI-123", "name": "Example Port", "lon": 1.0, "lat": 1.0}, "Source", box(-5, -5, -4, -4), graph, path)
    assert result["water_position"] == (10.0, 10.0)
    assert result["graph_entry"] == (11.0, 10.0)
    assert result["source_id"] == "CHART-123"


def test_land_catalogue_port_uses_nearest_offshore_graph_node_without_connector():
    graph = FakeGraphForScreening()
    graph.add_node((103.9, 1.3))
    graph.add_node((104.2, 1.3))
    result = resolve_catalogue_port_to_graph_node(graph, (103.85, 1.283333), "Source", max_distance_nm=50)
    assert result["graph_entry"] == (103.9, 1.3)
    assert result["status"] == "approximate_network_entry_not_chart_verified"
    assert result["catalogue_to_graph_distance_nm"] > 0

def test_land_catalogue_port_rejects_when_network_has_no_nearby_node():
    graph = FakeGraphForScreening()
    graph.add_node((120.0, 10.0))
    try:
        resolve_catalogue_port_to_graph_node(graph, (103.85, 1.283333), "Source", max_distance_nm=50)
    except ValueError as exc:
        assert "local routing network does not cover this port" in str(exc)
    else:
        raise AssertionError("A port outside local graph coverage must be rejected.")



def test_route_endpoint_resolver_uses_graph_node_for_water_coordinate_too():
    from backend.app.maritime_graph import resolve_route_endpoint

    graph = FakeGraphForScreening()
    graph.add_node((72.9, 19.0))
    result = resolve_route_endpoint(
        graph, (72.8666666662, 18.9666666669), "Destination", max_distance_nm=50
    )
    assert result["graph_entry"] == (72.9, 19.0)
    assert result["status"] == "approximate_network_entry_not_chart_verified"
