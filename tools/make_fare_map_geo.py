"""Writes marketing/fare_map_geo.json: the outlines the Pricing page's fare map draws (marketing/fare_map.py).

Run once; the output is committed, so the site's build needs no map data or network:

    npm pack us-atlas@3 && tar xzf us-atlas-3.*.tgz          # US Census cartographic boundaries, public domain
    python3 tools/make_fare_map_geo.py package/counties-10m.json

One Mercator projection for the whole area (marketing/fare_map.py xy, one degree of longitude = 500 units), so
switching state zooms the same map. Holds New Jersey, New York and Connecticut (each with its county lines) and the
neighbouring states drawn grey around them, trimmed to the area shown and thinned to points 0.9 units apart.
"""
from __future__ import annotations

import json
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))
from marketing.fare_map import xy  # noqa: E402

FIPS = {"NJ": "34", "NY": "36", "CT": "09"}
CONTEXT = {"42": "PA", "25": "MA", "44": "RI", "10": "DE", "24": "MD", "50": "VT"}
AREA = (-76.4, -71.0, 38.5, 42.9)   # what is drawn at all (lon0, lon1, lat0, lat1)


def main(path: str) -> None:
    topo = json.load(open(path))
    (sx, sy), (tx, ty) = topo["transform"]["scale"], topo["transform"]["translate"]
    arcs = []
    for arc in topo["arcs"]:                                  # quantized, delta-encoded
        x = y = 0
        pts = []
        for dx, dy in arc:
            x += dx
            y += dy
            pts.append((x * sx + tx, y * sy + ty))
        arcs.append(pts)

    def ring(ids):
        pts = []
        for i in ids:
            a = arcs[i] if i >= 0 else arcs[~i][::-1]
            pts.extend(a if not pts else a[1:])
        return pts

    def rings_of(g):
        if g["type"] == "Polygon":
            return [ring(r) for r in g["arcs"]]
        return [ring(r) for poly in g["arcs"] for r in poly] if g["type"] == "MultiPolygon" else []

    def inside(r):
        lons, lats = [p[0] for p in r], [p[1] for p in r]
        return not (max(lons) < AREA[0] or min(lons) > AREA[1] or max(lats) < AREA[2] or min(lats) > AREA[3])

    def d_of(rings, close=True, step=0.9):
        out = []
        for r in rings:
            if not inside(r):
                continue
            pts = [xy(*p) for p in r]
            keep = [pts[0]]
            for p in pts[1:]:
                if abs(p[0] - keep[-1][0]) + abs(p[1] - keep[-1][1]) >= step:
                    keep.append(p)
            if close and len(keep) < 4:
                continue
            out.append("M" + "L".join(f"{x:.1f},{y:.1f}" for x, y in keep) + ("Z" if close else ""))
        return "".join(out)

    def county_lines(fips):                                   # county borders inside the state: arcs used twice
        use = {}
        for g in topo["objects"]["counties"]["geometries"]:
            if g["id"].startswith(fips):
                for r in (g["arcs"] if g["type"] == "Polygon" else [r for p in g["arcs"] for r in p]):
                    for i in r:
                        k = i if i >= 0 else ~i
                        use[k] = use.get(k, 0) + 1
        return [arcs[k] for k, n in use.items() if n >= 2]

    states = {g["id"]: rings_of(g) for g in topo["objects"]["states"]["geometries"]}
    out = {"source": "us-atlas 3 counties-10m (US Census cartographic boundaries, public domain)",
           "neighbours": [d_of(states[f]) for f in CONTEXT],
           "states": {st: d_of(states[f]) for st, f in FIPS.items()},
           "counties": {st: d_of(county_lines(f), close=False, step=0.6) for st, f in FIPS.items()}}
    dest = Path(__file__).resolve().parent.parent / "marketing" / "fare_map_geo.json"
    dest.write_text(json.dumps(out, separators=(",", ":")))
    print(f"wrote {dest} ({dest.stat().st_size / 1024:.0f} KB)")


if __name__ == "__main__":
    main(sys.argv[1])
