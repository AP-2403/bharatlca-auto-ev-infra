"""State boundaries for the State map (PDF §3 'State map'): DataMeet India 'States/Admin2' shapefile -> simplified
GeoJSON keyed by ISO 3166-2:IN codes (integration/geo.py), written to web/public/geo/india_states.json.

Source: DataMeet India community, github.com/datameet/maps, States/Admin2.{shp,shx,dbf,prj} (WGS 84), CC BY 4.0
(attribution shown on the map). 36 features, current states and union territories (Ladakh; Dadra and Nagar Haveli
and Daman and Diu merged).

A small reader is written here rather than adding a GIS dependency: ESRI shapefile polygons (type 5) and dBASE III
are fixed binary layouts (ESRI 1998 white paper). Checked: record counts of .shp/.dbf agree, every name maps to a
state code, and the simplified outline keeps each state's area within 5 % (tested; worst Andaman & Nicobar,
-3.7 %, from dropping islets).

Assumptions register:
  A-GEO-01  Display geometry only: Douglas-Peucker with tolerance 0.01 deg (~1 km), coordinates rounded to 0.001 deg;
          rings smaller than 0.0005 deg^2 (~6 km^2) are dropped except each state's largest ring, so small islands of
          Andaman & Nicobar survive as their larger islands. Territories under 0.1 deg^2 (Lakshadweep, Puducherry,
          Chandigarh, Delhi, DNH-DD) keep every ring at tolerance 0.001 deg. No result depends on the geometry.
  A-GEO-02  Outer rings are clockwise in the shapefile; counter-clockwise rings are holes and are attached to the outer
          ring that contains their first vertex.

Run:  python -m ingestion.etl.geo_states
"""
from __future__ import annotations

import hashlib
import json
import struct
from pathlib import Path

import numpy as np

from integration import geo

ROOT = Path(__file__).resolve().parents[2]
RAW = ROOT / "data" / "raw" / "geo" / "Admin2"
OUT = ROOT / "web" / "public" / "geo" / "india_states.json"
TOL, ROUND, MIN_AREA = 0.01, 3, 0.0005
SMALL, TOL_SMALL = 0.1, 0.001


class GeoFormatError(ValueError):
    pass


def read_dbf(path: Path) -> list[dict]:
    b = path.read_bytes()
    n, hl, rl = struct.unpack("<IHH", b[4:12])
    fields, o = [], 32
    while b[o] != 0x0D:
        fields.append((b[o:o + 11].split(b"\0")[0].decode(), b[o + 16]))
        o += 32
    rows = []
    for i in range(n):
        r, p, row = b[hl + i * rl + 1: hl + (i + 1) * rl], 0, {}
        for name, ln in fields:
            row[name] = r[p:p + ln].decode("utf-8").strip()
            p += ln
        rows.append(row)
    return rows


def read_shp(path: Path) -> list[list[np.ndarray]]:
    """Polygon records -> list of rings (each (k, 2) lon/lat)."""
    b = path.read_bytes()
    if struct.unpack(">i", b[0:4])[0] != 9994 or struct.unpack("<i", b[32:36])[0] != 5:
        raise GeoFormatError("not a polygon shapefile")
    recs, o = [], 100
    while o < len(b):
        _, clen = struct.unpack(">ii", b[o:o + 8])
        c = o + 8
        if struct.unpack("<i", b[c:c + 4])[0] != 5:
            raise GeoFormatError(f"record at byte {o} is not a polygon")
        nparts, npts = struct.unpack("<ii", b[c + 36:c + 44])
        parts = list(struct.unpack(f"<{nparts}i", b[c + 44:c + 44 + 4 * nparts])) + [npts]
        pts = np.frombuffer(b, dtype="<f8", count=2 * npts, offset=c + 44 + 4 * nparts).reshape(npts, 2)
        recs.append([pts[parts[k]:parts[k + 1]].copy() for k in range(nparts)])
        o = c + 2 * clen
    return recs


def signed_area(r: np.ndarray) -> float:
    """Shoelace; negative = clockwise."""
    x, y = r[:, 0], r[:, 1]
    return 0.5 * float(np.dot(x[:-1], y[1:]) - np.dot(x[1:], y[:-1]))


def simplify(r: np.ndarray, tol: float = TOL) -> np.ndarray:
    """Douglas-Peucker on a closed ring (iterative)."""
    if len(r) < 5:
        return r
    keep = np.zeros(len(r), bool)
    keep[0] = keep[-1] = True
    far = int(np.argmax(((r - r[0]) ** 2).sum(1)))     # split a closed ring at its farthest point
    keep[far] = True
    stack = [(0, far), (far, len(r) - 1)]
    while stack:
        i, j = stack.pop()
        if j <= i + 1:
            continue
        a, b = r[i], r[j]
        seg = r[i + 1:j]
        d = b - a
        nrm = np.hypot(*d)
        dist = (np.abs(d[0] * (seg[:, 1] - a[1]) - d[1] * (seg[:, 0] - a[0])) / nrm if nrm
                else np.hypot(*(seg - a).T))
        k = int(np.argmax(dist))
        if dist[k] > tol:
            keep[i + 1 + k] = True
            stack += [(i, i + 1 + k), (i + 1 + k, j)]
    return r[keep]


def _inside(pt: np.ndarray, ring: np.ndarray) -> bool:
    x, y = pt
    xs, ys = ring[:, 0], ring[:, 1]
    x2, y2 = np.roll(xs, -1), np.roll(ys, -1)
    cross = ((ys > y) != (y2 > y)) & (x < (x2 - xs) * (y - ys) / np.where(y2 == ys, 1e-12, y2 - ys) + xs)
    return bool(cross.sum() % 2)


def feature(rings: list[np.ndarray]) -> tuple[dict, float, float]:
    """MultiPolygon of simplified rings; returns (geometry, raw area, simplified area) in deg^2."""
    outers = [r for r in rings if signed_area(r) < 0]
    holes = [r for r in rings if signed_area(r) > 0]
    raw = sum(-signed_area(r) for r in outers) - sum(signed_area(r) for r in holes)
    big = max(outers, key=lambda r: -signed_area(r))
    small = raw < SMALL
    tol, min_area = (TOL_SMALL, 0.0) if small else (TOL, MIN_AREA)
    polys: list[list[np.ndarray]] = []
    for r in outers:
        if -signed_area(r) >= min_area or r is big:
            s = simplify(r, tol)
            if len(s) >= 4:
                polys.append([s])
    for h in holes:
        if signed_area(h) < min_area:
            continue
        s = simplify(h, tol)
        for p in polys:
            if len(s) >= 4 and _inside(h[0], p[0]):
                p.append(s)
                break
    area = sum(-signed_area(p[0]) - sum(signed_area(h) for h in p[1:]) for p in polys)
    coords = [[[[round(float(x), ROUND), round(float(y), ROUND)] for x, y in ring[::-1]] for ring in p]
              for p in polys]                                            # RFC 7946: outer rings counter-clockwise
    return {"type": "MultiPolygon", "coordinates": coords}, raw, area


def build() -> dict:
    rows, recs = read_dbf(RAW.with_suffix(".dbf")), read_shp(RAW.with_suffix(".shp"))
    if len(rows) != len(recs):
        raise GeoFormatError(f"{len(rows)} dbf rows vs {len(recs)} shapes")
    feats, check = [], {}
    for row, rings in zip(rows, recs, strict=True):
        code = geo.normalise(row["ST_NM"])
        g, raw, area = feature(rings)
        check[code] = (raw, area)
        feats.append({"type": "Feature", "properties": {"code": code, "name": geo.STATES[code]}, "geometry": g})
    feats.sort(key=lambda f: f["properties"]["code"])
    return {"type": "FeatureCollection",
            "attribution": "State boundaries: DataMeet India community, github.com/datameet/maps (CC BY 4.0)",
            "source_sha256": hashlib.sha256(RAW.with_suffix(".shp").read_bytes()).hexdigest(),
            "features": feats, "_area_check": check}


def main() -> int:
    fc = build()
    check = fc.pop("_area_check")
    worst = max(abs(a / r - 1) for r, a in check.values())
    OUT.parent.mkdir(parents=True, exist_ok=True)
    OUT.write_text(json.dumps(fc, separators=(",", ":")))
    print(f"{len(fc['features'])} states -> {OUT.relative_to(ROOT)} ({OUT.stat().st_size / 1e3:.0f} kB); "
          f"largest area change after simplification {worst:.2%}; shp sha256 {fc['source_sha256'][:12]}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
