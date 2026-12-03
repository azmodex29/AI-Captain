# AI Captain geospatial backend

## Install

From the project root:

```powershell
py -3.12 -m venv backend\.venv
backend\.venv\Scripts\Activate.ps1
pip install -r backend\requirements.txt
python backend\scripts\download_geodata.py
uvicorn backend.app.main:app --reload --host 127.0.0.1 --port 8000
```

If PowerShell blocks activation, use:

```powershell
backend\.venv\Scripts\python.exe -m pip install -r backend\requirements.txt
backend\.venv\Scripts\python.exe backend\scripts\download_geodata.py
backend\.venv\Scripts\python.exe -m uvicorn backend.app.main:app --reload --host 127.0.0.1 --port 8000
```

The first port search downloads and caches the NGA World Port Index from its public ArcGIS Feature Service. It refreshes the cache after 24 hours.

## API

- `GET /api/health`
- `GET /api/ports?q=singapore&limit=30`
- `POST /api/route`

Route requests accept `source` and `destination` objects with `lat`, `lon`, `name`, and optional `code`.

## Routing method and limitations

The initial routing implementation uses the SeaRoute maritime network and A* search, then validates the returned GeoJSON LineString against a Shapely union of Natural Earth 1:10m land polygons and minor islands, using a conservative configurable buffer. A route that intersects land or the buffer is rejected rather than drawn.

This is not a chart-grade navigational guarantee. Natural Earth is generalized small-scale geography; it does not represent every rock, reef, shoal, harbour wall, channel, depth contour, traffic separation scheme, temporary closure, tide, draught, or under-keel-clearance restriction. For operational use, replace/augment it with licensed Electronic Navigational Chart (ENC) shoreline and bathymetry data, official port approach/fairway geometry, vessel-specific constraints, and validation by qualified maritime professionals.

SeaRoute itself explicitly describes its Python package as intended for realistic route visualizations, not for mariners to navigate vessels. AI Captain labels this route as a planning visualization only.


## Piracy/security feed

Set backend environment variables `PIRACY_FEED_URL` and optional `PIRACY_FEED_API_KEY`. The configured provider endpoint must return the normalized FeatureCollection contract in `../docs/PIRACY_FEED_CONTRACT.md`. The API proxies the feed at `/api/intelligence/piracy`; no credentials are exposed to the browser. Without a configured provider, the endpoint reports `configured: false` and returns no invented zones.


## Milestone 4.1: longitude-aware land screening

The land validator now compares a SeaRoute line against translated copies of the Natural Earth land geometry at 360-degree longitude offsets. This is required because SeaRoute may emit continuous longitudes beyond +180 degrees (for example, 286 degrees) when a route crosses the antimeridian, while Natural Earth geometry is conventionally stored in -180..+180 degrees.

The validator rejects invalid geometries, non-finite coordinates, invalid latitude values, and any land/buffer intersection in the overlapping longitude world copies. Regression tests cover ordinary crossings, coastal buffer rejection, open-ocean acceptance, antimeridian crossings, and invalid latitude values.

This correction improves detection; it does not make previously failing routes valid. Genuine intersections near ports, islands, archipelagos, and coastlines remain rejected. The current SeaRoute candidate generator does not yet search a second water-constrained path around those conflicts. Port approach/fairway modelling and a navigable-water graph remain future work. The angular safety buffer is a coarse global screening approximation, not a metric ENC clearance calculation.


## Milestone 4.2.1: bounded routing and port-graph argument fix

The multi-candidate search is limited to four passage profiles (unrestricted, Suez excluded, Panama excluded, and both excluded) plus one internal-port graph attempt. This reduces worst-case routing calls from 16 to 5. The SeaRoute internal-port call now receives coordinate tuples rather than lists, and uses `port_params={"only_terminals": True}`. This addresses the observed `unhashable type: 'list'` exception caused in the internal port-selection path by list-based coordinate keys.

This is a code-level correction; successful real-world route generation still depends on the installed SeaRoute graph and the land-screening data. The route endpoint continues to reject every candidate that fails land screening.


## Milestone 4.2.2: disable broken internal port-selection branch

The SeaRoute `include_ports=True` attempt has been removed from the route endpoint. In the tested SeaRoute 1.6.2 setup it continued to raise `TypeError: unhashable type: 'list'` despite tuple conversion of origin/destination, showing that the unhashable value originates deeper in the package's internal port-selection path. Repeatedly invoking this known-failing path adds latency and noise without producing candidates.

The endpoint now performs only four bounded maritime-network A* profiles: unrestricted, Suez excluded, Panama excluded, and both Suez and Panama excluded. The endpoint is a synchronous FastAPI handler so the blocking graph search is run in FastAPI's worker threadpool rather than blocking the event loop. Every candidate still must pass longitude-aware land and coastal-buffer validation. The selected port coordinates remain the explicit route endpoints; no artificial port connector is drawn.

This is a diagnostic/performance correction, not a guarantee that a route exists. If all four profiles intersect land, a correct route requires a better/expanded waterway graph or a validated alternate routing engine; adding ports to the dropdown alone will not fix graph connectivity.


## Milestone 5.0: custom maritime graph foundation

AI Captain now creates an extended SeaRoute Marnet graph by copying SeaRoute's built-in maritime graph and appending only curated GeoJSON waterway edges from `backend/data/verified_waterways.geojson`. The graph importer requires explicit provenance (`source`, `source_id`), `routing_status=verified`, `navigable=true`, and bidirectional directionality. It rejects features crossing generalized land and rejects endpoint connectors that exceed 2 nautical miles or intersect land. It does not invent port-to-sea connectors.

`GET /api/routing/network-status` reports base graph size and waterway import acceptance/rejection counts. The waterway file is empty by default; this is intentional. No unsupported waterways are fabricated. The route endpoint uses the extended graph for its existing bounded A* candidate profiles.

### Why OSM is not imported blindly

OpenStreetMap distinguishes `waterway=canal` from evidence of seagoing navigability. Its inland-navigation guidance warns that a waterway tag does not imply that vessels of arbitrary size can navigate it. Curated feature records therefore need source review and vessel-specific access checks before inclusion. Canal centre-lines that pass through generalized land remain rejected until an authoritative corridor polygon and an explicit corridor-validation procedure are implemented.

### Current limitation

This milestone creates the custom graph extension and validation pipeline; it does not ship a global, authoritative set of new fairways, canal corridors, or port approaches. The graph starts from SeaRoute's existing Marnet and adds only records supplied in the verified GeoJSON. A new port catalogue record still does not create a graph connection by itself. Real port approaches and canal corridors must be sourced and reviewed before they can resolve the current route failures.


## Milestone 5.1: route calculation performance

The previous endpoint ran up to four SeaRoute A*/NetworkX searches per uncached request. In the user's Windows run, one route request took roughly ten minutes before returning HTTP 422. This milestone switches to SeaRoute's optional C-backed `igraph` graph backend with Dijkstra, performs one graph search per uncached request, and caches successful validated routes for six hours (256-entry bounded in-memory cache). Cache keys include endpoints, screening buffer, backend and graph version. The route endpoint remains synchronous so FastAPI executes the blocking calculation in its worker threadpool.

SeaRoute's current README states that A* is only available with NetworkX, while igraph is the C-backed option and is approximately 3.9x faster in batch benchmarks. This implementation therefore intentionally uses `igraph + dijkstra`, not `igraph + astar`. This is a performance optimization, not a hard execution-time kill switch. It reduces duplicate graph work and should materially improve latency, but a strict cancellable timeout would require isolating graph search in a separate process.

The route response reports the backend, algorithm and cache status. The first request still requires a graph search; repeated identical requests can return a cached validated result. Failed candidates are not cached. The custom verified-waterway GeoJSON remains intentionally empty until real, sourced, reviewed waterway data is supplied.


## Milestone 5.2: igraph graph initialization correction

SeaRoute 1.6.2 implements `setup_M(backend=None)` and returns a `Marnet(backend=backend)` populated from its built-in data. The previous custom extension wrapped this in `deepcopy()`. That is unnecessary because this API process initializes the graph once and reuses it; native igraph objects may not support Python deepcopy. The extension now modifies the backend-native cached graph once. Graph construction errors are returned as JSON 503 responses so the frontend can show the actual diagnostic.


## Milestone 5.3: igraph KDTree setter-only property fix

SeaRoute's Marnet source shows that `add_edge()` adds missing nodes by calling `add_node()`, and `add_node()` inserts each node into `self.kdtree`. Its `update_kdtree()` method rebuilds the index using `self._node`. That `_node` access is a NetworkX internal implementation detail and raises `NotImplementedError: This is a setter-only property` when the Marnet is backed by igraph. The custom waterway importer now relies on the supported incremental node insertion and does not call `update_kdtree()`.


## Milestone 5.4.1: NetworkX backend stability hotfix

The route service now explicitly selects SeaRoute's NetworkX graph backend. The previous land-screened build selected the optional igraph adapter; on the reported Windows runtime, igraph raised a native `Cannot get edge ID, no such edge` error while searching the reconstructed filtered graph. This native failure also reset the Vite proxy connection. The hotfix avoids invoking that adapter and removes the optional igraph installation extra from the default backend requirements.

This is a backend-stability workaround, not a claim that all requested port pairs now have valid routes. All land-edge filtering, port-approach checks, and final route validation remain enabled. NetworkX may have higher route-search latency than igraph. The `network-status` endpoint identifies the selected backend.
