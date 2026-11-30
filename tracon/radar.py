"""Real weather radar under the scope: the NWS NEXRAD base-reflectivity mosaic (US only),
served by the Iowa Environmental Mesonet (Iowa State University), refreshed every 5 minutes there.

Uses their WMS service: one picture of exactly our sector's lat/lon box, so it can't be misplaced.
The layer name is read from the service's own capabilities list. Requests are kept light:
one image every 5 minutes, only while the radar layer is on.
Credit shown on screen: "Radar: NWS NEXRAD via Iowa Environmental Mesonet".
"""
import re
import ssl
import threading
import time
import urllib.parse
import urllib.request

WMS = "https://mesonet.agron.iastate.edu/cgi-bin/wms/nexrad/n0q.cgi"
CREDIT = "Radar: NWS NEXRAD via Iowa Environmental Mesonet"
UA = {"User-Agent": "TRACON2026/1.4 (personal ATC game)"}


def _get(url, timeout=20):
    req = urllib.request.Request(url, headers=UA)
    with urllib.request.urlopen(req, timeout=timeout, context=ssl.create_default_context()) as r:
        return r.read()


def layer_name():
    """Find the current-reflectivity layer from GetCapabilities (falls back to the documented name)."""
    q = urllib.parse.urlencode({"SERVICE": "WMS", "REQUEST": "GetCapabilities", "VERSION": "1.1.1"})
    xml = _get(f"{WMS}?{q}").decode("utf-8", "replace")
    names = re.findall(r"<Name>\s*([^<\s]+)\s*</Name>", xml)
    for n in names:
        if "n0q" in n and "t" not in n.split("n0q")[-1]:      # current, not the time-enabled one
            return n
    return next((n for n in names if "n0q" in n), "nexrad-n0q-900913")


def bbox_for(center, radius_nm, margin=1.15):
    import math
    lat, lon = center
    dlat = radius_nm * margin / 60.0
    dlon = dlat / max(0.2, math.cos(math.radians(lat)))
    return lon - dlon, lat - dlat, lon + dlon, lat + dlat        # WMS 1.1.1 EPSG:4326 order: lon, lat


def fetch_png(center, radius_nm, layer, size=768):
    x0, y0, x1, y1 = bbox_for(center, radius_nm)
    q = urllib.parse.urlencode({
        "SERVICE": "WMS", "REQUEST": "GetMap", "VERSION": "1.1.1", "LAYERS": layer, "STYLES": "",
        "SRS": "EPSG:4326", "BBOX": f"{x0:.4f},{y0:.4f},{x1:.4f},{y1:.4f}", "WIDTH": size, "HEIGHT": size,
        "FORMAT": "image/png", "TRANSPARENT": "TRUE"})
    data = _get(f"{WMS}?{q}")
    if not data.startswith(b"\x89PNG"):
        raise RuntimeError("radar service did not return an image: " + data[:120].decode("latin-1", "replace"))
    return data, (x0, y0, x1, y1)


class Radar:
    """Background fetcher. .png (bytes) and .bbox are replaced every refresh; .version counts updates."""

    def __init__(self, center, radius_nm, refresh_s=300):
        self.center, self.radius = center, radius_nm
        self.refresh_s = refresh_s
        self.png = None
        self.bbox = None
        self.version = 0
        self.status = "radar: not loaded"
        self.fetched_at = None
        self.enabled = threading.Event()
        self._stop = threading.Event()
        self._thread = None
        self._layer = None

    def start(self):
        self.enabled.set()
        if self._thread is None:
            self._thread = threading.Thread(target=self._run, daemon=True)
            self._thread.start()
        return self

    def pause(self):
        self.enabled.clear()

    def stop(self):
        self._stop.set()
        self.enabled.set()

    def _run(self):
        while not self._stop.is_set():
            self.enabled.wait()
            if self._stop.is_set():
                break
            try:
                if self._layer is None:
                    self._layer = layer_name()
                self.png, self.bbox = fetch_png(self.center, self.radius, self._layer)
                self.fetched_at = time.time()
                self.version += 1
                self.status = f"radar ok ({time.strftime('%H:%M')})"
            except Exception as e:  # noqa: BLE001 - the game carries on without radar
                self.status = f"radar unavailable: {str(e)[:60]}"
            self._stop.wait(self.refresh_s)
