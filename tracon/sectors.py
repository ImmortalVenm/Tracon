"""Build a playable sector around any US airport from the bundled airport index.

The index (tracon/data/us_airports.json.gz) comes from OurAirports (public
domain, largely FAA-derived): airports with paved runways of 3,000 ft or more,
their runway ends, and VOR/VORTAC/TACAN navaids. Fixes, airways and published
procedures are not in it; press U in the menu (FAA CIFP) to add those.
"""
import gzip
import json
import math
import os

from . import paths

DATA = os.path.join(os.path.dirname(os.path.abspath(__file__)), "data", "us_airports.json.gz")
_cache = None


def _index():
    global _cache
    if _cache is None:
        with gzip.open(DATA, "rt", encoding="utf-8") as f:
            _cache = json.load(f)
    return _cache


def _nm(la1, lo1, la2, lo2):
    k = math.cos(math.radians((la1 + la2) / 2))
    return math.hypot((la2 - la1) * 60, (lo2 - lo1) * 60 * k)


def find(code):
    """Look up an airport by ICAO (KSMX), FAA/IATA-style code without K (SMX), or ident."""
    code = (code or "").strip().upper()
    if not code:
        return None
    apts = _index()["airports"]
    for a in apts:
        if a["id"] == code:
            return a
    if len(code) == 3:
        for a in apts:
            if a["id"] == "K" + code:
                return a
    return None


def search(text, limit=8):
    """Airports whose code, name or city contains the text (for the picker)."""
    t = (text or "").strip().upper()
    if len(t) < 2:
        return []
    hits = []
    for a in _index()["airports"]:
        score = 0 if a["id"] in (t, "K" + t) else 1 if a["id"].startswith(t) else \
            2 if t in a["name"] else 3 if t in a.get("city", "").upper() else None
        if score is not None:
            hits.append((score, {"L": 0, "M": 1, "S": 2}.get(a["size"], 3), a["id"], a))
    hits.sort(key=lambda h: h[:3])
    return [h[3] for h in hits[:limit]]


def build_sector(code, radius=None, name=None, max_airports=8):
    main = find(code)
    if main is None:
        raise ValueError(f"Airport {code} not found (US airports with a paved runway of 3,000 ft or more)")
    radius = radius or (40 if main["size"] == "L" else 35)
    lat0, lon0 = main["lat"], main["lon"]
    idx = _index()
    cands = []
    for a in idx["airports"]:
        d = _nm(lat0, lon0, a["lat"], a["lon"])
        if d > radius - 3:
            continue
        longest = max(r[4] for r in a["runways"])
        if a is not main and longest < 4000 and a["size"] == "S":
            continue
        cands.append((a is not main, {"L": 0, "M": 1, "S": 2}.get(a["size"], 3), -longest, d, a))
    cands.sort(key=lambda c: c[:4])
    chosen = [c[4] for c in cands[:max_airports]]

    airports = []
    for a in chosen:
        # landing ends, longest runway first; the airport's preferred (first) end is the default
        ends = sorted(a["runways"], key=lambda r: (-r[4], r[0]))
        rws = [{"id": r[0], "lat": r[1], "lon": r[2], "course": r[3], "len_ft": r[4]} for r in ends]
        weight = 6 if a is main else {"L": 4, "M": 2}.get(a["size"], 1)
        airports.append({"id": a["id"], "name": a["name"], "lat": a["lat"], "lon": a["lon"],
                         "elev": a["elev"], "weight": weight, "runways": rws})
    navaids = [{"id": n[0], "type": n[1], "lat": n[2], "lon": n[3]} for n in idx["navaids"]
               if _nm(lat0, lon0, n[2], n[3]) <= radius + 12]
    return {
        "name": name or f"{main['id']} {main['name']}"[:40],
        "note": "GAME DATA ONLY - NOT FOR NAVIGATION. Airports, runway ends and navaids from OurAirports "
                "(public domain, largely FAA-derived). Entry/exit gates are named after the nearest navaid. "
                "Press U in the menu to add real FAA fixes, airways and procedures.",
        "source": {"airports": "OurAirports"},
        "center": [lat0, lon0],
        "radius_nm": radius,
        "ceiling_ft": 17000,
        "main_airport": main["id"],
        "airports": airports,
        "navaids": navaids,
    }


def save_sector(code, radius=None):
    doc = build_sector(code, radius=radius)
    stem = doc["airports"][0]["id"].lower()
    out = os.path.join(paths.WRITE_AIRSPACES, f"{stem}.json")
    os.makedirs(os.path.dirname(out), exist_ok=True)
    with open(out, "w", encoding="utf-8") as f:
        json.dump(doc, f, indent=1)
    return out
