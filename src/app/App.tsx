import { useCallback, useEffect, useMemo, useRef, useState } from "react";
import {
  ArrowLeftRight, Anchor, AlertTriangle, CloudLightning, Compass, Globe2,
  Layers3, Map as MapIcon, Menu, Minus, Plus, Ship, Sparkles, X, RefreshCw,
} from "lucide-react";
import {
  ArcType, Cartesian2, Cartesian3, Color, Ellipsoid, LabelStyle,
  ScreenSpaceEventHandler, ScreenSpaceEventType, Viewer,
} from "cesium";
import { useAppStore } from "../store/appStore";
import { GlobeCanvas } from "../features/globe/GlobeCanvas";
import type { Port } from "../data/ports";
import { fetchMarineRiskZones, type MarineRiskZone } from "../services/marineWeather";
import { apiUrl } from "../services/api";
import { fetchPiracyRiskZones, type PiracyRiskZone } from "../services/piracyFeed";

type RiskZone = MarineRiskZone | PiracyRiskZone;
type PortRole = "source" | "destination";
type FeedStatus = "loading" | "live" | "unavailable" | "unconfigured";

function PortPicker({
  role, selected, onSelect,
}: {
  role: PortRole; selected: Port | null; onSelect: (port: Port) => void;
}) {
  const [query, setQuery] = useState("");
  const [open, setOpen] = useState(false);
  const [remotePorts, setRemotePorts] = useState<Port[]>([]);
  const [searching, setSearching] = useState(false);
  const label = role === "source" ? "SOURCE PORT" : "DESTINATION PORT";
  // Only use backend World Port Index records as route endpoints. Bundled
  // city-centre coordinates frequently lie on land and are not port fixes.
  const filtered = useMemo(() => remotePorts.slice(0, 8), [remotePorts]);

  useEffect(() => {
    if (!open || query.trim().length < 2) {
      setRemotePorts([]);
      return;
    }
    const controller = new AbortController();
    const timer = window.setTimeout(() => {
      setSearching(true);
      fetch(apiUrl(`/api/ports?q=${encodeURIComponent(query.trim())}&limit=30`), { signal: controller.signal })
        .then((response) => {
          if (!response.ok) throw new Error("Port catalogue API unavailable");
          return response.json();
        })
        .then((payload: { items?: Port[] }) => setRemotePorts(payload.items ?? []))
        .catch((error) => {
          if (!controller.signal.aborted) console.warn("World Port Index search failed:", error);
        })
        .finally(() => { if (!controller.signal.aborted) setSearching(false); });
    }, 250);
    return () => { window.clearTimeout(timer); controller.abort(); };
  }, [query, open]);

  return (
    <div className="port-picker">
      <label className="port-label">{label}</label>
      <div className={`port-input-wrap ${open ? "focused" : ""}`}>
        {role === "source" ? <Anchor size={16} /> : <MapIcon size={16} />}
        <input
          value={open ? query : selected ? `${selected.name} · ${selected.code}` : query}
          onChange={(event) => { setQuery(event.target.value); setOpen(true); }}
          onFocus={() => { setQuery(""); setOpen(true); }}
          onBlur={() => window.setTimeout(() => setOpen(false), 160)}
          placeholder={role === "source" ? "Search departure port..." : "Search destination port..."}
          aria-label={label}
        />
        {selected && !open && <span className="port-selected-dot" />}
      </div>
      {open && (
        <div className="port-suggestions">
          {searching && <div className="no-suggestions">Searching global port catalogue…</div>}
          {filtered.length ? filtered.map((port) => (
            <button key={port.code} onMouseDown={(event) => event.preventDefault()} onClick={() => {
              onSelect(port); setQuery(""); setOpen(false);
            }}>
              <span className="suggestion-name">{port.name}</span>
              <span className="suggestion-meta">{port.country} · {port.code}</span>
            </button>
          )) : !searching && <div className="no-suggestions">{query.trim().length < 2 ? "Type at least two characters to search the World Port Index." : "No World Port Index match returned. Try another name or UN/LOCODE."}</div>}
        </div>
      )}
      {selected && <div className="selected-port-meta">{selected.country} · {selected.code}</div>}
    </div>
  );
}

export default function App() {
  const viewMode = useAppStore((s) => s.viewMode);
  const transitionStatus = useAppStore((s) => s.transitionStatus);
  const setViewMode = useAppStore((s) => s.setViewMode);
  const [viewer, setViewer] = useState<Viewer | null>(null);
  const [menuOpen, setMenuOpen] = useState(false);
  const [layersOpen, setLayersOpen] = useState(true);
  const [sourcePort, setSourcePort] = useState<Port | null>(null);
  const [destinationPort, setDestinationPort] = useState<Port | null>(null);
  const [routeFeature, setRouteFeature] = useState<any>(null);
  const [routeStatus, setRouteStatus] = useState<"idle" | "calculating" | "ready" | "rejected" | "unavailable">("idle");
  const [routeMessage, setRouteMessage] = useState<string | null>(null);
  const [weatherZones, setWeatherZones] = useState<MarineRiskZone[]>([]);
  const [piracyZones, setPiracyZones] = useState<PiracyRiskZone[]>([]);
  const [showWeather, setShowWeather] = useState(true);
  const [showPiracy, setShowPiracy] = useState(true);
  const [weatherStatus, setWeatherStatus] = useState<FeedStatus>("loading");
  const [piracyStatus, setPiracyStatus] = useState<FeedStatus>("loading");
  const [feedError, setFeedError] = useState<string | null>(null);
  const [hoveredRisk, setHoveredRisk] = useState<{ risk: RiskZone; x: number; y: number } | null>(null);
  const riskEntityMap = useRef<Map<string, RiskZone>>(new Map());

  const enterMap = useCallback(() => {
    if (!viewer || viewer.isDestroyed() || transitionStatus !== "idle" || viewMode !== "globe") return;
    setViewMode("map", "to-map");
    viewer.scene.morphTo2D(1.8);
    window.setTimeout(() => setViewMode("map", "idle"), 1900);
  }, [viewer, transitionStatus, viewMode, setViewMode]);

  const enterGlobe = useCallback(() => {
    if (!viewer || viewer.isDestroyed() || transitionStatus !== "idle" || viewMode !== "map") return;
    setViewMode("globe", "to-globe");
    viewer.scene.morphTo3D(1.8);
    window.setTimeout(() => setViewMode("globe", "idle"), 1900);
  }, [viewer, transitionStatus, viewMode, setViewMode]);

  // Globe click enters map mode. In map mode, clicks are reserved for selecting
  // risk overlays and future port/route features; use the explicit 3D toggle to return.
  useEffect(() => {
    if (!viewer || viewer.isDestroyed() || viewMode !== "globe") return;
    const handler = new ScreenSpaceEventHandler(viewer.scene.canvas);
    handler.setInputAction((movement: { position: { x: number; y: number } }) => {
      const globePoint = viewer.camera.pickEllipsoid(movement.position, Ellipsoid.WGS84);
      if (globePoint) enterMap();
    }, ScreenSpaceEventType.LEFT_CLICK);
    return () => handler.destroy();
  }, [viewer, viewMode, enterMap]);

  // Load model-based marine conditions and the verified-advisory adapter.
  useEffect(() => {
    const controller = new AbortController();
    setWeatherStatus("loading");
    setPiracyStatus("loading");
    Promise.allSettled([
      fetchMarineRiskZones(controller.signal),
      fetchPiracyRiskZones(controller.signal),
    ]).then(([weatherResult, piracyResult]) => {
      if (controller.signal.aborted) return;
      if (weatherResult.status === "fulfilled") {
        setWeatherZones(weatherResult.value);
        setWeatherStatus("live");
      } else {
        setWeatherStatus("unavailable");
        console.error("Marine forecast load failed:", weatherResult.reason);
      }
      if (piracyResult.status === "fulfilled") {
        setPiracyZones(piracyResult.value.zones);
        setPiracyStatus(
          piracyResult.value.zones.length
            ? "live"
            : piracyResult.value.configured ? "unavailable" : "unconfigured",
        );
      } else {
        setPiracyStatus("unavailable");
        console.error("Piracy feed load failed:", piracyResult.reason);
      }
      setFeedError(null);
    });
    return () => controller.abort();
  }, []);

  // Refresh marine forecasts every 30 minutes. This is forecast-model data, not
  // an instrument observation or a guarantee of safe navigational conditions.
  useEffect(() => {
    const timer = window.setInterval(() => {
      const controller = new AbortController();
      fetchMarineRiskZones(controller.signal).then(setWeatherZones).catch((error) => {
        console.error("Marine forecast refresh failed:", error);
      });
    }, 30 * 60 * 1000);
    return () => window.clearInterval(timer);
  }, []);

  // Render all risk areas as Cesium ellipses. Ellipse entities are shared by
  // the 3D globe and 2D projection because both are the same Cesium scene.
  useEffect(() => {
    if (!viewer || viewer.isDestroyed()) return;
    const activeRisks: RiskZone[] = [
      ...(showWeather ? weatherZones : []),
      ...(showPiracy ? piracyZones : []),
    ];
    const existing = viewer.entities.values.filter((entity) =>
      typeof entity.id === "string" && entity.id.startsWith("risk-zone:"),
    );
    existing.forEach((entity) => viewer.entities.remove(entity));
    riskEntityMap.current.clear();

    activeRisks.forEach((risk) => {
      const isPiracy = risk.kind === "piracy";
      const color = risk.severity === "extreme"
        ? Color.fromCssColorString("#ef4444")
        : risk.severity === "high"
          ? (isPiracy ? Color.fromCssColorString("#f05252") : Color.fromCssColorString("#f97316"))
          : (isPiracy ? Color.fromCssColorString("#fb7185") : Color.fromCssColorString("#fbbf24"));
      const entityId = `risk-zone:${risk.id}`;
      viewer.entities.add({
        id: entityId,
        name: risk.title,
        position: Cartesian3.fromDegrees(risk.longitude, risk.latitude),
        ellipse: {
          semiMajorAxis: risk.radiusKm * 1000,
          semiMinorAxis: risk.radiusKm * 1000,
          material: color.withAlpha(isPiracy ? 0.23 : 0.19),
          outline: true,
          outlineColor: color.withAlpha(0.88),
          outlineWidth: 2,
          height: 0,
        },
        properties: { riskId: risk.id, riskKind: risk.kind },
      });
      riskEntityMap.current.set(entityId, risk);
    });

    return () => {
      if (!viewer.isDestroyed()) {
        viewer.entities.values.filter((entity) =>
          typeof entity.id === "string" && entity.id.startsWith("risk-zone:"),
        ).forEach((entity) => viewer.entities.remove(entity));
      }
    };
  }, [viewer, weatherZones, piracyZones, showWeather, showPiracy]);

  // Hover picking provides a contextual risk card over both 3D and 2D modes.
  useEffect(() => {
    if (!viewer || viewer.isDestroyed()) return;
    const handler = new ScreenSpaceEventHandler(viewer.scene.canvas);
    handler.setInputAction((movement: { endPosition: { x: number; y: number } }) => {
      const picked = viewer.scene.pick(movement.endPosition);
      const entity = picked?.id;
      const entityId = typeof entity?.id === "string" ? entity.id : null;
      const risk = entityId ? riskEntityMap.current.get(entityId) : undefined;
      if (risk) {
        const rect = viewer.canvas.getBoundingClientRect();
        setHoveredRisk({
          risk,
          x: Math.min(rect.width - 330, Math.max(12, movement.endPosition.x + 18)),
          y: Math.min(rect.height - 250, Math.max(12, movement.endPosition.y + 18)),
        });
      } else {
        setHoveredRisk(null);
      }
    }, ScreenSpaceEventType.MOUSE_MOVE);
    return () => handler.destroy();
  }, [viewer, weatherZones, piracyZones, showWeather, showPiracy]);

  // Ask the backend for a maritime-network path. It validates the returned
  // GeoJSON LineString against buffered Natural Earth land geometry before it
  // is allowed onto the Cesium scene. No straight-line fallback is drawn.
  useEffect(() => {
    if (!sourcePort || !destinationPort) {
      setRouteFeature(null);
      setRouteStatus("idle");
      setRouteMessage(null);
      return;
    }
    const controller = new AbortController();
    setRouteStatus("calculating");
    setRouteMessage("Calculating ocean-network route and checking land clearance…");
    fetch(apiUrl("/api/route"), {
      method: "POST",
      headers: { "Content-Type": "application/json" },
      signal: controller.signal,
      body: JSON.stringify({
        source: sourcePort,
        destination: destinationPort,
        safety_buffer_m: 250,
      }),
    })
      .then(async (response) => {
        const responseText = await response.text();
        let payload: { detail?: string } | Record<string, unknown>;
        try {
          payload = responseText ? JSON.parse(responseText) : {};
        } catch {
          payload = { detail: responseText || `Backend returned HTTP ${response.status} without a response body.` };
        }
        if (!response.ok) {
          const detail = "detail" in payload && typeof payload.detail === "string"
            ? payload.detail
            : `Route service failed with HTTP ${response.status}.`;
          throw new Error(detail);
        }
        if (!("geometry" in payload) || !("type" in payload)) {
          throw new Error("Route service returned an invalid GeoJSON response.");
        }
        return payload;
      })
      .then((feature) => {
        if (controller.signal.aborted) return;
        setRouteFeature(feature);
        setRouteStatus("ready");
        setRouteMessage("Maritime network route passed the land-geometry screening check.");
      })
      .catch((error: unknown) => {
        if (controller.signal.aborted) return;
        setRouteFeature(null);
        setRouteStatus("rejected");
        setRouteMessage(error instanceof Error ? error.message : "Route calculation failed.");
      });
    return () => controller.abort();
  }, [sourcePort, destinationPort]);

  // Port markers and validated route GeoJSON are rendered in both Cesium modes.
  useEffect(() => {
    if (!viewer || viewer.isDestroyed()) return;
    viewer.entities.values.filter((entity) =>
      typeof entity.id === "string" && (entity.id.startsWith("port:") || entity.id === "route:validated"),
    ).forEach((entity) => viewer.entities.remove(entity));

    const addPort = (port: Port, role: PortRole) => {
      viewer.entities.add({
        id: `port:${role}`,
        name: `${role === "source" ? "Source" : "Destination"}: ${port.name}`,
        position: Cartesian3.fromDegrees(port.lon, port.lat),
        point: {
          pixelSize: 12,
          color: role === "source" ? Color.fromCssColorString("#55c5ff") : Color.fromCssColorString("#f6bd60"),
          outlineColor: Color.WHITE,
          outlineWidth: 2,
        },
        label: {
          text: `${role === "source" ? "ORIGIN" : "DESTINATION"} · ${port.code}`,
          font: "11px DM Sans",
          fillColor: Color.WHITE,
          outlineColor: Color.fromCssColorString("#07111d"),
          outlineWidth: 3,
          style: LabelStyle.FILL_AND_OUTLINE,
          pixelOffset: new Cartesian2(0, -22),
          disableDepthTestDistance: Number.POSITIVE_INFINITY,
        },
      });
    };
    if (sourcePort) addPort(sourcePort, "source");
    if (destinationPort) addPort(destinationPort, "destination");

    const coordinates = routeFeature?.geometry?.coordinates;
    if (routeStatus === "ready" && Array.isArray(coordinates) && coordinates.length > 1) {
      const positions = coordinates.flatMap((coordinate: number[]) => [coordinate[0], coordinate[1]]);
      viewer.entities.add({
        id: "route:validated",
        name: "Maritime network route — land-screened",
        polyline: {
          positions: Cartesian3.fromDegreesArray(positions),
          width: 3.5,
          material: Color.fromCssColorString("#66c9ff"),
          arcType: ArcType.GEODESIC,
        },
      });
    }
  }, [viewer, sourcePort, destinationPort, routeFeature, routeStatus]);

  const zoom = (direction: "in" | "out") => {
    if (!viewer || viewer.isDestroyed()) return;
    const amount = viewer.camera.positionCartographic.height * 0.25;
    if (direction === "in") viewer.camera.zoomIn(amount);
    else viewer.camera.zoomOut(amount);
  };

  const refreshWeather = async () => {
    setWeatherStatus("loading");
    try {
      const next = await fetchMarineRiskZones();
      setWeatherZones(next);
      setWeatherStatus("live");
    } catch (error) {
      setWeatherStatus("unavailable");
      setFeedError(error instanceof Error ? error.message : "Marine forecast refresh failed.");
    }
  };

  return (
    <main className={`app-shell ${viewMode === "map" ? "is-map" : "is-globe"}`}>
      <GlobeCanvas onViewerReady={setViewer} />
      <div className="vignette" />

      <header className="topbar">
        <a className="brand" href="#" aria-label="AI Captain home" onClick={(e) => { e.preventDefault(); if (viewMode === "map") enterGlobe(); }}>
          <span className="brand-mark"><Compass size={22} strokeWidth={1.7} /></span>
          <span className="brand-copy"><strong>AI CAPTAIN</strong><small>INTELLIGENT MARITIME NAVIGATION</small></span>
        </a>
        <nav className="desktop-nav" aria-label="Main navigation">
          <a href="#platform" onClick={(e) => { e.preventDefault(); enterMap(); }}>Platform</a>
          <a href="#about" onClick={(e) => e.preventDefault()}>About</a>
          <a href="mailto:hello@aicaptain.example">Contact</a>
        </nav>
        <button className="icon-button mobile-menu" aria-label="Open navigation" onClick={() => setMenuOpen(!menuOpen)}>
          {menuOpen ? <X size={19} /> : <Menu size={19} />}
        </button>
        {menuOpen && <div className="mobile-nav">
          <button onClick={() => { enterMap(); setMenuOpen(false); }}>Platform</button>
          <button onClick={() => setMenuOpen(false)}>About</button>
          <a href="mailto:hello@aicaptain.example">Contact</a>
        </div>}
      </header>

      {viewMode === "globe" && (
        <section className="hero-copy" aria-label="Introduction">
          <div className="eyebrow"><span className="eyebrow-line" /> GLOBAL MARITIME INTELLIGENCE</div>
          <h1>Navigate Smarter.<br /><em>Sail Further.</em></h1>
          <p>Intelligence for every maritime journey.</p>
          <button className="explore-button" onClick={enterMap} disabled={transitionStatus !== "idle"}>
            <span>Explore the world</span><ArrowLeftRight size={16} />
          </button>
        </section>
      )}
      {viewMode === "globe" && <div className="globe-hint"><span className="hint-dot" /> DRAG TO ROTATE <span className="hint-divider">·</span> CLICK TO EXPLORE</div>}

      {viewMode === "map" && (
        <>
          <aside className="workspace-sidebar">
            <div className="sidebar-heading">
              <div><span className="section-kicker">WORKSPACE</span><h2>World view</h2></div>
              <span className="live-indicator"><i /> LIVE MAP</span>
            </div>

            <div className="voyage-panel">
              <div className="voyage-panel-title"><Ship size={16} /><span>VOYAGE PLANNER</span></div>
              <PortPicker role="source" selected={sourcePort} onSelect={setSourcePort} />
              <div className="port-direction"><span /><ArrowLeftRight size={14} /><span /></div>
              <PortPicker role="destination" selected={destinationPort} onSelect={setDestinationPort} />
              <button className="swap-ports" onClick={() => { setSourcePort(destinationPort); setDestinationPort(sourcePort); }} disabled={!sourcePort && !destinationPort}>Swap ports</button>
              {sourcePort && destinationPort && (
                <div className={`route-preview-note route-${routeStatus}`}>
                  {routeStatus === "calculating" ? "Calculating..." : routeMessage}
                  {routeStatus === "ready" && routeFeature?.properties?.length != null && (
                    <strong> · {Number(routeFeature.properties.length).toFixed(0)} nautical miles</strong>
                  )}
                </div>
              )}
            </div>

            <div className="sidebar-section">
              <span className="section-kicker">MAP LAYERS</span>
              <button className={`sidebar-item ${layersOpen ? "active" : ""}`} onClick={() => setLayersOpen(!layersOpen)}>
                <Layers3 size={17} /><span>Risk intelligence</span><span className="item-chevron">{layersOpen ? "−" : "+"}</span>
              </button>
              {layersOpen && (
                <div className="risk-layer-controls">
                  <label className="risk-toggle">
                    <input type="checkbox" checked={showPiracy} onChange={(event) => setShowPiracy(event.target.checked)} />
                    <span className="risk-swatch piracy-swatch" /><span className="risk-toggle-copy"><strong>Piracy / security</strong><small>{piracyStatus === "live" ? `${piracyZones.length} verified advisories` : piracyStatus === "unconfigured" ? "Feed not connected" : piracyStatus === "loading" ? "Loading feed…" : "No verified feed data"}</small></span>
                  </label>
                  <label className="risk-toggle">
                    <input type="checkbox" checked={showWeather} onChange={(event) => setShowWeather(event.target.checked)} />
                    <span className="risk-swatch weather-swatch" /><span className="risk-toggle-copy"><strong>Weather / sea state</strong><small>{weatherStatus === "live" ? `${weatherZones.length} elevated sea-state areas` : weatherStatus === "loading" ? "Loading marine forecast…" : "Forecast unavailable"}</small></span>
                  </label>
                  <button className="refresh-weather" onClick={refreshWeather} disabled={weatherStatus === "loading"}><RefreshCw size={12} /> Refresh marine forecast</button>
                </div>
              )}
            </div>

            <div className="risk-legend">
              <span className="section-kicker">RISK LEVELS</span>
              <div><i className="legend-dot moderate" /> Moderate</div>
              <div><i className="legend-dot high" /> High</div>
              <div><i className="legend-dot extreme" /> Extreme</div>
            </div>

            <div className="sidebar-bottom">
              <div className="status-card"><Sparkles size={16} /><div><strong>Intelligence coverage</strong><span>Marine forecast model + verified security advisories when connected.</span></div></div>
            </div>
          </aside>

          <div className="map-top-label"><span className="map-coordinate-dot" /><span>GLOBAL OVERVIEW</span><span className="map-label-divider">/</span><span>2D PROJECTION</span></div>

          <div className="map-controls">
            <button className="map-control-button" onClick={() => zoom("in")} aria-label="Zoom in"><Plus size={17} /></button>
            <button className="map-control-button" onClick={() => zoom("out")} aria-label="Zoom out"><Minus size={17} /></button>
            <div className="control-separator" />
            <button className="map-control-button globe-toggle" onClick={enterGlobe} aria-label="Return to 3D globe"><Globe2 size={17} /><span>3D Globe</span></button>
          </div>

          <div className="map-footer">
            <span>BASEMAP: SATELLITE</span><span className="footer-separator">·</span><span>WGS 84</span>
            <span className="footer-spacer" /><span>HOVER RISK ZONES FOR DETAILS</span>
          </div>

          <div className="data-disclaimer">Routes are land-screened against generalized shoreline data, not approved navigation. Weather and security coverage are incomplete.</div>
        </>
      )}

          {hoveredRisk && (
            <div className={`risk-tooltip ${hoveredRisk.risk.kind}`} style={{ left: hoveredRisk.x, top: hoveredRisk.y }}>
              <div className="risk-tooltip-header">
                <span className={`risk-tooltip-icon ${hoveredRisk.risk.kind}`}>
                  {hoveredRisk.risk.kind === "piracy" ? <AlertTriangle size={15} /> : <CloudLightning size={15} />}
                </span>
                <div><strong>{hoveredRisk.risk.title}</strong><small>{hoveredRisk.risk.kind === "piracy" ? "MARITIME SECURITY" : "MARINE FORECAST"}</small></div>
              </div>
              <div className={`severity-pill ${hoveredRisk.risk.severity}`}>{hoveredRisk.risk.severity.toUpperCase()} RISK</div>
              <p>{hoveredRisk.risk.description}</p>
              {hoveredRisk.risk.kind === "weather" ? (
                <div className="risk-metrics">
                  <span>Wave height <b>{hoveredRisk.risk.waveHeightM?.toFixed(1) ?? "—"} m</b></span>
                  <span>Current <b>{hoveredRisk.risk.currentVelocityMs?.toFixed(2) ?? "—"} m/s</b></span>
                  <span>Forecast time <b>{hoveredRisk.risk.validAt}</b></span>
                </div>
              ) : (
                <div className="risk-metrics">
                  <span>Incident type <b>{hoveredRisk.risk.incidentType}</b></span>
                  <span>Incident date <b>{hoveredRisk.risk.incidentDate}</b></span>
                </div>
              )}
              <div className="risk-tooltip-footer"><span>Source: {hoveredRisk.risk.source}</span><span>{hoveredRisk.risk.kind === "weather" ? `Fetched ${new Date(hoveredRisk.risk.observedAt).toLocaleTimeString()}` : `Updated ${hoveredRisk.risk.updatedAt}`}</span></div>
              {"sourceUrl" in hoveredRisk.risk && hoveredRisk.risk.sourceUrl && <a href={hoveredRisk.risk.sourceUrl} target="_blank" rel="noreferrer">Open source advisory ↗</a>}
            </div>
          )}
      {feedError && viewMode === "map" && <div className="feed-error">{feedError}</div>}
      {transitionStatus !== "idle" && <div className="transition-label"><span className="transition-spinner" />{transitionStatus === "to-map" ? "UNFOLDING THE WORLD" : "RETURNING TO ORBIT"}</div>}
      {viewMode === "globe" && <div className="hero-footer"><span>EARTH · OUR SHARED FRONTIER</span><span>© AI CAPTAIN</span></div>}
    </main>
  );
}
