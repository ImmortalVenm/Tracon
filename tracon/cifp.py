"""FAA CIFP (ARINC 424-18 fixed-width) reader -> TRACON 2026 airspace data.

The CIFP ("Coded Instrument Flight Procedures") is the FAA's free, public-domain
database of airports, runways, navaids, waypoints, airways, Class B/C/D airspace
and every published SID, STAR and instrument approach. It is reissued every
28 days as https://aeronav.faa.gov/Upload_313-d/cifp/CIFP_YYMMDD.zip

Columns below are 1-based, matching the ARINC 424 specification.
"""
import math
import re


def col(line, a, b):
    return line[a - 1:b]


def lat(s):
    if not re.fullmatch(r"[NS]\d{8}", s or ""):
        return None
    v = int(s[1:3]) + int(s[3:5]) / 60 + int(s[5:9]) / 100 / 3600
    return -v if s[0] == "S" else v


def lon(s):
    if not re.fullmatch(r"[EW]\d{9}", s or ""):
        return None
    v = int(s[1:4]) + int(s[4:6]) / 60 + int(s[6:10]) / 100 / 3600
    return -v if s[0] == "W" else v


def alt(s):
    s = (s or "").strip()
    if not s:
        return None
    if re.fullmatch(r"FL\d{3}", s):
        return int(s[2:]) * 100
    if re.fullmatch(r"-?\d+", s):
        return int(s)
    return None


def magvar(s):
    if not re.fullmatch(r"[EW]\d{4}", s or ""):
        return 0.0
    v = int(s[1:]) / 10
    return -v if s[0] == "W" else v


def nm_between(la1, lo1, la2, lo2):
    k = math.cos(math.radians((la1 + la2) / 2))
    return math.hypot((la2 - la1) * 60, (lo2 - lo1) * 60 * k)


def true_bearing(la1, lo1, la2, lo2):
    k = math.cos(math.radians((la1 + la2) / 2))
    return math.degrees(math.atan2((lo2 - lo1) * k, la2 - la1)) % 360


APPROACH_TYPES = {"B": "LOC BC", "D": "VOR/DME", "H": "RNAV (RNP)", "I": "ILS", "L": "LOC",
                  "N": "NDB", "P": "GPS", "Q": "NDB/DME", "R": "RNAV (GPS)", "S": "VOR",
                  "V": "VOR", "X": "LDA", "U": "SDF", "J": "GLS", "T": "TACAN"}
HOLD_LEGS = {"HA", "HF", "HM"}


def approach_name(pid):
    m = re.fullmatch(r"([A-Z])(\d\d)([LRC-]?)([A-Z]?)", pid.strip())
    if m:
        rwy = m.group(2) + (m.group(3) if m.group(3) not in ("", "-") else "")
        typ = APPROACH_TYPES.get(m.group(1), m.group(1))
        return f"{typ}{' ' + m.group(4) if m.group(4) else ''} RWY {rwy}", m.group(1), rwy
    return pid.strip(), pid[:1], None


class CIFP:
    """Parses the whole file once; `extract()` cuts out one area."""

    def __init__(self, text):
        self.cycle = self.effective = None
        self.airports = {}       # id -> dict
        self.navaids = {}        # id -> dict (first wins)
        self.enroute = {}        # "id|icao" -> (lat, lon)
        self.terminal = {}       # "apt|id" -> (lat, lon)
        self.fixkey = {}         # "sec|icao|apt|id" -> (lat, lon)
        self.proc_lines = []
        self.awy_lines = []
        self.uc_lines = []
        self._read(text.splitlines())

    # ---------------------------------------------------------------- pass 1
    def _put(self, sec, icao, apt, ident, la, lo):
        if la is not None and lo is not None:
            self.fixkey[f"{sec}|{icao}|{apt}|{ident}"] = (la, lo)

    def _read(self, lines):
        for ln in lines:
            if ln.startswith("HDR04"):
                m = re.search(r"VOLUME (\d{4})\s+EFFECTIVE (\d{2}) ([A-Z]{3}) (\d{4})", ln)
                if m:
                    self.cycle = m.group(1)
                    self.effective = f"{m.group(2)} {m.group(3)} {m.group(4)}"
                continue
            if len(ln) < 132 or ln[0] != "S":
                continue
            sec, sub = ln[4], ln[5]
            if sec == "D":
                if col(ln, 22, 22) > "1":
                    continue
                ident, icao = col(ln, 14, 17).strip(), col(ln, 20, 21)
                la, lo = lat(col(ln, 33, 41)), lon(col(ln, 42, 51))
                kind = "NDB" if sub == "B" else "VOR"
                if sub == " " and la is None:          # DME/TACAN only
                    la, lo = lat(col(ln, 56, 64)), lon(col(ln, 65, 74))
                    kind = "DME"
                elif sub == " ":
                    cls = col(ln, 28, 29)
                    kind = "VORTAC" if "T" in cls[1:] else "VOR/DME" if "D" in cls[1:] else "VOR"
                self._put("DB" if sub == "B" else "D ", icao, "", ident, la, lo)
                if la is not None and ident not in self.navaids:
                    self.navaids[ident] = dict(id=ident, type=kind, lat=la, lon=lo,
                                               name=col(ln, 94, 123).strip())
            elif sec == "E" and sub == "A":
                if col(ln, 22, 22) > "1":
                    continue
                ident, icao = col(ln, 14, 18).strip(), col(ln, 20, 21)
                la, lo = lat(col(ln, 33, 41)), lon(col(ln, 42, 51))
                self._put("EA", icao, "", ident, la, lo)
                if la is not None:
                    self.enroute[f"{ident}|{icao}"] = (la, lo, ident)
            elif sec == "E" and sub == "R":
                self.awy_lines.append(ln)
            elif sec == "U" and sub == "C":
                self.uc_lines.append(ln)
            elif sec == "P" and sub == "N":            # terminal NDB
                if col(ln, 22, 22) > "1":
                    continue
                self._put("PN", col(ln, 20, 21), col(ln, 7, 10).strip(), col(ln, 14, 17).strip(),
                          lat(col(ln, 33, 41)), lon(col(ln, 42, 51)))
            elif sec == "P":
                apt, icao, ss = col(ln, 7, 10).strip(), col(ln, 11, 12), ln[12]
                if ss == "A":
                    if col(ln, 22, 22) > "1":
                        continue
                    la, lo = lat(col(ln, 33, 41)), lon(col(ln, 42, 51))
                    if la is None:
                        continue
                    self.airports[apt] = dict(id=apt, lat=la, lon=lo, magvar=magvar(col(ln, 52, 56)),
                                              elev=alt(col(ln, 57, 61)) or 0,
                                              name=col(ln, 94, 123).strip(), runways={},
                                              stars={}, sids={}, apps={})
                    self._put("PA", icao, apt, apt, la, lo)
                elif ss == "C":
                    if col(ln, 22, 22) > "1":
                        continue
                    ident = col(ln, 14, 18).strip()
                    la, lo = lat(col(ln, 33, 41)), lon(col(ln, 42, 51))
                    self._put("PC", col(ln, 20, 21), apt, ident, la, lo)
                    if la is not None:
                        self.terminal[f"{apt}|{ident}"] = (la, lo)
                elif ss == "G":
                    if col(ln, 22, 22) > "1":
                        continue
                    rid = col(ln, 14, 18).strip()
                    la, lo = lat(col(ln, 33, 41)), lon(col(ln, 42, 51))
                    self._put("PG", icao, apt, rid, la, lo)
                    a = self.airports.get(apt)
                    if a is not None and la is not None:
                        brg = col(ln, 28, 31)
                        length = col(ln, 23, 27)
                        a["runways"][rid[2:]] = dict(
                            id=rid[2:], lat=la, lon=lo,
                            mag=int(brg) / 10 if brg.isdigit() else None,
                            len_ft=int(length) if length.isdigit() else 5000,
                            elev=alt(col(ln, 67, 71)))
                elif ss in ("D", "E", "F"):
                    self.proc_lines.append(ln)

    # ------------------------------------------------------------ resolution
    def _locate(self, ident, icao, sec, apt):
        if not ident:
            return None
        terminal = sec.startswith("P")
        return self.fixkey.get(f"{sec}|{icao}|{apt if terminal else ''}|{ident}")

    # ------------------------------------------------------------ procedures
    def _procedures(self, wanted):
        """Fill stars/sids/apps for the airports in `wanted`."""
        for ln in self.proc_lines:
            if col(ln, 39, 39) > "1":
                continue
            apt_id = col(ln, 7, 10).strip()
            if apt_id not in wanted:
                continue
            a = self.airports.get(apt_id)
            if a is None:
                continue
            kind = ln[12]
            pid = col(ln, 14, 19).strip()
            rtype = col(ln, 20, 20)
            trans = col(ln, 21, 25).strip()
            book = {"D": a["sids"], "E": a["stars"], "F": a["apps"]}[kind]
            proc = book.setdefault(pid, {"id": pid, "routes": []})
            if kind == "F" and "name" not in proc:
                proc["name"], proc["type"], proc["rwy"] = approach_name(pid)
            if not proc["routes"] or proc["routes"][-1]["type"] != rtype or proc["routes"][-1]["trans"] != trans:
                proc["routes"].append({"type": rtype, "trans": trans, "fixes": [], "missed": False})
            route = proc["routes"][-1]
            if route["missed"]:
                continue
            desc = col(ln, 40, 43)
            if len(desc) > 2 and desc[2] == "M":     # first missed-approach leg: stop here
                route["missed"] = True
                continue
            pt = col(ln, 48, 49)
            ident = col(ln, 30, 34).strip()
            pos = self._locate(ident, col(ln, 35, 36), col(ln, 37, 38), apt_id)
            if pos is None:
                continue
            if ident == apt_id or (route["fixes"] and route["fixes"][-1]["id"] == ident):
                continue                              # e.g. hold after arriving at the same fix
            ad = col(ln, 83, 83)
            a1, a2 = alt(col(ln, 85, 89)), alt(col(ln, 90, 94))
            spd = col(ln, 100, 102).strip()
            fx = {"id": ident, "lat": round(pos[0], 6), "lon": round(pos[1], 6)}
            if a1 is not None:
                # ARINC glideslope codes: G/I = at, H/J = at or above (intercept altitude)
                code = {" ": "@", "G": "@", "I": "@", "H": "+", "J": "+", "V": "+", "X": "@", "Y": "-"}.get(ad, ad)
                fx["alt"] = [code, a1, a2]
            if spd.isdigit():
                fx["spd"] = int(spd)
            if len(desc) > 3 and desc[3] == "F":
                fx["faf"] = True
            if pt in HOLD_LEGS:
                fx["hold"] = True
            route["fixes"].append(fx)

    # ---------------------------------------------------------------- airways
    def _airways(self, keep):
        out, cur, curkey = [], None, None
        for ln in self.awy_lines:
            if col(ln, 39, 39) > "1":
                continue
            name = col(ln, 14, 18).strip()
            key = col(ln, 2, 4) + "|" + name
            ident = col(ln, 30, 34).strip()
            pos = self._locate(ident, col(ln, 35, 36), col(ln, 37, 38), "")
            if key != curkey or pos is None:
                cur, curkey = None, key
                if pos is None:
                    continue
            if cur is None:
                cur = {"name": name, "pts": []}
                out.append(cur)
            cur["pts"].append([ident, round(pos[0], 6), round(pos[1], 6)])
        res = []
        for a in out:
            pts = a["pts"]
            segs = [i for i in range(len(pts) - 1) if keep(pts[i][1], pts[i][2]) or keep(pts[i + 1][1], pts[i + 1][2])]
            if segs:
                lo, hi = min(segs), max(segs) + 1
                res.append({"name": a["name"], "pts": pts[lo:hi + 1]})
        return res

    # --------------------------------------------------------------- airspace
    def _airspace(self, keep):
        groups, order = {}, []
        classes = {"T": "B", "A": "C", "Z": "D"}
        for ln in self.uc_lines:
            if col(ln, 25, 25) > "1":
                continue
            cls = classes.get(col(ln, 9, 9))
            if not cls:
                continue
            key = col(ln, 7, 20)
            if key not in groups:
                groups[key] = {"cls": cls, "recs": []}
                order.append(key)
            nmv = col(ln, 71, 74)
            groups[key]["recs"].append(dict(
                seq=int(col(ln, 21, 24) or 0), via=col(ln, 31, 31), end=col(ln, 32, 32) == "E",
                at=(lat(col(ln, 33, 41)), lon(col(ln, 42, 51))),
                ctr=(lat(col(ln, 52, 60)), lon(col(ln, 61, 70))),
                nm=int(nmv) / 10 if nmv.isdigit() else None,
                lo=col(ln, 82, 86).strip(), hi=col(ln, 88, 92).strip(), name=col(ln, 94, 123).strip()))
        out = []
        for key in order:
            g = groups[key]
            recs = sorted(g["recs"], key=lambda r: r["seq"])
            pts = self._walk(recs)
            if len(pts) >= 3 and any(keep(p[0], p[1]) for p in pts):
                f = recs[0]
                out.append({"cls": g["cls"], "name": f["name"] or key[3:13].strip(),
                            "lo": f["lo"], "hi": f["hi"], "pts": [[round(p[0], 5), round(p[1], 5)] for p in pts]})
        return out

    @staticmethod
    def _offset(c, brg, nm):
        return (c[0] + nm / 60 * math.cos(math.radians(brg)),
                c[1] + nm / 60 * math.sin(math.radians(brg)) / math.cos(math.radians(c[0])))

    def _walk(self, recs):
        pts = []
        first = recs[0]
        for i, r in enumerate(recs):
            if r["via"] == "C":
                if r["ctr"][0] is None or not r["nm"]:
                    return []
                return [self._offset(r["ctr"], b, r["nm"]) for b in range(0, 361, 5)]
            if r["at"][0] is None:
                return []
            pts.append(r["at"])
            if r["via"] in ("L", "R"):
                nxt = first["at"] if (r["end"] or i + 1 >= len(recs)) else recs[i + 1]["at"]
                c = r["ctr"]
                if c[0] is None or nxt[0] is None:
                    return []
                b1, d1 = true_bearing(c[0], c[1], *r["at"]), nm_between(c[0], c[1], *r["at"])
                b2, d2 = true_bearing(c[0], c[1], *nxt), nm_between(c[0], c[1], *nxt)
                sweep = (b2 - b1) % 360 if r["via"] == "R" else (b1 - b2) % 360
                if sweep < 0.01:
                    sweep = 360
                steps = max(1, int(math.ceil(sweep / 5)))
                for s in range(1, steps):
                    f = s / steps
                    b = b1 + sweep * f if r["via"] == "R" else b1 - sweep * f
                    pts.append(self._offset(c, b, d1 + (d2 - d1) * f))
            if r["end"]:
                break
        if pts and pts[0] != pts[-1]:
            pts.append(pts[0])
        return pts

    # ---------------------------------------------------------------- extract
    def extract(self, center, radius, name="TRACON", min_rwy_ft=3000, ceiling=17000):
        clat, clon = center

        def within(la, lo, extra=0.0):
            return nm_between(clat, clon, la, lo) <= radius + extra

        apts = [a for a in self.airports.values()
                if within(a["lat"], a["lon"], -2) and a["runways"]
                and max(r["len_ft"] for r in a["runways"].values()) >= min_rwy_ft]
        wanted = {a["id"] for a in apts}
        self._procedures(wanted)

        out_apts, used_fixes = [], {}
        for a in apts:
            rws = []
            ids = list(a["runways"].keys())
            for rid, r in a["runways"].items():
                opp = _opposite(rid, ids)
                if opp:
                    o = a["runways"][opp]
                    course = true_bearing(r["lat"], r["lon"], o["lat"], o["lon"])
                    length = nm_between(r["lat"], r["lon"], o["lat"], o["lon"]) * 6076
                else:
                    course = ((r["mag"] or 0) + a["magvar"]) % 360
                    length = r["len_ft"]
                rws.append({"id": rid, "lat": round(r["lat"], 6), "lon": round(r["lon"], 6),
                            "course": round(course, 1), "len_ft": int(r["len_ft"]),
                            "thr_to_thr_ft": int(length), "elev": r["elev"]})
            rws.sort(key=lambda r: -r["len_ft"])
            procs = {"stars": _clean(a["stars"]), "sids": _clean(a["sids"]), "approaches": _clean(a["apps"])}
            for book in procs.values():
                for p in book:
                    for rt in p["routes"]:
                        for f in rt["fixes"]:
                            if not f["id"].startswith("RW"):
                                used_fixes.setdefault(f["id"], (f["lat"], f["lon"]))
            weight = 1 + (2 if procs["approaches"] else 0) + (3 if procs["stars"] else 0) + \
                (2 if max(r["len_ft"] for r in rws) >= 6000 else 0)
            out_apts.append({"id": a["id"], "name": a["name"], "lat": round(a["lat"], 6),
                             "lon": round(a["lon"], 6), "elev": a["elev"], "magvar": a["magvar"],
                             "weight": weight, "runways": rws, "procedures": procs})

        navs = [dict(id=n["id"], type=n["type"], lat=round(n["lat"], 6), lon=round(n["lon"], 6))
                for n in self.navaids.values() if within(n["lat"], n["lon"], 15) and n["type"] != "NDB"]
        fixes = [dict(id=i, lat=round(p[0], 6), lon=round(p[1], 6)) for i, p in used_fixes.items()
                 if within(p[0], p[1], 40)]
        known = {f["id"] for f in fixes} | {n["id"] for n in navs}
        for la, lo, ident in self.enroute.values():
            if ident not in known and within(la, lo, 10) and len(ident) == 5:
                fixes.append(dict(id=ident, lat=round(la, 6), lon=round(lo, 6), enroute=True))
                known.add(ident)

        return {
            "format": 2,
            "name": name,
            "note": f"Built from FAA CIFP cycle {self.cycle} (effective {self.effective}). "
                    f"GAME DATA ONLY - NOT FOR NAVIGATION.",
            "source": {"cifp_cycle": self.cycle, "effective": self.effective},
            "center": [clat, clon],
            "radius_nm": radius,
            "ceiling_ft": ceiling,
            "airports": out_apts,
            "navaids": navs,
            "fixes": fixes,
            "airways": self._airways(lambda la, lo: within(la, lo, 5)),
            "airspace": self._airspace(lambda la, lo: within(la, lo, 0)),
        }


def _opposite(rid, ids):
    m = re.fullmatch(r"(\d\d)([LRC]?)", rid)
    if not m:
        return None
    n = (int(m.group(1)) + 18 - 1) % 36 + 1
    side = {"L": "R", "R": "L", "C": "C", "": ""}[m.group(2)]
    cand = f"{n:02d}{side}"
    return cand if cand in ids else None


def _clean(book):
    out = []
    for p in book.values():
        routes = [{"type": r["type"], "trans": r["trans"], "fixes": r["fixes"]}
                  for r in p["routes"] if r["fixes"]]
        if routes:
            q = {k: v for k, v in p.items() if k != "routes"}
            q["routes"] = routes
            out.append(q)
    return out


def read_cifp_file(path):
    """Accepts FAACIFP18, or the CIFP_YYMMDD.zip that contains it."""
    import zipfile
    if zipfile.is_zipfile(path):
        with zipfile.ZipFile(path) as z:
            name = next((n for n in z.namelist() if n.upper().endswith("FAACIFP18")), None)
            if name is None:
                raise ValueError("FAACIFP18 not found inside the zip")
            return z.read(name).decode("ascii", "replace")
    with open(path, "r", encoding="ascii", errors="replace") as f:
        return f.read()
