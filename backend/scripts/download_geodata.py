from __future__ import annotations

import io
import zipfile
from pathlib import Path

import geopandas as gpd
import httpx
from shapely.geometry import mapping
from shapely.ops import unary_union

ROOT = Path(__file__).resolve().parents[1]
DATA = ROOT / "data"
DATA.mkdir(parents=True, exist_ok=True)

SOURCES = {
    "land": "https://naciscdn.org/naturalearth/10m/physical/ne_10m_land.zip",
    "minor_islands": "https://naciscdn.org/naturalearth/10m/physical/ne_10m_minor_islands.zip",
}


def main():
    geometries = []
    for name, url in SOURCES.items():
        print(f"Downloading Natural Earth {name}...")
        response = httpx.get(url, timeout=90, follow_redirects=True)
        response.raise_for_status()
        archive_path = DATA / f"{name}.zip"
        archive_path.write_bytes(response.content)
        # Read the downloaded local shapefile archive for reproducible processing.
        gdf = gpd.read_file(archive_path)
        gdf = gdf.to_crs("EPSG:4326")
        geometries.extend([geom for geom in gdf.geometry if geom is not None and not geom.is_empty])
        print(f"  loaded {len(gdf)} {name} geometries")

    land = unary_union(geometries)
    output = {"type": "Feature", "properties": {
        "source": "Natural Earth 1:10m land and minor islands",
        "downloaded_at": __import__("datetime").datetime.now(__import__("datetime").timezone.utc).isoformat(),
        "license": "Public domain; retain source attribution in project documentation",
    }, "geometry": mapping(land)}
    path = DATA / "land_union.geojson"
    path.write_text(__import__("json").dumps(output), encoding="utf-8")
    print(f"Wrote {path} ({path.stat().st_size / 1_000_000:.2f} MB)")


if __name__ == "__main__":
    main()
