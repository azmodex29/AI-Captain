# Changelog

## 0.5.3 — SeaRoute igraph KDTree compatibility

- Removed the call to `Marnet.update_kdtree()` after adding curated waterway edges.
- SeaRoute `Marnet.add_edge()` inserts missing nodes through `Marnet.add_node()`, which incrementally updates its KDTree.
- The explicit rebuild used `self._node`, a NetworkX internal attribute that is setter-only with the igraph backend, causing `NotImplementedError: This is a setter-only property`.
- Added regression coverage that fails if the incompatible rebuild method is called.
- Retained structured JSON error handling and strict land screening.


## 0.5.4 — land-screened routing

- Filter SeaRoute graph nodes and edges against the bundled land geometry before shortest-path search.
- Keep only vertices attached to surviving graph edges, preventing isolated KDTree snaps.
- Validate source and destination snap connectors and return an explicit error when an approach crosses land.
- Include intersection coordinates and nearest land/route points in candidate rejection diagnostics.
- Invalidate cached routes from the previous unfiltered graph version.
- Restore the route helper functions expected by the backend test suite.
- See `ROUTING_INTEGRITY.md` for verification scope and known limitations.


## 5.4.1 - NetworkX stability hotfix

- Switched route graph backend from igraph to NetworkX to avoid the reported native igraph edge-ID failure on the filtered graph.
- Removed the optional igraph install extra from default backend requirements.
- Preserved pre-search land-edge screening, port approach checks, and final land validation.
- Bumped route cache graph version to prevent stale route reuse.


## 5.4.3 - Port snapping and catalogue integrity

- Port approach selection now enumerates surviving land-screened NetworkX graph nodes instead of relying on SeaRoute's potentially stale KD-tree.
- The route search starts at the exact selected safe graph nodes, preventing a second implicit snap to a removed land node.
- Port connectors are limited to 2 nautical miles and must not intersect land. Missing safe approaches produce an explicit chart-data requirement.
- Removed bundled approximate city-centre port coordinates from the selectable UI fallback. Route endpoints now come only from backend World Port Index search results.
- Added regression tests for stale KD-tree behaviour and strict rejection when no safe connector exists.

## 5.5.0 — Chart-sourced port approach registry
- Separated land-intersecting WPI catalogue reference points from navigable route endpoints.
- Added a provenance-required GeoJSON approach registry and validation of chart water positions, approach LineStrings, and graph-entry nodes.
- Route geometry now incorporates the registered source/destination approach geometry before final land screening.
- Missing, ambiguous, malformed, or unverified approach records fail closed with an actionable 422 response.
- Registry ships empty by design; no offshore positions or fairways are invented.


## 5.5.1 — usable offshore network entry for catalogue ports
- Removed the empty chart-approach registry as a hard blocker for planning routes.
- Land-based WPI catalogue positions now resolve to the nearest surviving offshore graph node within 50 nm.
- No synthetic connector is drawn across land; route geometry and distance begin at the offshore network node.
- Added explicit endpoint status and catalogue-to-network offset metadata.
- Requests are still rejected when the local graph has no nearby surviving node.
- Added tests for nearest-node selection and out-of-coverage rejection.


## 5.5.1 — Common offshore graph-node endpoints

- Resolve both source and destination catalogue coordinates to the nearest surviving offshore maritime graph node within 50 nautical miles.
- Do not apply the 2 nm connector requirement to water-side WPI reference coordinates; catalogue positions are not guaranteed to coincide with SeaRoute graph vertices.
- Never append raw WPI coordinates to the returned route geometry. Both route endpoints must match the exact selected graph nodes.
- Record endpoint offsets and explicitly label the result as an approximate network-entry planning visualization, not a chart-verified port approach.
- Added regression coverage for water-side destination coordinates that are more than 2 nm from the surviving graph network.
