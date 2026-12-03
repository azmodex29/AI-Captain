from __future__ import annotations

import math

from shapely.affinity import translate
from shapely.geometry import LineString
from shapely.ops import nearest_points, unary_union


def _land_copies_overlapping_route(route_line: LineString, land_geometry):
    """Return land copies shifted by 360 degrees that overlap route longitudes.

    SeaRoute may emit continuous longitudes (for example 181..306) rather
    than wrapping every coordinate into [-180, 180]. Natural Earth data is
    normally stored in [-180, 180], so compare the route against every
    translated land copy whose bounds overlap the route.
    """
    min_x, _, max_x, _ = route_line.bounds
    land_min_x, _, land_max_x, _ = land_geometry.bounds

    first_shift = math.floor((min_x - land_max_x) / 360)
    last_shift = math.ceil((max_x - land_min_x) / 360)

    copies = [
        translate(land_geometry, xoff=360 * shift)
        for shift in range(first_shift, last_shift + 1)
    ]
    return unary_union(copies)


def validate_line_avoids_land(
    route_line: LineString,
    land_geometry,
    safety_buffer_m: float,
) -> bool:
    """Screen a route against longitude-aware land geometry and a coarse buffer.

    This is a global, small-scale screening check, not chart-grade clearance.
    The buffer is approximated in angular coordinates using the route's
    maximum absolute latitude. It is intentionally conservative near the
    poles and must not be interpreted as a navigational safety guarantee.
    """
    if route_line is None or route_line.is_empty or not route_line.is_valid:
        return False
    if land_geometry is None or land_geometry.is_empty or not land_geometry.is_valid:
        return False
    if not math.isfinite(safety_buffer_m) or safety_buffer_m < 0:
        return False

    coordinates = list(route_line.coords)
    if len(coordinates) < 2:
        return False

    for coordinate in coordinates:
        if len(coordinate) < 2:
            return False
        lon, lat = coordinate[:2]
        if not math.isfinite(lon) or not math.isfinite(lat):
            return False
        if lat < -90 or lat > 90:
            return False

    land_world = _land_copies_overlapping_route(route_line, land_geometry)

    if safety_buffer_m:
        max_abs_lat = max(abs(coord[1]) for coord in coordinates)
        longitude_scale = max(0.15, math.cos(math.radians(max_abs_lat)))
        lat_buffer_degrees = safety_buffer_m / 111_320.0
        lon_buffer_degrees = lat_buffer_degrees / longitude_scale
        # A square-cap buffer is deliberately conservative for screening.
        buffered_land = land_world.buffer(max(lat_buffer_degrees, lon_buffer_degrees))
    else:
        buffered_land = land_world

    return not route_line.intersects(buffered_land)



def inspect_land_conflict(route_line: LineString, land_geometry, safety_buffer_m: float = 0):
    """Return actionable geometry diagnostics for a rejected candidate."""
    if route_line is None or route_line.is_empty or land_geometry is None or land_geometry.is_empty:
        return {"conflict": True, "reason": "Missing or empty route/land geometry."}

    land_world = _land_copies_overlapping_route(route_line, land_geometry)
    exact_intersection = route_line.intersection(land_world)
    nearest_route, nearest_land = nearest_points(route_line, land_world)

    # Keep coordinates concise so API error payloads remain manageable.
    intersection_coords = []
    if not exact_intersection.is_empty:
        if hasattr(exact_intersection, "geoms"):
            for geom in list(exact_intersection.geoms)[:5]:
                if hasattr(geom, "coords"):
                    intersection_coords.extend(list(geom.coords)[:3])
        elif hasattr(exact_intersection, "coords"):
            intersection_coords = list(exact_intersection.coords)[:10]

    return {
        "conflict": bool(route_line.intersects(land_world)),
        "buffer_only_rejection": (
            not route_line.intersects(land_world)
            and not validate_line_avoids_land(route_line, land_geometry, safety_buffer_m)
        ),
        "intersection_type": exact_intersection.geom_type if not exact_intersection.is_empty else None,
        "intersection_coordinates": [
            [round(float(x), 6), round(float(y), 6)]
            for x, y in intersection_coords[:10]
        ],
        "nearest_route_point": [round(nearest_route.x, 6), round(nearest_route.y, 6)],
        "nearest_land_point": [round(nearest_land.x, 6), round(nearest_land.y, 6)],
        "distance_to_land_degrees": round(route_line.distance(land_world), 8),
        "safety_buffer_m": float(safety_buffer_m),
    }
