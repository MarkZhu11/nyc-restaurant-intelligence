"""Build the simplified 2020 NTA boundary file used by the web maps.

The enrichment pipeline downloads the full-resolution NYC 2020 NTA boundaries
(NYC Open Data 9nt8-h7nd, about 12 MB). The browser only needs outlines at
city/neighborhood zoom, so this script keeps the NTA code, name, borough and
type, simplifies each ring with Douglas-Peucker and rounds coordinates.

Usage:
    python scripts/build_nta_boundaries.py data/enrichment/raw/<date>/<run>/nta2020.geojson

Writes web/data/nta2020.json (GeoJSON with a .json name so any static host serves it as JSON).
"""

from __future__ import annotations

import argparse
import json
import math
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
DEFAULT_OUTPUT = ROOT / "web" / "data" / "nta2020.json"
# About 9 m east-west and 11 m north-south at New York's latitude.
DEFAULT_TOLERANCE = 0.0001
PRECISION = 5


def _perpendicular_distance(point, start, end) -> float:
    (x, y), (x1, y1), (x2, y2) = point, start, end
    dx, dy = x2 - x1, y2 - y1
    if dx == 0 and dy == 0:
        return math.hypot(x - x1, y - y1)
    t = ((x - x1) * dx + (y - y1) * dy) / (dx * dx + dy * dy)
    t = max(0.0, min(1.0, t))
    return math.hypot(x - (x1 + t * dx), y - (y1 + t * dy))


def simplify_line(points: list, tolerance: float) -> list:
    """Iterative Douglas-Peucker; keeps the first and last point."""
    if len(points) < 3:
        return points
    keep = [False] * len(points)
    keep[0] = keep[-1] = True
    stack = [(0, len(points) - 1)]
    while stack:
        first, last = stack.pop()
        max_distance, index = 0.0, first
        for i in range(first + 1, last):
            distance = _perpendicular_distance(points[i], points[first], points[last])
            if distance > max_distance:
                max_distance, index = distance, i
        if max_distance > tolerance:
            keep[index] = True
            stack.append((first, index))
            stack.append((index, last))
    return [point for point, kept in zip(points, keep, strict=True) if kept]


def simplify_ring(ring: list, tolerance: float) -> list | None:
    simplified = simplify_line(ring, tolerance)
    if len(simplified) < 4:
        # Tiny islands collapse; keep the original ring so no NTA loses its shape.
        simplified = ring if len(ring) >= 4 else None
    if simplified is None:
        return None
    rounded = [[round(x, PRECISION), round(y, PRECISION)] for x, y in simplified]
    deduped = [rounded[0]]
    for point in rounded[1:]:
        if point != deduped[-1]:
            deduped.append(point)
    if deduped[0] != deduped[-1]:
        deduped.append(deduped[0])
    return deduped if len(deduped) >= 4 else None


def simplify_geometry(geometry: dict, tolerance: float) -> dict:
    polygons = (
        geometry["coordinates"] if geometry["type"] == "MultiPolygon" else [geometry["coordinates"]]
    )
    output = []
    for polygon in polygons:
        rings = [simplify_ring(ring, tolerance) for ring in polygon]
        if rings and rings[0] is not None:
            output.append([ring for ring in rings if ring is not None])
    if len(output) == 1:
        return {"type": "Polygon", "coordinates": output[0]}
    return {"type": "MultiPolygon", "coordinates": output}


def build(source: Path, output: Path, tolerance: float) -> dict:
    data = json.loads(source.read_text(encoding="utf-8"))
    features = []
    for feature in data["features"]:
        props = feature["properties"]
        features.append(
            {
                "type": "Feature",
                "properties": {
                    "nta_code": props["nta2020"],
                    "nta_name": props["ntaname"],
                    "borough": props["boroname"],
                    # 0 = residential NTA; others are parks, airports, cemeteries, etc.
                    "nta_type": props.get("ntatype"),
                },
                "geometry": simplify_geometry(feature["geometry"], tolerance),
            }
        )
    features.sort(key=lambda item: item["properties"]["nta_code"])
    collection = {
        "type": "FeatureCollection",
        "source": "NYC Open Data 9nt8-h7nd (2020 Neighborhood Tabulation Areas), simplified",
        "tolerance_degrees": tolerance,
        "features": features,
    }
    output.parent.mkdir(parents=True, exist_ok=True)
    output.write_text(json.dumps(collection, separators=(",", ":")), encoding="utf-8")
    return collection


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    parser.add_argument("source", type=Path, help="Full-resolution nta2020.geojson")
    parser.add_argument("--output", type=Path, default=DEFAULT_OUTPUT)
    parser.add_argument("--tolerance", type=float, default=DEFAULT_TOLERANCE)
    args = parser.parse_args()
    collection = build(args.source, args.output, args.tolerance)
    size_kb = args.output.stat().st_size / 1024
    print(f"Wrote {len(collection['features'])} NTAs to {args.output} ({size_kb:.0f} KB)")


if __name__ == "__main__":
    main()
