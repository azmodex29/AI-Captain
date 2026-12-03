# AI Captain — Version 0.1.0

A frontend starter for an extensible maritime exploration platform.

## Current scope

- Full-screen landing experience with AI Captain branding.
- CesiumJS-based Earth and 2D map in one geographical viewer.
- Globe-to-map and map-to-globe morphing.
- Click-on-globe and Explore button entry interactions.
- Map workspace shell with navigation, layer placeholder and map controls.
- Responsive styling and reduced-motion CSS support.

## Requirements

- Node.js 20.19+ or 22.12+
- npm

## Run locally

```bash
npm install
npm run dev
```

Open the local URL printed by Vite.

## Production build

```bash
npm run build
npm run preview
```

## Imagery and attribution

The initial basemap explicitly adds Esri World Imagery to the Cesium imagery layer collection through its ArcGIS REST tile endpoint. Review Esri's current terms, attribution requirements, rate limits and production licensing before commercial deployment. A production imagery provider and credentials should be selected before launch.

The project does not currently configure Cesium ion terrain or require an ion access token. Terrain is ellipsoidal in this starter.

## Known first-pass limitations

- The map workspace is a UI shell; search, port discovery, route planning and maritime data are not implemented.
- The map background click returns to globe mode. Future selectable features (ports/routes) must intercept their own clicks before this background behavior.
- The initial globe auto-rotation is intentionally subtle and should be tuned after testing on target hardware.
- Cesium rendering and third-party imagery require an internet connection.
- The code has not been installed, built or browser-tested in this environment. Run the commands above and resolve any package/API version differences before treating it as verified.

## Next milestones

1. Verify the Cesium viewer and morph behavior in target browsers.
2. Tune camera framing, rotation and transition timing.
3. Add a proper loading/error state and imagery-provider abstraction.
4. Implement port data and selectable port markers.
5. Add route-planning and maritime intelligence modules.


## Milestone 2: ports and risk overlays

- Port autocomplete is backed by an initial curated catalogue in `src/data/ports.ts`.
- Selecting origin/destination adds markers and a direct geodesic preview line. This is explicitly **not** a navigable or optimized shipping route.
- Marine conditions are fetched from the Open-Meteo Marine API at a set of broad ocean sample points. The first-pass thresholds are screening defaults (moderate >= 2.5 m, high >= 4 m, extreme >= 6 m significant wave height), not vessel-specific safety limits.
- The weather layer is model-based forecast information, not instrument observations. It refreshes every 30 minutes and can be manually refreshed.
- Piracy/security overlays require a normalized backend feed. Set backend-only `PIRACY_FEED_URL` and optional `PIRACY_FEED_API_KEY`; see `docs/PIRACY_FEED_CONTRACT.md`. No synthetic piracy hotspots are displayed when no verified feed is connected.
- Both risk layers are Cesium entities, so they are visible in globe and map projection modes. Hover over a risk ellipse in either mode to inspect its details.

### Data-source caveats

Open-Meteo's Marine API documents wave height, swell and ocean-current variables, and notes that model-derived currents/tides have limited coastal accuracy and are not suitable for coastal navigation. Attribution is required. See https://open-meteo.com/en/docs/marine-weather-api.

IMO's public piracy-report page describes reports of actual and attempted attacks and explains that GISIS incident-module access is subject to registration. See https://www.imo.org/en/ourwork/security/pages/piracy-reports-default.aspx.

### Environment

Copy `.env.example` to `.env.local` and configure a server-side piracy feed endpoint if available. Never expose a commercial provider API key through a `VITE_` environment variable.


The current implementation has not been built or browser-tested in this environment. Run `npm install` and `npm run build` locally, then verify Cesium hover picking and live API availability in the browser.


## Milestone 3: global ports and land-screened ocean routing

The frontend now searches the NGA World Port Index through the FastAPI `/api/ports` endpoint (the index is cached locally after first retrieval). The backend route endpoint uses the SeaRoute maritime graph with A* and then checks the GeoJSON LineString against a buffered union of Natural Earth 1:10m land and minor-island polygons using Shapely. The frontend draws only a route returned after this check; it no longer draws a straight-line fallback.

The initial weather sampling has been expanded from 10 to 36 ocean sample locations. Only elevated modelled wave conditions returned by Open-Meteo become weather overlays; the number and severity vary with current forecast values. No fictional piracy incidents are generated.

**Important:** SeaRoute's own documentation says it is intended for route visualizations, not for mariners to navigate. Its path is the shortest path on its maritime graph, not a proof of globally shortest navigable water path. The port-to-nearest-sea-network connector and detailed harbour approach are not modelled. Natural Earth is generalized geography, not an ENC. The Shapely test is therefore a useful land-crossing screen, not a guarantee of safe or legally navigable passage. Production routing needs official ENC shoreline/bathymetry, port fairway/approach data, vessel dimensions/draught, navigational restrictions, and professional validation.


## Start the full AI Captain development stack (Windows)

Terminal 1 — backend:

```powershell
.\start-backend.ps1
```

The first run creates a Python 3.12 virtual environment, installs geospatial dependencies, downloads Natural Earth 1:10m land + minor-island data, and starts FastAPI on `http://127.0.0.1:8000`. The geodata download requires internet access.

Terminal 2 — frontend:

```powershell
npm install
npm run dev
```

Vite proxies `/api` requests to the FastAPI backend. Port search and route calculation will not work if the backend is not running.

Optional: create a project-root `.env` file with `PIRACY_FEED_URL` and `PIRACY_FEED_API_KEY` for a verified normalized piracy/security provider. Never use `VITE_` for provider credentials.

The frontend's original 20-port list remains a fallback only; the global NGA World Port Index search is served by FastAPI when the backend is running.


## Milestone 4.2.2

The known-failing SeaRoute internal port-selection attempt has been removed. Route generation now runs four bounded maritime-network profiles only, and the synchronous FastAPI handler keeps blocking A* work off the event loop. Strict land screening remains enabled. This removes the `unhashable type: 'list'` branch; it does not promise that a route will pass where the underlying graph or generalized shoreline data has a genuine conflict.


## Milestone 5.0 — custom maritime graph foundation

A custom Marnet extension pipeline now loads curated, verified bidirectional waterway LineStrings from `backend/data/verified_waterways.geojson`. It validates provenance, navigability declaration, coordinate ranges, land intersections, and endpoint connection distance to the SeaRoute base network. The API exposes `/api/routing/network-status`. The sample GeoJSON is intentionally empty: no unverified global fairways or canal corridors are invented. See `backend/data/VERIFIED_WATERWAYS_SCHEMA.md` before adding records.


## Milestone 5.1 — routing performance

The route endpoint now uses SeaRoute's optional C-backed igraph backend with Dijkstra, performs one graph search for each uncached request, and caches successful validated routes for six hours (bounded to 256 entries). The previous four-profile NetworkX/A* loop is removed. Install `backend/requirements.txt` to obtain `searoute[igraph]`. This improves performance but is not a hard cancellable timeout and does not add new waterway coverage.


## Milestone 5.2 — igraph initialization correction

SeaRoute's `setup_M(backend="igraph")` returns a backend-native Marnet object. The prior build attempted to `deepcopy()` that igraph wrapper, which can fail because native graph objects are not generally deepcopy-safe. The graph extension now reuses SeaRoute's cached backend-native Marnet and extends it once per backend process. Backend graph-initialization failures are returned as structured JSON HTTP 503 responses. The frontend reads response text defensively and reports non-JSON errors without throwing a JSON parse exception.


## Milestone 5.3 — igraph KDTree compatibility fix

Removed an incompatible explicit KDTree rebuild. SeaRoute's `Marnet.add_edge()` inserts new nodes via `Marnet.add_node()`, which updates the spatial index incrementally. The previous `update_kdtree()` implementation rebuilds from `self._node`, a NetworkX internal property that is setter-only in the igraph backend. The call therefore raised `NotImplementedError: This is a setter-only property`.


## Milestone 5.4 — land-screened routing

The SeaRoute graph is now screened against the installed Natural Earth land geometry before Dijkstra runs. Land-intersecting nodes and edges are removed, isolated vertices are excluded from the spatial index, and source/destination snap connectors are checked and included in the returned port-to-port geometry. Final candidate land/coastal screening remains enabled. Rejection responses provide more detailed geometry diagnostics. See `ROUTING_INTEGRITY.md` for the precise scope, QA results and limitations.

**Important:** this is a stricter planning-visualization screen, not chart-grade navigation. The included verified-waterways file is empty, and some port catalogue coordinates may not have validated approaches. Such routes are rejected rather than fabricated. Real-world navigation requires authoritative ENC, fairway/port approach, bathymetry, vessel and regulatory data.
