# Verified waterway extension format

Place reviewed GeoJSON features in `verified_waterways.geojson`.

Each feature must be a `LineString` in WGS84 longitude/latitude and have these properties:

```json
{
  "name": "Example open-water fairway",
  "routing_status": "verified",
  "navigable": true,
  "direction": "both",
  "source": "Official authority or reviewed dataset",
  "source_id": "Stable feature identifier",
  "waterway": "fairway",
  "passage": "suez"
}
```

Rules:
- `routing_status` must be exactly `verified`.
- `navigable` must be boolean `true`.
- `direction` must be `both` for this release. The SeaRoute Marnet graph is undirected; one-way support is not silently approximated.
- `source` and `source_id` are mandatory provenance.
- Every coordinate must be WGS84 lon/lat.
- The whole line must pass the generalized land screen.
- Both endpoints must connect to a base Marnet node within 2 nautical miles, using a connector that does not intersect the land geometry.
- The importer rejects centre-lines that cross generalized land. Do not mark canal lines as verified to bypass this check. Canal routes through land require authoritative water corridor polygons and a separately reviewed land-corridor validation design.

OpenStreetMap's `waterway=canal` tag alone is not proof that a route is navigable by a seagoing merchant vessel. Check ship access and vessel limits (draught, beam, air draft, length, lock dimensions, opening restrictions) before preparing a feature. The importer does not yet evaluate all these attributes.

This file ships empty intentionally. No route data is fabricated or implied to be approved.
