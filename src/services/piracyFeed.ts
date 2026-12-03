import { apiUrl } from "./api";
export interface PiracyRiskZone {
  id: string;
  kind: "piracy";
  title: string;
  severity: "moderate" | "high" | "extreme";
  latitude: number;
  longitude: number;
  radiusKm: number;
  incidentType: string;
  incidentDate: string;
  source: string;
  sourceUrl?: string;
  updatedAt: string;
  description: string;
}

interface PiracyFeedResponse {
  updatedAt?: string;
  sourceSummary?: string;
  features?: Array<{
    type: "Feature";
    id?: string | number;
    geometry?: { type: "Point"; coordinates: [number, number] };
    properties?: Record<string, unknown>;
  }>;
}

/**
 * Hybrid feed contract:
 * A server-side adapter should normalize verified IMO / UKMTO public advisories
 * and any licensed commercial feed to this GeoJSON-like response.
 *
 * Configure PIRACY_FEED_URL on the FastAPI backend. No synthetic "live" zones
 * are displayed when no verified feed is configured.
 */
export interface PiracyFeedResult {
  zones: PiracyRiskZone[];
  configured: boolean;
}

export async function fetchPiracyRiskZones(signal?: AbortSignal): Promise<PiracyFeedResult> {
  // The FastAPI backend proxies the configured provider. Provider credentials
  // are never exposed in Vite client-side environment variables.
  const response = await fetch(apiUrl("/api/intelligence/piracy"), {
    signal,
    headers: { Accept: "application/json" },
  });
  if (!response.ok) throw new Error(`Piracy feed returned ${response.status}`);
  const payload = (await response.json()) as PiracyFeedResponse & { configured?: boolean };
  const zones = (payload.features ?? []).flatMap((feature, index) => {
    const coordinates = feature.geometry?.coordinates;
    const properties = feature.properties ?? {};
    const lon = coordinates?.[0];
    const lat = coordinates?.[1];
    if (typeof lon !== "number" || typeof lat !== "number") return [];
    const classification = String(properties.classification ?? "security advisory");
    const validSeverity = ["moderate", "high", "extreme"].includes(String(properties.severity))
      ? String(properties.severity) as PiracyRiskZone["severity"] : "moderate";
    return [{
      id: String(feature.id ?? `piracy-${index}`),
      kind: "piracy" as const,
      title: String(properties.title ?? "Maritime security advisory"),
      severity: validSeverity,
      latitude: lat,
      longitude: lon,
      radiusKm: Number(properties.radiusKm ?? 120),
      incidentType: classification,
      incidentDate: String(properties.incidentDate ?? properties.date ?? "Date not supplied"),
      source: String(properties.source ?? "Unspecified source"),
      sourceUrl: typeof properties.sourceUrl === "string" ? properties.sourceUrl : undefined,
      updatedAt: String(properties.updatedAt ?? payload.updatedAt ?? "Timestamp not supplied"),
      description: String(properties.description ?? "No further details supplied by the source."),
    }];
  });
  return { zones, configured: payload.configured === true };
}
