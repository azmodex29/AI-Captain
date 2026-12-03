import json
import searoute as sr

from pathlib import Path

from shapely.affinity import translate
from shapely.geometry import Point, shape
from shapely.ops import nearest_points, unary_union

from backend.app.land_validation import validate_line_avoids_land


def inspect_intersections(line, land):
    # Support SeaRoute's continuous longitudes by including
    # translated copies of the land geometry.
    land_world = unary_union([
        translate(land, xoff=-360),
        land,
        translate(land, xoff=360),
    ])

    intersection = line.intersection(land_world)

    print("Combined land intersection:", not intersection.is_empty)

    if intersection.is_empty:
        return

    parts = (
        list(intersection.geoms)
        if hasattr(intersection, "geoms")
        else [intersection]
    )

    for index, part in enumerate(parts, start=1):
        print(f"\nIntersection {index}:")
        print("Type:", part.geom_type)
        print("Length:", part.length)

        if part.geom_type in ("LineString", "LinearRing"):
            print("Intersection coordinates:")
            for coord in list(part.coords)[:10]:
                print(coord)
        elif part.geom_type == "Point":
            print("Location:", part.wkt)

        nearest_land_point, nearest_route_point = nearest_points(part, line)
        print("Nearest route point:", nearest_route_point.wkt)
        print("Nearest land point:", nearest_land_point.wkt)

land_file = Path("backend/data/land_union.geojson")
land_data = json.loads(land_file.read_text(encoding="utf-8"))
land = shape(land_data["geometry"])

routes = {
    "Mumbai-Singapore": (
        [72.95, 18.95],
        [103.84, 1.26]
    ),
    "Mumbai-New York": (
        [72.95, 18.95],
        [-74.01, 40.70]
    ),
    "Singapore-New York": (
        [103.84, 1.26],
        [-74.01, 40.70]
    ),
}

print("SeaRoute version:", sr.__version__)
print("Land geometry valid:", land.is_valid)
print("Land geometry type:", land.geom_type)

for name, (origin, destination) in routes.items():
    print("\n" + "=" * 60)
    print("ROUTE:", name)

    try:
        result = sr.searoute(
            origin,
            destination,
            units="naut",
            append_orig_dest=False,
            return_passages=True,
            algorithm="astar",
            restrictions=["suez"]
        )

        line = shape(result["geometry"])

        print("Longitude range:", min(x for x, y in line.coords),
            max(x for x, y in line.coords))

        inspect_intersections(line, land)

        # Natural Earth is normally represented in -180..180.
        # Test translated copies of the land geometry against continuous route coordinates.
        land_copies = [
            translate(land, xoff=-360),
            land,
            translate(land, xoff=360),
        ]

        for shift, candidate_land in zip((-360, 0, 360), land_copies):
            intersection = line.intersection(candidate_land)
            print(
                f"Land copy shifted {shift:+} degrees:",
                "intersects =", not intersection.is_empty,
                "intersection type =", intersection.geom_type,
                "intersection =", intersection.wkt[:500] if not intersection.is_empty else "None",
            )
        print("Route geometry valid:", line.is_valid)
        print("Route coordinates:", len(line.coords))
        print("SeaRoute distance:", result["properties"].get("length"))
        print("Passages:", result["properties"].get("passages"))

        intersection = line.intersection(land)

        print("First 5 route coordinates:")
        for point in list(line.coords)[:5]:
            print(point)

        print("Last 5 route coordinates:")
        for point in list(line.coords)[-5:]:
            print(point)

        print("Coordinates near intersection:")
        for point in line.coords:
            from shapely.geometry import Point

            p = Point(point)

            if p.distance(intersection) < 0.05:
                print(point)

        print("Intersects land:", line.intersects(land))
        print("Intersection type:", intersection.geom_type)
        print("Intersection length:", intersection.length)

        if not intersection.is_empty:
            print("Intersection location:", intersection.representative_point().wkt)

        print(
            "Passes longitude-aware 250m screening:",
            validate_line_avoids_land(line, land, 250)
        )

    except Exception as error:
        print("ROUTE ERROR:", repr(error))
