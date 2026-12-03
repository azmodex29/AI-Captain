# Chart-sourced port approach registry

`port_approaches.geojson` is the authoritative input for ports whose World Port
Index catalogue coordinate lies on land. It intentionally ships empty: no
port approach coordinate or channel geometry is fabricated.

Add exactly one Feature per affected WPI `code` (for example, `WPI-<INDEX_NO>`)
only after reviewing a current official ENC or port-authority hydrographic
source. Each feature must be a GeoJSON `LineString` in WGS84 longitude/latitude
that runs from the verified water-side port position to a node in the
land-screened maritime graph.

Required properties:

- `port_code`: exact `code` returned by `/api/ports`.
- `routing_status`: exactly `verified`.
- `source`: issuing hydrographic office or port authority.
- `source_id`: chart number, ENC cell, official feature identifier, or dataset
  identifier sufficient to retrieve the source.
- `chart_edition`: chart/ENC edition or update identifier.
- `verified_on`: ISO date on which the geometry was checked.
- `water_position`: `[longitude, latitude]` of the verified water-side endpoint;
  it must match the first LineString coordinate.

The final LineString coordinate must be within 0.02 km of a surviving node in
the current maritime graph. The full line and water position must pass the
installed land geometry check. Ambiguous, missing, stale, malformed, or
unprovenanced records are rejected. Do not use a WPI point as a water position
unless the chart source verifies it as such.

This registry is a port-approach input for planning visualization. It does not
replace official ENC display, bathymetry, vessel draft/UKC, tide, pilotage,
traffic separation, temporary notices, or the master/pilot's navigation duties.
