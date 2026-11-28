"""Real METAR winds from aviationweather.gov (free, no key) -> active runways.

Falls back to random/config wind if offline. The raw METAR text is parsed as a
backup in case the JSON field names change.
"""
import json
import re
import ssl
import threading
import urllib.request

URLS = ["https://aviationweather.gov/api/data/metar?ids={ids}&format=json",
        "https://aviationweather.gov/api/site/metar?ids={ids}&format=json"]
WIND_RE = re.compile(r"\b(\d{3}|VRB)(\d{2,3})(?:G\d{2,3})?KT\b")


class Weather:
    def __init__(self, station_ids):
        self.ids = station_ids
        self.winds = {}          # id -> (dir or None, speed)
        self.raw = {}
        self.status = "no METAR yet"
        self.ready = threading.Event()

    def fetch_async(self):
        threading.Thread(target=self.fetch, daemon=True).start()

    def fetch(self):
        ids = ",".join(self.ids)
        for u in URLS:
            try:
                req = urllib.request.Request(u.format(ids=ids), headers={"User-Agent": "TRACON2026/1.0"})
                with urllib.request.urlopen(req, timeout=10, context=ssl.create_default_context()) as r:
                    data = json.loads(r.read().decode("utf-8", "replace"))
                for m in data if isinstance(data, list) else []:
                    sid = m.get("icaoId") or m.get("stationId") or ""
                    raw = m.get("rawOb") or m.get("raw_text") or ""
                    wd, ws = m.get("wdir"), m.get("wspd")
                    mm = WIND_RE.search(raw)
                    if (wd is None or ws is None) and mm:
                        wd, ws = mm.group(1), mm.group(2)
                    try:
                        wd = None if wd in (None, "VRB") else int(wd)
                        ws = int(ws or 0)
                    except (TypeError, ValueError):
                        wd, ws = None, 0
                    if ws < 3:          # calm: keep the airport's preferred runway
                        wd = None
                    self.winds[sid] = (wd, ws)
                    self.raw[sid] = raw
                if self.winds:
                    self.status = f"METAR ok ({len(self.winds)} stations)"
                    break
            except Exception as e:  # noqa: BLE001
                self.status = f"METAR unavailable: {str(e)[:50]}"
        self.ready.set()
