# AI Captain piracy / maritime-security feed contract

## Why an adapter is required

The public IMO piracy reporting pages describe incident reports and GISIS reporting access, but do not provide an unauthenticated browser-ready live JSON API. UKMTO advisories are public operational information, but should not be treated as a complete or independently verified global incident database.

AI Captain therefore consumes a normalized feed from a backend adapter. The adapter can ingest public IMO / UKMTO material and, when licensed, a commercial maritime-intelligence provider. It must preserve source attribution, incident classification, timestamps, and uncertainty.

## Configure

Set `PIRACY_FEED_URL` and optionally `PIRACY_FEED_API_KEY` in the backend environment. The FastAPI endpoint `/api/intelligence/piracy` proxies that normalized feed. Provider credentials stay on the backend and must never be placed in a `VITE_` variable.

## Response format

Return a GeoJSON-like `FeatureCollection`:

```json
{
  "type": "FeatureCollection",
  "updatedAt": "2026-12-02T08:00:00Z",
  "features": [
    {
      "type": "Feature",
      "id": "advisory-unique-id",
      "geometry": {
        "type": "Point",
        "coordinates": [48.2, 12.7]
      },
      "properties": {
        "kind": "piracy",
        "title": "Maritime security advisory",
        "classification": "reported piracy attempt",
        "severity": "high",
        "incidentDate": "2026-12-01T18:20:00Z",
        "radiusKm": 120,
        "source": "UKMTO / IMO / licensed provider",
        "sourceUrl": "https://source.example/advisory",
        "updatedAt": "2026-12-02T08:00:00Z",
        "description": "Source-grounded summary of the advisory."
      }
    }
  ]
}
```

Coordinates are `[longitude, latitude]` in WGS84. Only verified or explicitly qualified advisories should be returned. Keep piracy, armed robbery, suspicious approach, attempted attack, and other maritime-security categories distinct; do not relabel every security event as piracy.

## UI behavior

- No configured endpoint: show "Feed not connected" and draw no piracy zones.
- Empty configured feed: show no current advisories; do not infer a low-risk area.
- Each record is rendered as a translucent circular screening zone centered on the supplied point and radius.
- Hover details show classification, severity, incident date, source, update time, description, and source link.
- `severity` must be `moderate`, `high`, or `extreme`. Unknown values are downgraded to `moderate` in the current frontend and should be corrected by the backend.

## Operational warning

These map layers are situational-awareness aids, not navigational advice or a guarantee of safety. Reporting coverage is incomplete and voluntary; absence of a reported incident does not mean an area is safe. A production system should display source coverage, confidence, validity windows, and stale-data warnings.
