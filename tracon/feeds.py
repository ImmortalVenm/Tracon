"""Live traffic sources.

  sbs         dump1090 / readsb BaseStation text feed, TCP port 30003 (works with every fork)
  dump1090    dump1090 web JSON (auto-tries the common URLs for FA / mutability / antirez forks)
  airplanes.live, adsb.lol, adsb.fi   free community aggregators (no key, non-commercial)
  fr24        official Flightradar24 API (paid subscription, needs an API token)

Every source runs in a background thread and fills `targets`:
    hex -> dict(hex, callsign, lat, lon, alt, gs, track, vr, type, ground, t)
"""
import json
import math
import socket
import ssl
import threading
import time
import urllib.error
import urllib.request

UA = "TRACON2026/1.0 (hobby ATC simulator)"


def _num(v, default=None):
    try:
        if v is None or v == "":
            return default
        return float(v)
    except (TypeError, ValueError):
        return default


class Feed:
    name = "feed"

    def __init__(self):
        self.targets = {}
        self.lock = threading.Lock()
        self.status = "starting"
        self.last_ok = 0.0
        self._stop = threading.Event()
        self.thread = threading.Thread(target=self._run, daemon=True)

    def start(self):
        self.thread.start()
        return self

    def stop(self):
        self._stop.set()

    def snapshot(self, max_age=60):
        now = time.time()
        with self.lock:
            for k in [k for k, v in self.targets.items() if now - v["t"] > max_age]:
                del self.targets[k]
            return [dict(v) for v in self.targets.values()]

    def _put(self, hexid, **kw):
        if not hexid:
            return
        hexid = hexid.lower().strip()
        with self.lock:
            t = self.targets.setdefault(hexid, {"hex": hexid, "callsign": "", "lat": None, "lon": None,
                                                "alt": None, "gs": None, "track": None, "vr": 0.0,
                                                "type": "", "ground": False, "t": 0.0})
            for k, v in kw.items():
                if v is not None and v != "":
                    t[k] = v
            t["t"] = time.time()

    def _run(self):
        raise NotImplementedError


# --------------------------------------------------------------------------- SBS
class SBSFeed(Feed):
    name = "SDR (SBS)"

    def __init__(self, host="127.0.0.1", port=30003):
        super().__init__()
        self.host, self.port = host, int(port)

    def _run(self):
        while not self._stop.is_set():
            try:
                self.status = f"connecting {self.host}:{self.port}"
                with socket.create_connection((self.host, self.port), timeout=5) as s:
                    s.settimeout(10)
                    self.status = f"connected {self.host}:{self.port}"
                    buf = b""
                    while not self._stop.is_set():
                        chunk = s.recv(4096)
                        if not chunk:
                            break
                        buf += chunk
                        while b"\n" in buf:
                            line, buf = buf.split(b"\n", 1)
                            self._line(line.decode("ascii", "ignore").strip())
                        self.last_ok = time.time()
            except OSError as e:
                self.status = f"SBS error: {e}"
            self._stop.wait(5)

    def _line(self, line):
        f = line.split(",")
        if len(f) < 11 or f[0] != "MSG":
            return
        g = lambda i: f[i] if i < len(f) else ""
        kw = {}
        if g(10).strip():
            kw["callsign"] = g(10).strip()
        alt = _num(g(11))
        if alt is not None:
            kw["alt"] = alt
        gs = _num(g(12))
        if gs is not None:
            kw["gs"] = gs
        trk = _num(g(13))
        if trk is not None:
            kw["track"] = trk
        lat, lon = _num(g(14)), _num(g(15))
        if lat is not None and lon is not None and (lat or lon):
            kw["lat"], kw["lon"] = lat, lon
        vr = _num(g(16))
        if vr is not None:
            kw["vr"] = vr
        if g(21) in ("-1", "1"):
            kw["ground"] = True
        elif g(21) == "0":
            kw["ground"] = False
        self._put(g(4), **kw)


# -------------------------------------------------------------------------- JSON
def parse_readsb(aclist):
    out = []
    for a in aclist or []:
        alt = a.get("alt_baro", a.get("altitude", a.get("alt_geom")))
        ground = alt == "ground" or a.get("ground") is True
        if a.get("validposition", 1) == 0:          # antirez dump1090: no position yet
            continue
        out.append(dict(hex=a.get("hex", "").lstrip("~"), callsign=(a.get("flight") or "").strip(),
                        lat=_num(a.get("lat")), lon=_num(a.get("lon")),
                        alt=0.0 if ground else _num(alt), gs=_num(a.get("gs", a.get("speed"))),
                        track=_num(a.get("track", a.get("true_heading"))),
                        vr=_num(a.get("baro_rate", a.get("geom_rate", a.get("vert_rate"))), 0.0),
                        type=a.get("t", a.get("type", "")) if isinstance(a.get("t", ""), str) else "",
                        ground=ground))
    return out


class JSONFeed(Feed):
    def __init__(self, urls, name, interval=5.0, headers=None, parser=None, labels=None):
        super().__init__()
        self.urls = urls if isinstance(urls, list) else [urls]
        self.name = name
        self.labels = labels or {}           # url -> name to show once that url works
        self.interval = interval
        self.headers = headers or {}
        self.parser = parser or self._auto
        self.good_url = None

    @staticmethod
    def _auto(doc):
        if isinstance(doc, list):                        # antirez /data.json
            return parse_readsb(doc)
        for key in ("aircraft", "ac"):
            if key in doc:
                return parse_readsb(doc[key])
        if "data" in doc:                                # FR24
            return parse_fr24(doc["data"])
        return []

    def _fetch(self, url):
        req = urllib.request.Request(url, headers={"User-Agent": UA, "Accept": "application/json",
                                                   **self.headers})
        ctx = ssl.create_default_context()
        with urllib.request.urlopen(req, timeout=10, context=ctx) as r:
            return json.loads(r.read().decode("utf-8", "replace"))

    def _run(self):
        while not self._stop.is_set():
            urls = [self.good_url] if self.good_url else self.urls
            err = None
            for url in urls:
                try:
                    doc = self._fetch(url)
                    rows = self.parser(doc)
                    for r in rows:
                        h = r.pop("hex", None)
                        self._put(h, **r)
                    self.good_url = url
                    self.name = self.labels.get(url, self.name)
                    self.last_ok = time.time()
                    self.status = f"{len(rows)} targets"
                    err = None
                    break
                except urllib.error.HTTPError as e:
                    err = f"HTTP {e.code}"
                    if e.code in (401, 403):
                        err += " (check API key / access)"
                    if e.code == 429:
                        err += " (rate limited)"
                except Exception as e:        # noqa: BLE001 - keep feed alive
                    err = str(e)[:80]
            if err:
                self.status = f"error: {err}"
                if self.good_url and time.time() - self.last_ok > 60:
                    self.good_url = None
            self._stop.wait(self.interval)


def parse_fr24(rows):
    out = []
    for a in rows or []:
        alt = _num(a.get("alt"), 0.0)
        out.append(dict(hex=(a.get("hex") or a.get("fr24_id") or ""), callsign=(a.get("callsign") or "").strip(),
                        lat=_num(a.get("lat")), lon=_num(a.get("lon")), alt=alt,
                        gs=_num(a.get("gspeed")), track=_num(a.get("track")),
                        vr=_num(a.get("vspeed"), 0.0), type=a.get("type") or "",
                        ground=alt <= 0 and (_num(a.get("gspeed"), 0) < 50)))
    return out


# ------------------------------------------------------------------------ factory
def make_feed(cfg, center, radius_nm):
    src = (cfg.get("source") or "none").lower()
    lat, lon = center
    r = int(min(250, radius_nm + 10))
    if src == "sbs":
        return SBSFeed(cfg.get("sdr_host", "127.0.0.1"), cfg.get("sbs_port", 30003)).start()
    if src == "dump1090":
        h = cfg.get("sdr_host", "127.0.0.1")
        p = cfg.get("http_port", 8080)
        urls = [f"http://{h}:{p}/data/aircraft.json", f"http://{h}:{p}/dump1090/data/aircraft.json",
                f"http://{h}:{p}/dump1090-fa/data/aircraft.json", f"http://{h}:{p}/data.json",
                f"http://{h}/tar1090/data/aircraft.json"]
        return JSONFeed(urls, "SDR (dump1090)", interval=1.0).start()
    if src == "live":                    # free feeds, in order: adsb.lol, then airplanes.live if it's down
        lol = [f"https://api.adsb.lol/v2/point/{lat}/{lon}/{r}", f"https://api.adsb.lol/v2/lat/{lat}/lon/{lon}/dist/{r}"]
        apl = f"https://api.airplanes.live/v2/point/{lat}/{lon}/{r}"
        labels = {u: "adsb.lol" for u in lol}
        labels[apl] = "airplanes.live"
        return JSONFeed(lol + [apl], "Live ADS-B", interval=max(2.0, cfg.get("poll_s", 5)), labels=labels).start()
    if src == "airplanes.live":
        return JSONFeed(f"https://api.airplanes.live/v2/point/{lat}/{lon}/{r}", "airplanes.live",
                        interval=max(2.0, cfg.get("poll_s", 5))).start()
    if src == "adsb.lol":
        return JSONFeed([f"https://api.adsb.lol/v2/point/{lat}/{lon}/{r}",
                         f"https://api.adsb.lol/v2/lat/{lat}/lon/{lon}/dist/{r}"], "adsb.lol",
                        interval=max(2.0, cfg.get("poll_s", 5))).start()
    if src == "adsb.fi":
        return JSONFeed(f"https://opendata.adsb.fi/api/v2/lat/{lat}/lon/{lon}/dist/{r}", "adsb.fi",
                        interval=max(2.0, cfg.get("poll_s", 5))).start()
    if src == "fr24":
        tok = cfg.get("fr24_token", "").strip()
        if not tok:
            return None
        d = r / 60.0
        k = max(0.2, abs(math.cos(math.radians(lat))))
        n, s, w, e = lat + d, lat - d, lon - d / k, lon + d / k
        url = (f"https://fr24api.flightradar24.com/api/live/flight-positions/full"
               f"?bounds={n:.3f},{s:.3f},{w:.3f},{e:.3f}")
        return JSONFeed(url, "Flightradar24 API", interval=max(10.0, cfg.get("poll_s", 15)),
                        headers={"Accept-Version": "v1", "Authorization": f"Bearer {tok}"}).start()
    return None
