# Routing integrity notes (Milestone 5.4)

## What changed

- The SeaRoute base graph is screened before Dijkstra runs. Nodes on the supplied
  Natural Earth land geometry and edges intersecting land are excluded.
- Only vertices belonging to surviving edges are retained in the graph KDTree.
  This avoids snapping ports to isolated nodes that cannot participate in a route.
- Source and destination snap connectors are checked against land. The backend
  rejects an approach that crosses the supplied land geometry instead of
  silently drawing a route from an unrelated offshore node.
- The checked port connectors are reattached to the returned route geometry,
  and the reported nautical-mile length is recalculated for the full
  port-to-port line rather than only the snapped graph segment.
- The final route is still checked against exact land geometry and the configured
  coastal safety buffer.
- Rejection responses include structured intersection coordinates and nearest
  route/land points when a candidate reaches final screening.
- The route-cache graph version was incremented so pre-screening cached routes
  cannot be reused.
- The missing `_route_candidate` and `_haversine_nm` helpers referenced by the
  existing test module have been restored.

## What this does not solve

The included SeaRoute graph is a generalized visualization network. It is not a
hydrographic ENC, and the bundled `verified_waterways.geojson` currently has no
features. This change removes graph edges that visibly cross the supplied land
polygons; it does not create missing fairways, port approach channels, canals,
traffic separation schemes, or vessel-specific restrictions.

All catalogue port coordinates, whether they fall on land or water, are treated
as reference positions rather than exact SeaRoute graph vertices. The planning
workflow resolves both endpoints to the nearest surviving offshore SeaRoute graph
node within 50 nautical miles. The raw catalogue coordinate is never appended to
the route geometry, and no port connector is fabricated. The selected node and
the offset from the catalogue position are recorded with an explicit
`approximate_network_entry_not_chart_verified` status. If the local graph has no
node within that radius, the request is rejected. This makes the ocean-route
planning visualization usable without inventing berth or fairway geometry, but
the actual port approach leg is not represented.

Passing the geometric screen is not proof of navigability. Do not use this
application for real-world vessel navigation, voyage execution, or safety-critical
decisions. Those require current official ENCs, notices to mariners, bathymetry,
under-keel clearance, draught, tide, weather, traffic schemes, closures, and
vessel-specific constraints.

## Verification performed for this source package

- Backend unit tests: 12 passed, 2 skipped because the QA runtime did not have
  SeaRoute installed. The skipped tests exercise SeaRoute-dependent integration.
- Python `compileall`: passed.
- The bundled SeaRoute 1.6.2 graph data was independently counted against the
  bundled land geometry: 9,733 source nodes and 31,990 directed edges; the
  screening logic retained 9,353 land-clear nodes and 30,568 edges in the
  offline geometry analysis. This is a geometry-level estimate, not a live
  igraph route execution.
- Frontend dependency installation did not complete within the QA time limit;
  no frontend build claim is made.


## Port endpoint integrity (Milestone 5.4.3)

The UI no longer offers the bundled approximate city-centre coordinates as route endpoints. It requires a matching record from the backend World Port Index catalogue. WPI locations are port reference points, not berth positions or navigational instructions; a selected point must still pass the land-screened approach check.

The backend enumerates the actual nodes remaining in the land-screened NetworkX graph. It does not trust the SeaRoute KD-tree for port snapping, because an adapter may retain a stale index after graph filtering. It selects the nearest candidate whose straight connector is land-free and no longer than 2 nautical miles. The ocean route is then calculated from those exact graph nodes, avoiding a second implicit snap.

If no candidate qualifies, the API rejects the request and requires a port-specific approach derived from an authoritative, current nautical chart/ENC. No offshore coordinate is inferred or fabricated. A land-screened straight connector is not equivalent to a chart-verified fairway, and this application remains a planning visualization rather than an ECDIS or navigational safety system.

## Chart-sourced port approach registry (5.5)

Ports whose WPI reference coordinate intersects land are no longer treated as
navigable endpoints. The backend looks up exactly one record by the WPI `code`
in `backend/data/port_approaches.geojson`. A record must include a verified
water position, a LineString to a surviving land-screened graph node, and
source/chart provenance (`source`, `source_id`, `chart_edition`, `verified_on`).
The approach geometry is prepended/appended to the ocean-network path and the
combined route is screened again. Missing or ambiguous records return HTTP 422
with the affected port code. The registry intentionally contains no fabricated
Singapore or Mumbai coordinates; authoritative chart/port-authority geometry
must be supplied before those ports can route if their WPI points fall on land.

## Offshore network-entry snapping (5.5.1)

The empty chart-approach registry is no longer a hard dependency for the planning
visualization. WPI catalogue positions on land are treated as catalogue references,
not route vertices. The backend chooses the nearest surviving offshore graph node
within 50 nm and computes the sea-network path from there. The catalogue-to-network
offset is returned as metadata only; it is not included as a route segment or in
the sea-route distance. This is an approximate planning display, not a port call
plan or navigational route.
