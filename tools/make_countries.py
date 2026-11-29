"""Tekee static/countries.json Natural Earthin 1:50m maista (public domain) toistinkarttaa varten.

Käyttö: python tools/make_countries.py ne_50m_admin_0_countries.geojson bmmonitor/static/countries.json
Jokaiselle maalle ISO 3166-1 alpha-2 -koodi, yksinkertaistetut renkaat (Douglas–Peucker) ja näkymälaatikko
(emämaa ja sen lähellä olevat alueet – ei esim. Ranskan Guayanaa tai Alaskaa).
"""
import json
import math
import sys

TOL = 0.04          # astetta (~4 km)
MIN_AREA = 0.02     # neliöasteet: pienemmät saaret pois, ellei maa ole muuten tyhjä


def dp(pts, tol):
    if len(pts) < 4:
        return pts
    keep = [False] * len(pts)
    keep[0] = keep[-1] = True
    stack = [(0, len(pts) - 1)]
    while stack:
        a, b = stack.pop()
        ax, ay = pts[a]
        bx, by = pts[b]
        dx, dy = bx - ax, by - ay
        n = math.hypot(dx, dy) or 1e-12
        best, idx = 0.0, -1
        for i in range(a + 1, b):
            px, py = pts[i]
            d = abs(dy * px - dx * py + bx * ay - by * ax) / n
            if d > best:
                best, idx = d, i
        if best > tol and idx > 0:
            keep[idx] = True
            stack += [(a, idx), (idx, b)]
    return [p for p, k in zip(pts, keep) if k]


def area(r):
    return abs(sum(r[i][0] * r[i + 1][1] - r[i + 1][0] * r[i][1] for i in range(len(r) - 1))) / 2


def bbox(rings):
    xs = [p[0] for r in rings for p in r]
    ys = [p[1] for r in rings for p in r]
    return [min(xs), min(ys), max(xs), max(ys)]


def main(src, dst):
    feats = json.load(open(src, encoding="utf-8"))["features"]
    out = []
    for f in feats:
        p = f["properties"]
        a2 = p.get("ISO_A2_EH") or p.get("ISO_A2")
        if not a2 or a2 == "-99":
            continue
        g = f["geometry"]
        polys = g["coordinates"] if g["type"] == "MultiPolygon" else [g["coordinates"]]
        rings = [poly[0] for poly in polys]                       # ulkorenkaat (järvet ym. reiät pois)
        rings.sort(key=area, reverse=True)
        main_ring = rings[0]
        mb = bbox([main_ring])
        big = [r for r in rings if area(r) >= MIN_AREA] or rings[:1]
        # näkymä: emämaa + alueet, joiden keskipiste on enintään 5° emämaan laatikosta
        near = []
        for r in big:
            b = bbox([r])
            cx, cy = (b[0] + b[2]) / 2, (b[1] + b[3]) / 2
            if mb[0] - 5 <= cx <= mb[2] + 5 and mb[1] - 5 <= cy <= mb[3] + 5:
                near.append(r)
        view = [round(v, 2) for v in bbox(near)]
        simp = []
        for r in big:
            mid = len(r) // 2                                       # suljettu rengas: kaksi puoliskoa
            s = dp(r[:mid + 1], TOL) + dp(r[mid:], TOL)[1:]
            if len(s) >= 4:
                simp.append([c for x, y in s for c in (round(x, 2), round(y, 2))])
        if not simp:
            continue
        prev = next((c for c in out if c["c"] == a2), None)
        if prev:                                                    # sama koodi kahdesti (esim. osat) → yhdistä
            prev["r"] += simp
            continue
        out.append({"c": a2, "v": view, "r": simp})
    out.sort(key=lambda c: c["c"])
    json.dump({"src": "Natural Earth 1:50m admin-0 countries (public domain), simplified", "countries": out},
              open(dst, "w", encoding="utf-8"), separators=(",", ":"))
    print(len(out), "maata")


if __name__ == "__main__":
    main(sys.argv[1], sys.argv[2])
