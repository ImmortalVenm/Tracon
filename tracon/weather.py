"""Real weather from aviationweather.gov METARs (free, no key).

- wind -> active runways (and runway changes when it shifts)
- ceiling and visibility -> flight category (VFR / MVFR / IFR / LIFR) -> missed-approach chance
- refreshed every 10 minutes while the game runs

Cloud, visibility and wind are read from the raw METAR text (an international standard format), so the
game doesn't depend on the JSON field names, which changed when the service was rebuilt in 2025.
Falls back to the simulated wind if offline.
"""
import json
import re
import ssl
import threading
import time
import urllib.request

URLS = ["https://aviationweather.gov/api/data/metar?ids={ids}&format=json",
        "https://aviationweather.gov/api/data/metar?ids={ids}&format=raw"]
WIND_RE = re.compile(r"\b(\d{3}|VRB)(\d{2,3})(?:G(\d{2,3}))?KT\b")
VIS_RE = re.compile(r"(?<![\d/])(?:(\d{1,2}) )?(?:(\d{1,2})/(\d{1,2})|(\d{1,2}))SM\b|(?<![\d/])(M)1/4SM\b")
CLOUD_RE = re.compile(r"\b(FEW|SCT|BKN|OVC|VV)(\d{3})")
STATION_RE = re.compile(r"^(?:METAR |SPECI )?([A-Z0-9]{4}) \d{6}Z")


def parse(raw):
    """Decode a raw METAR. Returns dict(wind_dir, wind_spd, gust, vis_sm, ceiling_ft, category)."""
    out = {"wind_dir": None, "wind_spd": 0, "gust": None, "vis_sm": None, "ceiling_ft": None, "raw": raw}
    body = raw.split(" RMK")[0]
    m = WIND_RE.search(body)
    if m:
        out["wind_dir"] = None if m.group(1) == "VRB" else int(m.group(1))
        out["wind_spd"] = int(m.group(2))
        out["gust"] = int(m.group(3)) if m.group(3) else None
    m = VIS_RE.search(body)
    if m:
        if m.group(5):                       # M1/4SM: less than a quarter mile
            out["vis_sm"] = 0.2
        else:
            whole = int(m.group(1)) if m.group(1) else 0
            if m.group(2):
                out["vis_sm"] = whole + int(m.group(2)) / max(1, int(m.group(3)))
            else:
                out["vis_sm"] = float(m.group(4))
    elif re.search(r"\bCAVOK\b", body):
        out["vis_sm"] = 10.0
    for cover, h in CLOUD_RE.findall(body):  # ceiling = lowest broken, overcast or vertical visibility
        if cover in ("BKN", "OVC", "VV"):
            out["ceiling_ft"] = int(h) * 100
            break
    out["category"] = category(out["ceiling_ft"], out["vis_sm"])
    return out


def category(ceiling_ft, vis_sm):
    """FAA flight categories: LIFR < 500 ft or < 1 mi; IFR < 1,000 ft or < 3 mi; MVFR <= 3,000 ft or <= 5 mi."""
    c = 99999 if ceiling_ft is None else ceiling_ft
    v = 10.0 if vis_sm is None else vis_sm
    if c < 500 or v < 1:
        return "LIFR"
    if c < 1000 or v < 3:
        return "IFR"
    if c <= 3000 or v <= 5:
        return "MVFR"
    return "VFR"


def describe(p):
    """Plain-English one-liner, e.g. 'Wind 290 at 12 gusting 20 kt, 10 mi, clear - VFR'."""
    if p["wind_spd"] < 3:
        w = "Wind calm"
    else:
        w = f"Wind {'variable' if p['wind_dir'] is None else format(p['wind_dir'], '03d')} at {p['wind_spd']}"
        w += f" gusting {p['gust']} kt" if p["gust"] else " kt"
    vis = "visibility ?" if p["vis_sm"] is None else f"{p['vis_sm']:g} mi"
    ceil = "no ceiling" if p["ceiling_ft"] is None else f"ceiling {p['ceiling_ft']:,} ft"
    return f"{w}, {vis}, {ceil} - {p['category']}"


class Weather:
    def __init__(self, station_ids, refresh_s=600):
        self.ids = station_ids
        self.refresh_s = refresh_s
        self.winds = {}          # id -> (dir or None, speed)
        self.raw = {}
        self.obs = {}            # id -> parse() result
        self.status = "no METAR yet"
        self.version = 0         # +1 every time new data arrives
        self.ready = threading.Event()
        self._stop = threading.Event()

    def fetch_async(self, repeat=True):
        def loop():
            while not self._stop.is_set():
                self.fetch()
                if not repeat:
                    break
                self._stop.wait(self.refresh_s)
        threading.Thread(target=loop, daemon=True).start()

    def stop(self):
        self._stop.set()

    def _get(self, url):
        req = urllib.request.Request(url, headers={"User-Agent": "TRACON2026/1.4"})
        with urllib.request.urlopen(req, timeout=10, context=ssl.create_default_context()) as r:
            return r.read().decode("utf-8", "replace")

    def fetch(self):
        ids = ",".join(self.ids)
        raws = {}
        for u in URLS:
            try:
                text = self._get(u.format(ids=ids))
                if u.endswith("json"):
                    data = json.loads(text)
                    for m in data if isinstance(data, list) else []:
                        raw = (m.get("rawOb") or m.get("raw_text") or "").strip()
                        sid = m.get("icaoId") or m.get("stationId") or ""
                        mm = STATION_RE.match(raw)
                        sid = sid or (mm.group(1) if mm else "")
                        if sid and raw:
                            raws[sid] = raw
                else:
                    for line in text.splitlines():
                        mm = STATION_RE.match(line.strip())
                        if mm:
                            raws[mm.group(1)] = line.strip()
                if raws:
                    break
            except Exception as e:  # noqa: BLE001 - keep the game running offline
                self.status = f"METAR unavailable: {str(e)[:50]}"
        if raws:
            for sid, raw in raws.items():
                p = parse(raw)
                self.obs[sid] = p
                self.raw[sid] = raw
                wd = p["wind_dir"] if p["wind_spd"] >= 3 else None   # calm: keep the preferred runway
                self.winds[sid] = (wd, p["wind_spd"])
            self.status = f"METAR ok ({len(raws)} stations, {time.strftime('%H:%M')})"
            self.version += 1
        self.ready.set()
