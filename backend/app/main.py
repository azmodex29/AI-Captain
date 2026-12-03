from __future__ import annotations

import json
import os
import time
from threading import RLock
from pathlib import Path
from typing import Any

import httpx
import searoute as sr
from dotenv import load_dotenv
from fastapi import FastAPI, HTTPException, Query
from fastapi.middleware.cors import CORSMiddleware
from pydantic import BaseModel, Field
from shapely.affinity import translate
from shapely.geometry import LineString, Point, shape
from shapely.ops import unary_union
from backend.app.land_validation import inspect_land_conflict, validate_line_avoids_land
from backend.app.maritime_graph import (
    WATERWAY_FILE,
    build_extended_marnet,
    resolve_route_endpoint,
)

ROOT = Path(__file__).resolve().parents[1]
DATA_DIR = ROOT / "data"
LAND_FILE = DATA_DIR / "land_union.geojson"
PORT_CACHE = DATA_DIR / "ports_cache.json"
PORTS_URL = (
    "https://services9.arcgis.com/j1CY4yzWfwptbTWN/"
    "arcgis/rest/services/WorldPortIndex_WFL1/FeatureServer/0/query"
)
PORT_CACHE_TTL = 24 * 60 * 60
load_dotenv(ROOT.parent / ".env")
load_dotenv(ROOT / ".env")

app = FastAPI(title="AI Captain Geospatial API", version="0.5.6")
_configured_origins = [
    origin.strip().rstrip("/")
    for origin in os.getenv("CORS_ORIGINS", "").split(",")
    if origin.strip()
]
_local_origins = ["http://localhost:5173", "http://127.0.0.1:5173"]
app.add_middleware(
    CORSMiddleware,
    allow_origins=sorted(set(_local_origins + _configured_origins)),
    allow_credentials=True,
    allow_methods=["*"],
    allow_headers=["*"],
)

_land_geometry = None
_ports_cache: dict[str, Any] = {"loaded_at": 0, "items": []}
_extended_marnet = None
_waterway_import_report: dict[str, Any] | None = None
_route_graph_lock = RLock()
_ROUTE_BACKEND = "networkx"
_ROUTE_ALGORITHM = "dijkstra"
_ROUTE_CACHE_TTL_SECONDS = 6 * 60 * 60
_route_cache: dict[str, tuple[float, dict[str, Any]]] = {}


def get_extended_marnet(land_geometry):
    global _extended_marnet, _waterway_import_report
    if _extended_marnet is None:
        _extended_marnet, _waterway_import_report = build_extended_marnet(
            sr, land_geometry, WATERWAY_FILE, backend=_ROUTE_BACKEND
        )
    return _extended_marnet, _waterway_import_report or {}


class RouteRequest(BaseModel):
    source: dict[str, Any]
    destination: dict[str, Any]
    safety_buffer_m: float = Field(default=250, ge=0, le=5000)


def load_land():
    global _land_geometry
    if _land_geometry is not None:
        return _land_geometry
    if not LAND_FILE.exists():
        raise HTTPException(
            status_code=503,
            detail=(
                "Land geometry is not installed. Run "
                "`python backend/scripts/download_geodata.py` first."
            ),
        )
    data = json.loads(LAND_FILE.read_text(encoding="utf-8"))
    _land_geometry = shape(data["geometry"])
    return _land_geometry


async def fetch_world_ports() -> list[dict[str, Any]]:
    if _ports_cache["items"] and time.time() - _ports_cache["loaded_at"] < PORT_CACHE_TTL:
        return _ports_cache["items"]

    if PORT_CACHE.exists():
        try:
            cached = json.loads(PORT_CACHE.read_text(encoding="utf-8"))
            if time.time() - cached["loaded_at"] < PORT_CACHE_TTL:
                _ports_cache.update(cached)
                return _ports_cache["items"]
        except (ValueError, KeyError, OSError):
            pass

    items: list[dict[str, Any]] = []
    offset = 0
    page_size = 2000
    params = {
        "where": "1=1",
        "outFields": "OBJECTID,INDEX_NO,PORT_NAME,COUNTRY,LATITUDE,LONGITUDE",
        "returnGeometry": "true",
        "outSR": "4326",
        "f": "geojson",
        "orderByFields": "PORT_NAME",
        "resultRecordCount": str(page_size),
    }
    async with httpx.AsyncClient(timeout=45) as client:
        while True:
            page_params = {**params, "resultOffset": str(offset)}
            response = await client.get(PORTS_URL, params=page_params)
            response.raise_for_status()
            payload = response.json()
            features = payload.get("features", [])
            for feature in features:
                props = feature.get("properties") or {}
                coords = (feature.get("geometry") or {}).get("coordinates") or []
                if len(coords) < 2:
                    continue
                lon, lat = coords[0], coords[1]
                name = str(props.get("PORT_NAME") or "").strip()
                if not name:
                    continue
                country = str(props.get("COUNTRY") or "").strip()
                index_no = props.get("INDEX_NO") or props.get("OBJECTID")
                items.append({
                    "name": name.title(),
                    "country": country,
                    "code": f"WPI-{index_no}" if index_no is not None else "",
                    "lat": float(lat),
                    "lon": float(lon),
                    "source": "NGA World Port Index",
                })
            if len(features) < page_size:
                break
            offset += len(features)
            if offset > 50000:
                break

    # Deduplicate by normalized name/country and rounded coordinate.
    deduped: dict[tuple, dict[str, Any]] = {}
    for item in items:
        key = (
            item["name"].casefold(), item["country"].casefold(),
            round(item["lat"], 4), round(item["lon"], 4),
        )
        deduped[key] = item
    items = sorted(deduped.values(), key=lambda p: (p["name"], p["country"]))
    _ports_cache.update({"loaded_at": time.time(), "items": items})
    PORT_CACHE.write_text(
        json.dumps({"loaded_at": time.time(), "items": items}, ensure_ascii=False),
        encoding="utf-8",
    )
    return items


@app.get("/api/health")
async def health():
    return {
        "status": "ok",
        "land_geometry_installed": LAND_FILE.exists(),
        "port_catalogue_cached": bool(_ports_cache["items"] or PORT_CACHE.exists()),
    }


@app.get("/api/routing/network-status")
def routing_network_status():
    try:
        land = load_land()
        graph, report = get_extended_marnet(land)
    except Exception as exc:
        raise HTTPException(
            status_code=503,
            detail=f"Maritime graph initialization failed: {type(exc).__name__}: {exc}",
        ) from exc
    return {
        "engine": "Land-screened SeaRoute Marnet + curated verified waterway extensions",
        "graph_backend": _ROUTE_BACKEND,
        "shortest_path_algorithm": _ROUTE_ALGORITHM,
        "igraph_available": __import__("importlib").util.find_spec("igraph") is not None,
        "selected_graph_backend": _ROUTE_BACKEND,
        "base_graph_nodes": graph.number_of_nodes(),
        "base_graph_edges": graph.number_of_edges(),
        "land_screened_graph_nodes": graph.number_of_nodes(),
        "land_screened_graph_edges": graph.number_of_edges(),
        "waterway_import": report,
        "land_graph_screening": report.get("base_graph_screening", {}),
        "waterway_file_exists": WATERWAY_FILE.exists(),
        "waterway_file": str(WATERWAY_FILE),
        "limitations": [
            "Only explicitly verified, bidirectional LineString waterways are imported.",
            "A waterway is rejected if its centre-line intersects generalized land.",
            "Canal corridors through land require separately reviewed authoritative corridor data.",
            "Port connectors are selected from surviving graph nodes and checked against land; they are not chart-verified fairways.",
            "Catalogue positions intersecting land require exactly one provenance-complete chart-sourced approach record in backend/data/port_approaches.geojson.",
            "A chart approach LineString must connect a chart-sourced water_position to a surviving graph node and pass land screening.",
            "This is planning visualization, not chart-grade navigation."
        ],
    }


@app.get("/api/ports")
async def search_ports(q: str = Query(default="", max_length=120), limit: int = Query(default=30, ge=1, le=100)):
    try:
        ports = await fetch_world_ports()
    except Exception as exc:
        raise HTTPException(status_code=502, detail=f"World port catalogue unavailable: {exc}") from exc
    needle = q.strip().casefold()
    if needle:
        matches = [
            p for p in ports
            if needle in p["name"].casefold()
            or needle in p["country"].casefold()
            or needle in p["code"].casefold()
        ]
    else:
        matches = ports
    return {"count": len(matches), "items": matches[:limit], "source": "NGA World Port Index"}


@app.get("/api/intelligence/piracy")
async def piracy_intelligence():
    """Server-side normalized feed proxy; credentials stay out of the browser."""
    feed_url = os.getenv("PIRACY_FEED_URL", "").strip()
    api_key = os.getenv("PIRACY_FEED_API_KEY", "").strip()
    if not feed_url:
        return {"configured": False, "updatedAt": None, "features": []}

    headers = {"Accept": "application/geo+json, application/json"}
    if api_key:
        headers["Authorization"] = f"Bearer {api_key}"
    try:
        async with httpx.AsyncClient(timeout=30, follow_redirects=True) as client:
            response = await client.get(feed_url, headers=headers)
            response.raise_for_status()
            payload = response.json()
    except Exception as exc:
        raise HTTPException(status_code=502, detail=f"Piracy intelligence provider unavailable: {exc}") from exc

    features = payload.get("features", []) if isinstance(payload, dict) else []
    return {
        "configured": True,
        "updatedAt": payload.get("updatedAt") if isinstance(payload, dict) else None,
        "features": features,
    }



def _haversine_nm(a, b):
    """Great-circle distance between WGS84 lon/lat points, in nautical miles."""
    import math

    lon1, lat1 = map(math.radians, a)
    lon2, lat2 = map(math.radians, b)
    dlon, dlat = lon2 - lon1, lat2 - lat1
    h = math.sin(dlat / 2) ** 2 + math.cos(lat1) * math.cos(lat2) * math.sin(dlon / 2) ** 2
    return 3440.065 * 2 * math.asin(min(1.0, math.sqrt(h)))


def _longitude_near(longitude, reference):
    """Represent a longitude in the world copy nearest a route endpoint."""
    value = float(longitude)
    while value - reference > 180:
        value -= 360
    while value - reference < -180:
        value += 360
    return value


def _route_candidate(origin, destination, restrictions=(), include_ports=False, marnet=None):
    """Small, testable adapter around SeaRoute with immutable coordinate tuples."""
    kwargs = {
        "units": "naut",
        "append_orig_dest": False,
        "return_passages": True,
        "restrictions": list(restrictions) if restrictions else ["northwest"],
        "algorithm": _ROUTE_ALGORITHM,
        "backend": _ROUTE_BACKEND,
    }
    if include_ports:
        kwargs["include_ports"] = True
        kwargs["port_params"] = {"only_terminals": True}
    if marnet is not None:
        kwargs["M"] = marnet
    return sr.searoute(tuple(origin), tuple(destination), **kwargs)


# Use one bounded NetworkX/Dijkstra search per request. The graph is filtered
# before search; endpoint snapping is resolved against surviving graph nodes.
def _route_cache_key(start, end, safety_buffer_m):
    payload = {
        "source": [round(start[0], 5), round(start[1], 5)],
        "destination": [round(end[0], 5), round(end[1], 5)],
        "safety_buffer_m": round(float(safety_buffer_m), 1),
        "backend": _ROUTE_BACKEND,
        "algorithm": _ROUTE_ALGORITHM,
        "graph_version": "networkx-land-screened-marnet-all-endpoints-offshore-snap-v6",
    }
    return json.dumps(payload, sort_keys=True, separators=(",", ":"))


def _cached_route(key):
    cached = _route_cache.get(key)
    if not cached:
        return None
    created_at, value = cached
    if time.time() - created_at > _ROUTE_CACHE_TTL_SECONDS:
        _route_cache.pop(key, None)
        return None
    return value


def _store_route(key, value):
    # Small bounded in-memory cache; evict oldest entries first.
    if len(_route_cache) >= 256:
        oldest_key = min(_route_cache, key=lambda item: _route_cache[item][0])
        _route_cache.pop(oldest_key, None)
    _route_cache[key] = (time.time(), value)


@app.post("/api/route")
def calculate_route(request: RouteRequest):
    source = request.source
    destination = request.destination
    try:
        start = (float(source["lon"]), float(source["lat"]))
        end = (float(destination["lon"]), float(destination["lat"]))
    except (KeyError, TypeError, ValueError) as exc:
        raise HTTPException(status_code=422, detail="Both ports require numeric lon and lat.") from exc

    if start == end:
        raise HTTPException(status_code=422, detail="Source and destination ports must be different.")
    if not (-180 <= start[0] <= 180 and -180 <= end[0] <= 180
            and -90 <= start[1] <= 90 and -90 <= end[1] <= 90):
        raise HTTPException(status_code=422, detail="Port coordinates must use WGS84 lon/lat ranges.")

    cache_key = _route_cache_key(start, end, request.safety_buffer_m)
    cached = _cached_route(cache_key)
    if cached is not None:
        response = dict(cached)
        response["properties"] = {**cached["properties"], "cache": "hit"}
        return response

    try:
        land = load_land()
        graph, graph_report = get_extended_marnet(land)
    except HTTPException:
        raise
    except Exception as exc:
        raise HTTPException(
            status_code=503,
            detail=(
                "Maritime graph initialization failed: "
                f"{type(exc).__name__}: {exc}. Check the backend startup console."
            ),
        ) from exc

    try:
        land_world = unary_union([translate(land, xoff=-360), land, translate(land, xoff=360)])

        # WPI positions are reference coordinates, not guaranteed vessel-entry
        # points. Resolve BOTH endpoints to actual surviving offshore graph nodes.
        # Never append raw catalogue coordinates or fabricate a port connector.
        source_approach = resolve_route_endpoint(graph, start, "Source")
        destination_approach = resolve_route_endpoint(graph, end, "Destination")
        source_snap = source_approach["graph_entry"]
        destination_snap = destination_approach["graph_entry"]
    except (ValueError, KeyError, TypeError) as exc:
        raise HTTPException(status_code=422, detail=str(exc)) from exc

    try:
        # Search from the exact safe graph nodes selected above. Passing the
        # raw port coordinates would make SeaRoute perform another implicit
        # KD-tree snap, potentially selecting a node removed by land screening.
        with _route_graph_lock:
            feature = _route_candidate(
                source_snap, destination_snap,
                restrictions=("northwest",), marnet=graph
            )
    except ImportError as exc:
        raise HTTPException(
            status_code=503,
            detail=(
                "The selected routing backend is unavailable. Run "
                "`python -m pip install -r backend/requirements.txt` and restart the backend."
            ),
        ) from exc
    except Exception as exc:
        raise HTTPException(
            status_code=422,
            detail=f"Maritime graph search failed: {type(exc).__name__}: {exc}",
        ) from exc

    features = feature if isinstance(feature, list) else [feature]
    rejected = []
    valid_candidates = []
    for item in features:
        try:
            line = shape(item["geometry"])
            if not isinstance(line, LineString) or line.is_empty or not line.is_valid:
                rejected.append("Invalid route geometry.")
                continue

            # SeaRoute returns the path between the exact offshore graph nodes.
            # Catalogue reference coordinates are deliberately not reattached:
            # doing so would invent an unverified port-to-network connector.
            route_coords = list(line.coords)
            if (
                _haversine_nm(route_coords[0][:2], source_snap) > 0.01
                or _haversine_nm(route_coords[-1][:2], destination_snap) > 0.01
            ):
                rejected.append("Route endpoints do not match the land-checked port snap nodes.")
                continue
            if tuple(route_coords[0][:2]) != tuple(source_snap[:2]):
                rejected.append("Route start does not match the selected offshore source graph node.")
                continue
            if tuple(route_coords[-1][:2]) != tuple(destination_snap[:2]):
                rejected.append("Route end does not match the selected offshore destination graph node.")
                continue
            line = LineString(route_coords)
            item["geometry"]["coordinates"] = [list(point) for point in route_coords]

            if not validate_line_avoids_land(line, land, request.safety_buffer_m):
                rejected.append({
                    "reason": "Candidate intersects generalized land/coastal buffer.",
                    "diagnostics": inspect_land_conflict(line, land, request.safety_buffer_m),
                })
                continue
            props = dict(item.get("properties") or {})
            distance = sum(
                _haversine_nm(a[:2], b[:2])
                for a, b in zip(route_coords[:-1], route_coords[1:])
            )
            if not distance > 0:
                rejected.append("Candidate has no valid route distance.")
                continue
            valid_candidates.append((distance, item))
        except Exception as exc:
            rejected.append(f"Candidate validation error: {type(exc).__name__}: {exc}")

    if not valid_candidates:
        detail = (
            "The maritime graph returned a candidate, but it failed land/coastal-buffer screening. "
            "No route was drawn. This is not evidence that no navigable route exists; "
            "it means the current graph/shoreline combination could not produce a candidate "
            "that passes this screening."
        )
        if rejected:
            detail += " Rejection diagnostics: " + json.dumps(rejected[:3], separators=(",", ":"))
        detail += (
            f" Verified waterway features loaded: {graph_report.get('features_added', 0)}. "
            f"Land-screened graph removed "
            f"{(graph_report.get('base_graph_screening') or {}).get('land_crossing_edges_removed', 0)} "
            "land-crossing edges."
        )
        raise HTTPException(status_code=422, detail=detail)

    distance, selected = min(valid_candidates, key=lambda row: row[0])
    properties = dict(selected.get("properties") or {})
    properties["length"] = round(float(distance), 3)
    properties["units"] = "nautical"
    properties.update({
        "routing_engine": "SeaRoute Marnet with NetworkX backend",
        "graph_backend": _ROUTE_BACKEND,
        "shortest_path_algorithm": _ROUTE_ALGORITHM,
        "candidate_profiles_attempted": 1,
        "candidate_profiles_passed": 1,
        "custom_waterway_features_seen": graph_report.get("features_seen", 0),
        "custom_waterway_features_added": graph_report.get("features_added", 0),
        "land_validation": "passed",
        "land_validation_method": "pre-search land-crossing graph-edge removal, nearest surviving offshore graph-node endpoint selection, and longitude-aware final land/coastal-buffer screening",
        "port_approach_method": "all catalogue positions snap to the nearest surviving offshore graph node within 50 nm; raw port coordinates and fabricated connectors are excluded; not chart-verified",
        "source_approach": (source_approach if source_approach else {"status": "geometric_water_snap_not_chart_verified"}),
        "destination_approach": (destination_approach if destination_approach else {"status": "geometric_water_snap_not_chart_verified"}),
        "land_dataset": "Natural Earth 1:10m land + minor islands",
        "safety_buffer_m": request.safety_buffer_m,
        "cache": "miss",
        "route_status": "candidate_passed_generalized_land_screen",
        "route_endpoint_scope": "offshore maritime-network entry points; port berth and approach legs are not modelled",
        "warning": (
            "Planning visualization only. Passing generalized land screening is not "
            "proof of navigability. Port approaches, fairways, ENC, bathymetry, draught, "
            "under-keel clearance, traffic separation schemes, closures, tides and "
            "vessel-specific restrictions are not comprehensively modelled."
        ),
    })
    response = {"type": "Feature", "geometry": selected["geometry"], "properties": properties}
    _store_route(cache_key, response)
    return response
