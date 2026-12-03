from __future__ import annotations

import json
import math
from pathlib import Path
from typing import Any

from shapely.affinity import translate
from shapely.geometry import LineString, Point, shape
from shapely.ops import nearest_points, unary_union
from shapely.prepared import prep

WATERWAY_FILE = Path(__file__).resolve().parents[1] / "data" / "verified_waterways.geojson"
MAX_MARNET_CONNECTOR_NM = 2.0


def haversine_km(a: tuple[float, float], b: tuple[float, float]) -> float:
    lon1, lat1 = map(math.radians, a)
    lon2, lat2 = map(math.radians, b)
    dlon, dlat = lon2 - lon1, lat2 - lat1
    h = math.sin(dlat / 2) ** 2 + math.cos(lat1) * math.cos(lat2) * math.sin(dlon / 2) ** 2
    return 6371.0088 * 2 * math.asin(min(1.0, math.sqrt(h)))


def _connector_to_marnet(marnet, coordinate, land_geometry, max_distance_nm):
    """Connect a curated waterway endpoint only to a nearby, land-safe Marnet node."""
    endpoint = (float(coordinate[0]), float(coordinate[1]))
    nearest = marnet.kdtree.query(endpoint)
    nearest_xy = (float(nearest[0]), float(nearest[1]))
    distance_nm = haversine_km(endpoint, nearest_xy) / 1.852
    if distance_nm > max_distance_nm:
        raise ValueError(
            f"Waterway endpoint is {distance_nm:.2f} nm from Marnet; "
            f"maximum connector is {max_distance_nm:.2f} nm."
        )
    connector = LineString([endpoint, nearest_xy])
    if not connector.is_empty and land_geometry is not None and connector.intersects(land_geometry):
        raise ValueError("Waterway-to-Marnet connector intersects the land geometry.")
    return nearest



def build_land_safe_marnet(marnet, land_geometry):
    """Return a graph containing only nodes and edges that do not intersect land.

    SeaRoute's source graph is a visualization network, not a hydrographic
    chart. This conservative preprocessing prevents Dijkstra from selecting
    edges that visibly cross the supplied land polygons. It does not create
    missing fairways or validate vessel clearance.
    """
    if land_geometry is None or land_geometry.is_empty or not land_geometry.is_valid:
        raise ValueError("A valid land geometry is required to build a land-safe graph.")

    # The base network uses WGS84 coordinates. Include translated copies so
    # edges near the antimeridian are tested in the same longitude domain.
    land_world = unary_union([
        translate(land_geometry, xoff=-360),
        land_geometry,
        translate(land_geometry, xoff=360),
    ])
    prepared_land = prep(land_world)

    original_nodes = list(marnet.nodes(data=True))
    original_edges = list(marnet.edges(data=True))
    safe_nodes = set()
    rejected_nodes = 0
    for node, _attrs in original_nodes:
        point = Point(float(node[0]), float(node[1]))
        if prepared_land.intersects(point):
            rejected_nodes += 1
        else:
            safe_nodes.add((float(node[0]), float(node[1])))

    safe_edges = []
    rejected_edges = 0
    for u, v, attrs in original_edges:
        u = (float(u[0]), float(u[1]))
        v = (float(v[0]), float(v[1]))
        if u not in safe_nodes or v not in safe_nodes:
            rejected_edges += 1
            continue

        # Avoid a spurious line across the whole map at the antimeridian.
        vx = v[0]
        if vx - u[0] > 180:
            vx -= 360
        elif vx - u[0] < -180:
            vx += 360
        edge_line = LineString([u, (vx, v[1])])
        if prepared_land.intersects(edge_line):
            rejected_edges += 1
            continue
        safe_edges.append((u, v, dict(attrs)))

    # Keep only vertices that participate in at least one surviving edge;
    # otherwise an isolated nearest KDTree node can make a valid region
    # appear disconnected to Dijkstra.
    connected_nodes = {
        node for u, v, _attrs in safe_edges for node in (u, v)
    }
    safe_graph = type(marnet)()
    for node in sorted(connected_nodes):
        safe_graph.add_node(node)
    for u, v, attrs in safe_edges:
        safe_graph.add_edge(u, v, **attrs)

    kept_edges = len(safe_edges)
    if safe_graph.number_of_edges() == 0:
        raise ValueError(
            "Land screening removed every maritime graph edge; "
            "the supplied network cannot support a land-safe route."
        )

    report = {
        "original_nodes": len(original_nodes),
        "original_edges": len(original_edges),
        "land_nodes_removed": rejected_nodes,
        "land_crossing_edges_removed": rejected_edges,
        "safe_nodes": safe_graph.number_of_nodes(),
        "safe_edges": safe_graph.number_of_edges(),
    }
    return safe_graph, report


def validate_port_approach(
    marnet,
    coordinate,
    land_geometry,
    label,
    max_connector_nm: float = MAX_MARNET_CONNECTOR_NM,
):
    """Choose the nearest *surviving graph node* with a land-free connector.

    Do not use Marnet.kdtree here. SeaRoute's KD-tree may retain nodes from the
    original graph after graph filtering, depending on its adapter/version.
    Enumerating the actual NetworkX graph nodes makes the candidate set match
    the graph Dijkstra will search. The connector is only a geometric
    land-screened snap, not a chart-verified fairway.
    """
    port_xy = (float(coordinate[0]), float(coordinate[1]))
    if land_geometry is None or land_geometry.is_empty or not land_geometry.is_valid:
        raise ValueError(f"{label} port approach cannot be checked without valid land geometry.")

    port_point = Point(port_xy)
    land_world = unary_union([
        translate(land_geometry, xoff=-360),
        land_geometry,
        translate(land_geometry, xoff=360),
    ])
    if port_point.intersects(land_world):
        raise ValueError(
            f"{label} port coordinate {port_xy} intersects land. "
            "A chart-sourced port position and approach geometry are required."
        )

    candidates = []
    for node in marnet.nodes():
        try:
            node_lon, node_lat = float(node[0]), float(node[1])
        except (TypeError, ValueError, IndexError):
            continue
        # Express graph longitudes in the same 360-degree world copy as port.
        while node_lon - port_xy[0] > 180:
            node_lon -= 360
        while node_lon - port_xy[0] < -180:
            node_lon += 360
        node_xy = (node_lon, node_lat)
        distance_nm = haversine_km(port_xy, node_xy) / 1.852
        if distance_nm > max_connector_nm:
            continue
        connector = LineString([port_xy, node_xy])
        if connector.intersects(land_world):
            continue
        candidates.append((distance_nm, node_xy))

    if not candidates:
        raise ValueError(
            f"{label} port {port_xy} has no land-safe connection to a surviving "
            f"maritime graph node within {max_connector_nm:.1f} nm. "
            "A chart-sourced port approach LineString is required; no offshore "
            "coordinate has been guessed."
        )

    candidates.sort(key=lambda item: item[0])
    return candidates[0][1]


MAX_CATALOGUE_PORT_SNAP_NM = 50.0

def resolve_catalogue_port_to_graph_node(marnet, coordinate, label, max_distance_nm: float = MAX_CATALOGUE_PORT_SNAP_NM):
    """Snap a catalogue reference position to the nearest offshore graph node.

    This is a planning-visualization approximation, not a navigable port approach.
    No connector is drawn from a land-based catalogue point to the sea network.
    """
    port_xy = (float(coordinate[0]), float(coordinate[1]))
    candidates = []
    for node in marnet.nodes():
        try:
            lon, lat = float(node[0]), float(node[1])
        except (TypeError, ValueError, IndexError):
            continue
        while lon - port_xy[0] > 180: lon -= 360
        while lon - port_xy[0] < -180: lon += 360
        node_xy = (lon, lat)
        distance_nm = haversine_km(port_xy, node_xy) / 1.852
        if distance_nm <= max_distance_nm:
            candidates.append((distance_nm, node_xy))
    if not candidates:
        raise ValueError(f"{label} port {port_xy} has no surviving maritime graph node within {max_distance_nm:.0f} nm. The local routing network does not cover this port.")
    candidates.sort(key=lambda item: item[0])
    distance_nm, node_xy = candidates[0]
    return {
        "graph_entry": node_xy,
        "catalogue_position": port_xy,
        "catalogue_to_graph_distance_nm": round(distance_nm, 2),
        "status": "approximate_network_entry_not_chart_verified",
        "warning": "The route begins at the nearest surviving offshore network node. No port approach or berth connection is represented.",
    }


def resolve_route_endpoint(marnet, coordinate, label, max_distance_nm: float = MAX_CATALOGUE_PORT_SNAP_NM):
    """Resolve any port reference coordinate to a surviving offshore graph node.

    The catalogue point is never inserted into the route geometry. This avoids
    inventing a port approach connector for both coastal and land-based WPI points.
    """
    return resolve_catalogue_port_to_graph_node(
        marnet, coordinate, label, max_distance_nm=max_distance_nm
    )


PORT_APPROACH_FILE = Path(__file__).resolve().parents[1] / "data" / "port_approaches.geojson"

def resolve_chart_port_approach(port, label, land_geometry, marnet, geojson_path: Path = PORT_APPROACH_FILE):
    """Resolve a catalogue port to an explicitly chart-sourced water approach.

    Registry feature contract: properties include port_code, routing_status=
    'verified', source, source_id, chart_edition, verified_on; geometry is a
    WGS84 LineString running from water_position to graph_entry; water_position
    is stored in properties as [lon, lat]. The final coordinate must match a
    node in the already land-screened routing graph.
    """
    code = str(port.get("code") or "").strip()
    catalogue_xy = (float(port["lon"]), float(port["lat"]))
    if not code:
        raise ValueError(f"{label} port has no stable catalogue code; a chart-sourced approach cannot be matched safely.")
    if not geojson_path.exists():
        raise ValueError(f"{label} port {port.get('name', code)} ({code}) has no chart-sourced approach record. Add a verified record to {geojson_path.name}; catalogue coordinates are not navigable endpoints.")
    payload = json.loads(geojson_path.read_text(encoding="utf-8"))
    if payload.get("type") != "FeatureCollection":
        raise ValueError("Port approach registry must be a GeoJSON FeatureCollection.")
    matches = [f for f in payload.get("features", []) if str((f.get("properties") or {}).get("port_code", "")).strip().casefold() == code.casefold()]
    if len(matches) != 1:
        reason = "no chart-sourced approach record" if not matches else "ambiguous chart-sourced approach records"
        raise ValueError(f"{label} port {port.get('name', code)} ({code}) has {reason}. Exactly one verified record is required.")
    feature = matches[0]
    props = feature.get("properties") or {}
    required = ("source", "source_id", "chart_edition", "verified_on")
    if props.get("routing_status") != "verified" or any(not props.get(k) for k in required):
        raise ValueError(f"{label} port {code} approach record is not fully verified or lacks provenance ({', '.join(required)}).")
    geometry = shape(feature.get("geometry") or {})
    if geometry.geom_type != "LineString" or geometry.is_empty or not geometry.is_valid or len(geometry.coords) < 2:
        raise ValueError(f"{label} port {code} approach geometry must be a valid LineString.")
    coords = [(float(x), float(y)) for x, y, *rest in geometry.coords]
    if any(not (-180 <= x <= 180 and -90 <= y <= 90) for x, y in coords):
        raise ValueError(f"{label} port {code} approach coordinates must be WGS84 lon/lat.")
    water_position = props.get("water_position")
    if not isinstance(water_position, list) or len(water_position) != 2:
        raise ValueError(f"{label} port {code} approach requires a chart-sourced water_position [lon, lat].")
    water_xy = (float(water_position[0]), float(water_position[1]))
    if haversine_km(coords[0], water_xy) > 0.005:
        raise ValueError(f"{label} port {code} approach LineString must begin at its water_position.")
    graph_entry = coords[-1]
    graph_nodes = {(float(n[0]), float(n[1])) for n in marnet.nodes()}
    # Match modulo longitude wrapping, while requiring the actual graph vertex.
    matching_node = next((n for n in graph_nodes if haversine_km(n, graph_entry) <= 0.005), None)
    if matching_node is None:
        raise ValueError(f"{label} port {code} chart approach does not terminate at a surviving maritime graph node.")
    if land_geometry is None or land_geometry.is_empty or not land_geometry.is_valid:
        raise ValueError(f"{label} port {code} approach cannot be checked without valid land geometry.")
    land_world = unary_union([translate(land_geometry, xoff=-360), land_geometry, translate(land_geometry, xoff=360)])
    if Point(water_xy).intersects(land_world) or geometry.intersects(land_world):
        raise ValueError(f"{label} port {code} chart-sourced water position or approach intersects the land screening geometry; manual hydrographic review is required.")
    return {"catalogue_position": catalogue_xy, "water_position": water_xy, "graph_entry": matching_node, "approach_coordinates": coords, "source": str(props["source"]), "source_id": str(props["source_id"]), "chart_edition": str(props["chart_edition"]), "verified_on": str(props["verified_on"])}


def add_verified_waterways(marnet, land_geometry, geojson_path: Path = WATERWAY_FILE):
    """Add only explicitly verified, bidirectional waterway lines to a Marnet graph.

    Required feature properties:
      routing_status='verified', navigable=true, direction='both',
      source, source_id, name.
    Features must be LineStrings in WGS84 lon/lat. Their full geometry must
    pass the generalized land screen. Endpoints must connect to the base
    Marnet within MAX_MARNET_CONNECTOR_NM through a land-free connector.
    Canal centre-lines through generalized land are intentionally rejected
    until an authoritative, separately validated channel corridor is supplied.
    """
    report = {
        "source_file": str(geojson_path),
        "features_seen": 0,
        "features_added": 0,
        "features_rejected": [],
        "edges_added": 0,
    }
    if not geojson_path.exists():
        return report

    payload = json.loads(geojson_path.read_text(encoding="utf-8"))
    if payload.get("type") != "FeatureCollection":
        raise ValueError("Verified waterway data must be a GeoJSON FeatureCollection.")

    for index, feature in enumerate(payload.get("features", [])):
        report["features_seen"] += 1
        props = feature.get("properties") or {}
        label = props.get("name") or f"feature-{index}"
        try:
            if props.get("routing_status") != "verified":
                raise ValueError("routing_status must equal 'verified'.")
            if props.get("navigable") is not True:
                raise ValueError("navigable must be true.")
            if props.get("direction", "both") != "both":
                raise ValueError("Only explicitly bidirectional edges are supported in this graph.")
            if not props.get("source") or not props.get("source_id"):
                raise ValueError("source and source_id provenance are required.")
            if props.get("land_corridor_approved") is True:
                raise ValueError(
                    "Land-corridor exemptions are not supported by this importer; "
                    "canal corridors need a separately reviewed authoritative polygon dataset."
                )

            geometry = shape(feature["geometry"])
            if geometry.geom_type != "LineString" or geometry.is_empty or not geometry.is_valid:
                raise ValueError("Geometry must be a valid LineString.")
            coordinates = [(float(x), float(y)) for x, y, *rest in geometry.coords]
            if len(coordinates) < 2:
                raise ValueError("LineString must contain at least two coordinates.")
            if any(not (-180 <= x <= 180 and -90 <= y <= 90) for x, y in coordinates):
                raise ValueError("Coordinates must be WGS84 longitude/latitude.")

            # Reject any waterway feature whose mapped centre-line crosses the
            # generalized land union. No automatic canal cut-outs are made.
            if land_geometry is not None and geometry.intersects(land_geometry):
                raise ValueError("Waterway centre-line intersects land; authoritative corridor review required.")

            start_node = _connector_to_marnet(
                marnet, coordinates[0], land_geometry, MAX_MARNET_CONNECTOR_NM
            )
            end_node = _connector_to_marnet(
                marnet, coordinates[-1], land_geometry, MAX_MARNET_CONNECTOR_NM
            )

            # Keep every mapped coordinate as a graph node. Add explicit,
            # bidirectional edges weighted by geodesic segment length.
            nodes = [start_node] + coordinates + [end_node]
            compact_nodes = []
            for node in nodes:
                key = (float(node[0]), float(node[1]))
                if not compact_nodes or key != compact_nodes[-1]:
                    compact_nodes.append(key)

            passage = props.get("passage")
            for u, v in zip(compact_nodes[:-1], compact_nodes[1:]):
                if u == v:
                    continue
                weight = haversine_km(u, v)
                attrs = {"weight": weight, "source": str(props["source"]),
                         "source_id": str(props["source_id"]), "waterway": str(props.get("waterway", "fairway"))}
                if passage:
                    attrs["passage"] = str(passage)
                marnet.add_edge(u, v, **attrs)
                report["edges_added"] += 1

            report["features_added"] += 1
        except Exception as exc:
            report["features_rejected"].append({"feature": label, "reason": str(exc)})

    # Port snapping intentionally enumerates the resulting graph nodes rather
    # than trusting the adapter KD-tree. This avoids stale KD-tree entries after
    # filtering and keeps the selected snap node inside the actual route graph.
    return report


def build_extended_marnet(
    searoute_module,
    land_geometry,
    geojson_path: Path = WATERWAY_FILE,
    backend: str = "networkx",
):
    """Build a land-screened SeaRoute Marnet and append validated waterway edges."""
    # setup_M is lru-cached by SeaRoute. Build a separate filtered graph so
    # the cached source graph remains untouched across app initializations.
    base = searoute_module.setup_M(backend=backend)
    extended, screening_report = build_land_safe_marnet(base, land_geometry)
    report = add_verified_waterways(extended, land_geometry, geojson_path)
    report["base_graph_screening"] = screening_report
    return extended, report
