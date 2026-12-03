from shapely.geometry import LineString, box

from backend.app.land_validation import validate_line_avoids_land


def test_route_crossing_land_is_rejected():
    land = box(1.0, -1.0, 2.0, 1.0)
    route = LineString([(0.0, 0.0), (3.0, 0.0)])
    assert validate_line_avoids_land(route, land, 0) is False


def test_route_inside_coastal_buffer_is_rejected():
    land = box(1.0, -1.0, 2.0, 1.0)
    route = LineString([(1.5, 1.001), (1.5, 3.0)])
    assert validate_line_avoids_land(route, land, 250) is False


def test_open_ocean_route_is_accepted_by_geometry_screen():
    land = box(1.0, -1.0, 2.0, 1.0)
    route = LineString([(-10.0, 10.0), (-5.0, 11.0), (0.0, 12.0)])
    assert validate_line_avoids_land(route, land, 250) is True


def test_continuous_longitude_route_detects_land_across_antimeridian():
    # Land is stored around -179 degrees; route uses continuous 181 degrees.
    land = box(-179.0, -1.0, -178.0, 1.0)
    route = LineString([(170.0, 0.0), (190.0, 0.0)])
    assert validate_line_avoids_land(route, land, 0) is False


def test_continuous_longitude_ocean_route_is_not_rejected_by_wrong_world_copy():
    land = box(-179.0, -1.0, -178.0, 1.0)
    route = LineString([(170.0, 10.0), (190.0, 10.0)])
    assert validate_line_avoids_land(route, land, 0) is True


def test_route_near_land_in_shifted_world_is_rejected_by_buffer():
    land = box(-179.0, -1.0, -178.0, 1.0)
    route = LineString([(180.0, 1.001), (181.0, 1.001)])
    assert validate_line_avoids_land(route, land, 250) is False


def test_invalid_or_out_of_range_route_is_rejected():
    land = box(1.0, -1.0, 2.0, 1.0)
    route = LineString([(0.0, 91.0), (3.0, 91.0)])
    assert validate_line_avoids_land(route, land, 0) is False
