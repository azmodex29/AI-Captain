export interface MarineRiskZone {
  id: string;
  kind: "weather";
  title: string;
  severity: "moderate" | "high" | "extreme";
  latitude: number;
  longitude: number;
  radiusKm: number;
  waveHeightM: number | null;
  currentVelocityMs: number | null;
  observedAt: string;
  validAt: string;
  source: string;
  description: string;
}

const MARINE_SAMPLE_POINTS = [
  { name: "North Atlantic west", latitude: 50, longitude: -40 },
  { name: "North Atlantic central", latitude: 42, longitude: -30 },
  { name: "North Atlantic east", latitude: 35, longitude: -15 },
  { name: "Tropical Atlantic west", latitude: 15, longitude: -55 },
  { name: "Tropical Atlantic central", latitude: 5, longitude: -30 },
  { name: "Tropical Atlantic east", latitude: 10, longitude: -10 },
  { name: "South Atlantic north", latitude: -10, longitude: -20 },
  { name: "South Atlantic central", latitude: -25, longitude: -15 },
  { name: "South Atlantic south", latitude: -42, longitude: -10 },
  { name: "North Pacific west", latitude: 45, longitude: -165 },
  { name: "North Pacific central", latitude: 38, longitude: -145 },
  { name: "North Pacific east", latitude: 30, longitude: -125 },
  { name: "Tropical Pacific west", latitude: 10, longitude: 150 },
  { name: "Tropical Pacific central", latitude: 0, longitude: -150 },
  { name: "Tropical Pacific east", latitude: 5, longitude: -115 },
  { name: "South Pacific west", latitude: -20, longitude: 165 },
  { name: "South Pacific central", latitude: -35, longitude: -150 },
  { name: "South Pacific east", latitude: -40, longitude: -115 },
  { name: "Arabian Sea", latitude: 15, longitude: 62 },
  { name: "Central Indian Ocean", latitude: -10, longitude: 80 },
  { name: "South Indian Ocean", latitude: -30, longitude: 85 },
  { name: "Bay of Bengal", latitude: 12, longitude: 88 },
  { name: "South China Sea", latitude: 12, longitude: 115 },
  { name: "Philippine Sea", latitude: 20, longitude: 140 },
  { name: "Coral Sea", latitude: -18, longitude: 155 },
  { name: "Tasman Sea", latitude: -40, longitude: 160 },
  { name: "Southern Ocean Indian", latitude: -50, longitude: 65 },
  { name: "Southern Ocean Pacific", latitude: -55, longitude: -150 },
  { name: "North Sea", latitude: 57, longitude: 3 },
  { name: "Norwegian Sea", latitude: 65, longitude: 5 },
  { name: "Mediterranean west", latitude: 38, longitude: 5 },
  { name: "Mediterranean east", latitude: 35, longitude: 25 },
  { name: "Caribbean Sea", latitude: 15, longitude: -75 },
  { name: "Gulf of Mexico", latitude: 25, longitude: -90 },
  { name: "Bering Sea", latitude: 58, longitude: -175 },
  { name: "Sea of Japan", latitude: 40, longitude: 135 }
];

interface MarineResponse {
  current?: {
    time?: string;
    wave_height?: number | null;
    ocean_current_velocity?: number | null;
  };
}

function classifyWaveHeight(height: number): MarineRiskZone["severity"] | null {
  // Initial screening thresholds only; vessel-specific limits must replace these.
  if (height >= 6) return "extreme";
  if (height >= 4) return "high";
  if (height >= 2.5) return "moderate";
  return null;
}

export async function fetchMarineRiskZones(signal?: AbortSignal): Promise<MarineRiskZone[]> {
  const tasks = MARINE_SAMPLE_POINTS.map((point) => async () => {
      const params = new URLSearchParams({
        latitude: String(point.latitude),
        longitude: String(point.longitude),
        current: "wave_height,ocean_current_velocity",
        timezone: "UTC",
        cell_selection: "sea",
      });
      const response = await fetch(`https://marine-api.open-meteo.com/v1/marine?${params}`, {
        signal,
        headers: { Accept: "application/json" },
      });
      if (!response.ok) throw new Error(`Marine API returned ${response.status}`);
      const data = (await response.json()) as MarineResponse;
      const current = data.current;
      const waveHeight = typeof current?.wave_height === "number" ? current.wave_height : null;
      const currentVelocity = typeof current?.ocean_current_velocity === "number"
        ? current.ocean_current_velocity : null;
      if (waveHeight === null) return null;
      const severity = classifyWaveHeight(waveHeight);
      if (!severity) return null;
      return {
        id: `weather-${point.name.toLowerCase().replaceAll(" ", "-")}`,
        kind: "weather" as const,
        title: `Elevated sea state — ${point.name}`,
        severity,
        latitude: point.latitude,
        longitude: point.longitude,
        radiusKm: 300,
        waveHeightM: waveHeight,
        currentVelocityMs: currentVelocity,
        observedAt: new Date().toISOString(),
        validAt: current?.time ?? new Date().toISOString(),
        source: "Open-Meteo Marine API",
        description: `Modelled significant wave height is ${waveHeight.toFixed(1)} m. This is a broad-area screening indicator, not a vessel-specific safety assessment.`,
      };
    });
  const results: PromiseSettledResult<MarineRiskZone | null>[] = [];
  for (let index = 0; index < tasks.length; index += 6) {
    results.push(...await Promise.allSettled(tasks.slice(index, index + 6).map((task) => task())));
  }

  const successfulRequests = results.filter((result) => result.status === "fulfilled").length;
  if (successfulRequests === 0) {
    throw new Error("Marine forecast service could not be reached for any sample point.");
  }
  return results.flatMap((result) =>
    result.status === "fulfilled" && result.value ? [result.value] : [],
  );
}
