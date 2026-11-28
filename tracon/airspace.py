"""Loads an airspace JSON file and turns it into local-grid objects.

Format 1: hand-made (runway courses, made-up gates).
Format 2: built from FAA CIFP by `main.py --faa-update` (real thresholds,
          fixes, airways, Class B/C/D outlines, SIDs, STARs, approaches).
"""
import json
import math
from dataclasses import dataclass, field

from .geo import Projection, move, angle_diff, bearing, dist


@dataclass
class Runway:
    airport: "Airport"
    id: str
    course: float          # true landing course
    len_ft: float
    thr_x: float = 0.0     # landing threshold, local NM
    thr_y: float = 0.0
    end_x: float = 0.0     # far end (departure end)
    end_y: float = 0.0

    @property
    def name(self):
        return f"{self.airport.id[1:]}{self.id}"


@dataclass
class RouteFix:
    id: str
    x: float
    y: float
    alt: tuple = None      # (code, a1, a2): '@' at, '+' at/above, '-' at/below, 'B' between
    spd: int = None
    faf: bool = False

    def alt_text(self):
        if not self.alt:
            return ""
        c, a1, a2 = self.alt
        h = lambda v: f"{v // 100:03d}" if v and v >= 1000 else (str(v) if v else "")
        if c == "B" and a2:
            return f"{h(a2)}-{h(a1)}"
        return {"+": f"{h(a1)}+", "-": f"{h(a1)}-"}.get(c, h(a1))


@dataclass
class Route:
    type: str
    trans: str
    fixes: list


@dataclass
class Procedure:
    id: str
    kind: str              # STAR / SID / APP
    routes: list
    name: str = ""
    rwy: str = None
    app_type: str = ""

    def build(self, trans=None, runway=None):
        """Join transition + common + runway pieces into one fix list."""
        if self.kind == "APP":
            final = [r for r in self.routes if r.type != "A"]
            pre = [r for r in self.routes if r.type == "A" and (trans is None or r.trans == trans)]
            fx = (pre[0].fixes if (pre and trans) else []) + (final[0].fixes if final else [])
            return _dedupe(fx)
        if self.kind == "STAR":
            enr = [r for r in self.routes if r.type in "147F"]
            com = [r for r in self.routes if r.type in "258M"]
            rwy = [r for r in self.routes if r.type in "369S"]
        else:   # SID
            rwy = [r for r in self.routes if r.type in "14FT"]
            com = [r for r in self.routes if r.type in "25MV"]
            enr = [r for r in self.routes if r.type in "36S"]
        pick = lambda lst, key: next((r for r in lst if key and r.trans.startswith(key)), lst[0] if lst else None)
        rw = None
        if runway:
            rw = next((r for r in rwy if r.trans in (f"RW{runway}", f"RW{runway}B") or
                       (r.trans.startswith("RW") and r.trans[2:4] == runway[:2] and r.trans.endswith("B"))), None)
        if rw is None and rwy:
            rw = next((r for r in rwy if r.trans in ("ALL", "")), None)
        e = pick(enr, trans)
        parts = [e, com[0] if com else None, rw] if self.kind == "STAR" else [rw, com[0] if com else None, e]
        fx = []
        for p in parts:
            if p:
                fx += p.fixes
        return _dedupe(fx)

    def transitions(self):
        t = "147F" if self.kind == "STAR" else "36S" if self.kind == "SID" else "A"
        return [r.trans for r in self.routes if r.type in t]


def _dedupe(fixes):
    out = []
    for f in fixes:
        if f.id.startswith("RW") and f.id[2:3].isdigit():
            continue                      # runway threshold: the localizer logic flies that part
        if not out or out[-1].id != f.id:
            out.append(f)
    return out


@dataclass
class Airport:
    id: str
    name: str
    x: float
    y: float
    elev: float
    weight: float
    runways: list = field(default_factory=list)
    active: Runway = None
    stars: list = field(default_factory=list)
    sids: list = field(default_factory=list)
    approaches: list = field(default_factory=list)

    def runway(self, rid: str):
        rid = rid.upper()
        if rid.startswith("RW"):
            rid = rid[2:]
        rid = rid.lstrip("0") or "0"
        for r in self.runways:
            if r.id.lstrip("0") == rid:
                return r
        return None

    def pick_active(self, wind_dir):
        """Land into the wind: runway course closest to wind direction."""
        if wind_dir is None:
            self.active = self.runways[0]
        else:
            self.active = min(self.runways,
                              key=lambda r: (abs(angle_diff(wind_dir, r.course)) // 10, -r.len_ft))
        return self.active

    def approaches_for(self, rwy):
        rid = rwy.id
        return [p for p in self.approaches if p.rwy and p.rwy.lstrip("0") == rid.lstrip("0")]

    def best_approach(self, rwy, kind=None):
        apps = self.approaches_for(rwy)
        if kind:
            apps = [p for p in apps if p.app_type == kind or p.id.startswith(kind)]
        order = "ILRHPXVSDN"
        apps.sort(key=lambda p: (order.index(p.app_type) if p.app_type in order else 99, p.id))
        return apps[0] if apps else None


@dataclass
class Fix:
    id: str
    kind: str              # VORTAC / FIX / GATE / AIRPORT
    x: float
    y: float
    in_alt: int = 0
    exit_alt: int = 0
    bearing: float = 0.0
    spawn_x: float = None      # where traffic first appears (gates: on the boundary)
    spawn_y: float = None

    def __post_init__(self):
        if self.spawn_x is None:
            self.spawn_x, self.spawn_y = self.x, self.y


class Airspace:
    def __init__(self, path: str):
        with open(path, "r", encoding="utf-8") as f:
            d = json.load(f)
        self.raw = d
        self.format = int(d.get("format", 1))
        self.name = d.get("name", "TRACON")
        self.note = d.get("note", "")
        self.source = d.get("source", {})
        self.center = tuple(d["center"])
        self.radius = float(d.get("radius_nm", 50))
        self.ceiling = int(d.get("ceiling_ft", 17000))
        self.proj = Projection(*self.center)
        P = self.proj.to_xy

        self.fixes = {}
        self.airports = []
        for a in d["airports"]:
            x, y = P(a["lat"], a["lon"])
            ap = Airport(a["id"], a.get("name", a["id"]), x, y, a.get("elev", 0), a.get("weight", 1))
            ids = {r["id"]: r for r in a["runways"]}
            for r in a["runways"]:
                rw = Runway(ap, r["id"], float(r["course"]), float(r.get("len_ft", 6000)))
                if "lat" in r:                                   # real threshold (format 2)
                    rw.thr_x, rw.thr_y = P(r["lat"], r["lon"])
                    opp = _opposite_id(r["id"], ids)
                    if opp:
                        rw.end_x, rw.end_y = P(ids[opp]["lat"], ids[opp]["lon"])
                    else:
                        rw.end_x, rw.end_y = move(rw.thr_x, rw.thr_y, rw.course,
                                                  r.get("thr_to_thr_ft", rw.len_ft) / 6076.0)
                elif "le" in r:                                  # explicit ends
                    rw.thr_x, rw.thr_y = P(*r["le"])
                    rw.end_x, rw.end_y = P(*r["he"])
                else:
                    half = rw.len_ft / 6076.0 / 2.0
                    rw.thr_x, rw.thr_y = move(x, y, rw.course + 180, half)
                    rw.end_x, rw.end_y = move(x, y, rw.course, half)
                ap.runways.append(rw)
            procs = a.get("procedures", {})
            ap.stars = [self._proc(p, "STAR") for p in procs.get("stars", [])]
            ap.sids = [self._proc(p, "SID") for p in procs.get("sids", [])]
            ap.approaches = [self._proc(p, "APP") for p in procs.get("approaches", [])]
            ap.pick_active(None)
            self.airports.append(ap)

        for n in d.get("navaids", []):
            x, y = P(n["lat"], n["lon"])
            self.fixes[n["id"]] = Fix(n["id"], n.get("type", "VOR"), x, y)
        self.map_fixes = []
        for fx in d.get("fixes", []):
            x, y = P(fx["lat"], fx["lon"])
            if fx["id"] not in self.fixes:
                f = Fix(fx["id"], "ENRT" if fx.get("enroute") else "FIX", x, y)
                self.fixes[fx["id"]] = f
                self.map_fixes.append(f)

        self.gates = []
        for g in d.get("gates", []):
            x, y = move(0, 0, g["bearing"], self.radius - 1.0)
            self._add_gate(Fix(g["id"], "GATE", x, y, g.get("in_alt", 12000), g.get("exit_alt", 10000),
                               g["bearing"]))
        if not self.gates:
            self._auto_gates()

        for ap in self.airports:
            self.fixes.setdefault(ap.id, Fix(ap.id, "AIRPORT", ap.x, ap.y))
            self.fixes.setdefault(ap.id[1:], self.fixes[ap.id])

        self._approach_fixes()
        self.coast = [P(la, lo) for la, lo in d.get("coastline", [])]
        self.airways = [(w["name"], [P(p[1], p[2]) for p in w["pts"]]) for w in d.get("airways", [])]
        self.classes = [(s["cls"], s.get("name", ""), [P(p[0], p[1]) for p in s["pts"]])
                        for s in d.get("airspace", [])]

    # ------------------------------------------------------------------ build
    def _proc(self, p, kind):
        routes = []
        for r in p["routes"]:
            fx = []
            for f in r["fixes"]:
                x, y = self.proj.to_xy(f["lat"], f["lon"])
                fx.append(RouteFix(f["id"], x, y, tuple(f["alt"]) if f.get("alt") else None,
                                   f.get("spd"), bool(f.get("faf"))))
            routes.append(Route(r["type"], r["trans"], fx))
        return Procedure(p["id"], kind, routes, p.get("name", p["id"]), p.get("rwy"), p.get("type", ""))

    def _add_gate(self, g):
        self.gates.append(g)
        self.fixes.setdefault(g.id, g)

    def _auto_gates(self):
        """Eight entry/exit gates on the boundary, each named after the nearest real
        fix or navaid in that direction (FAA data) or a generic name."""
        cands = [f for f in self.fixes.values() if f.kind != "AIRPORT"]
        used = set()
        for i, b in enumerate(range(0, 360, 45)):
            bx, by = move(0, 0, b, self.radius - 1.0)
            best, bd = None, 1e9
            for f in cands:
                if f.id in used:
                    continue
                r = math.hypot(f.x, f.y)
                if r < self.radius * 0.6 or r > self.radius - 1.0:
                    continue
                d_ = dist(f.x, f.y, bx, by)
                if abs(angle_diff(bearing(0, 0, f.x, f.y), b)) < 20 and d_ < bd:
                    best, bd = f, d_
            in_alt = 11000 + (i % 3) * 2000
            if best is not None:
                used.add(best.id)
                gb = bearing(0, 0, best.x, best.y)
                gx, gy = move(0, 0, gb, self.radius - 1.0)
                # the exit/entry fix IS the real fix (so "DCT VTU" goes exactly there);
                # new traffic appears on the boundary in its direction
                g = Fix(best.id, "GATE", best.x, best.y, in_alt, in_alt - 1000, gb, gx, gy)
                self.gates.append(g)
            else:
                self._add_gate(Fix(f"GATE{b // 45 + 1}", "GATE", bx, by, in_alt, in_alt - 1000, b))

    def _approach_fixes(self):
        """Final approach fix (FAF, ~5 NM) and intermediate fix (IF, ~10 NM) on every
        runway's extended centreline. Named <airport><runway>F / I, e.g. SMX30F.
        FAA data: the published approach's FAF position and altitude are used."""
        for ap in self.airports:
            for rw in ap.runways:
                faf_d, faf_alt = 5.0, None
                proc = ap.best_approach(rw) if ap.approaches else None
                if proc is not None:
                    for f in proc.build():
                        if f.faf:
                            along = ((f.x - rw.thr_x) * -math.sin(math.radians(rw.course)) +
                                     (f.y - rw.thr_y) * -math.cos(math.radians(rw.course)))
                            if 2.5 < along < 12:
                                faf_d = along
                                if f.alt and f.alt[1] and f.alt[1] > ap.elev + 500:
                                    faf_alt = f.alt[1]
                            break
                if faf_alt is None:
                    faf_alt = int(math.ceil((ap.elev + faf_d * 318) / 100.0) * 100)
                rw.faf_dist, rw.faf_alt = faf_d, faf_alt
                rw.faf_x, rw.faf_y = move(rw.thr_x, rw.thr_y, rw.course + 180, faf_d)
                rw.if_x, rw.if_y = move(rw.thr_x, rw.thr_y, rw.course + 180, faf_d + 5)
                base = f"{ap.id[1:] if len(ap.id) == 4 else ap.id}{rw.id}"
                rw.faf_id, rw.if_id = base + "F", base + "I"
                self.fixes.setdefault(rw.faf_id, Fix(rw.faf_id, "FAF", rw.faf_x, rw.faf_y))
                self.fixes.setdefault(rw.if_id, Fix(rw.if_id, "IF", rw.if_x, rw.if_y))

    # ------------------------------------------------------------------ query
    def airport(self, ident: str):
        ident = ident.upper()
        for a in self.airports:
            if a.id == ident or a.id[1:] == ident:
                return a
        return None

    def procedure(self, ident):
        ident = ident.upper()
        for a in self.airports:
            for p in a.stars + a.sids + a.approaches:
                if p.id == ident:
                    return a, p
        return None, None

    def inside(self, x, y):
        return math.hypot(x, y) <= self.radius

    def set_wind(self, winds: dict):
        """winds: {airport_id: (dir, speed)}; falls back to the first value."""
        default = next(iter(winds.values()), (None, 0)) if winds else (None, 0)
        for ap in self.airports:
            wd = winds.get(ap.id, default)[0]
            ap.pick_active(wd)


def _opposite_id(rid, ids):
    import re
    m = re.fullmatch(r"(\d\d)([LRC]?)", rid)
    if not m:
        return None
    n = (int(m.group(1)) + 18 - 1) % 36 + 1
    side = {"L": "R", "R": "L", "C": "C", "": ""}[m.group(2)]
    cand = f"{n:02d}{side}"
    return cand if cand in ids else None
