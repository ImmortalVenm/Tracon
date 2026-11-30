"""Checks the online services the game uses (needs internet). Run by GitHub on every build:
    python tests/net_check.py
Prints what each service returned. Exits non-zero if one fails, but the build doesn't depend on it
(services can be briefly down)."""
import os
import sys
import time

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, ROOT)
from tracon import radar, weather  # noqa: E402
from tracon.feeds import make_feed  # noqa: E402

FAILS = []
CENTER = (34.8989, -120.4575)          # Santa Maria (KSMX)


def report(name, ok, detail):
    print(f"{'PASS' if ok else 'FAIL'}  {name}: {detail}")
    if not ok:
        FAILS.append(name)


# 1. METAR (aviationweather.gov)
wx = weather.Weather(["KSMX", "KSBP", "KSBA", "KLAX", "KSFO"])
wx.fetch()
report("METAR", bool(wx.obs), wx.status)
for sid, p in wx.obs.items():
    print(f"      {sid}: {weather.describe(p)}   [{p['raw'][:70]}]")

# 2. Radar (Iowa Environmental Mesonet WMS)
try:
    layer = radar.layer_name()
    png, bbox = radar.fetch_png(CENTER, 40, layer)
    import struct
    w, h = struct.unpack(">II", png[16:24])
    report("Radar", True, f"layer {layer}, PNG {w}x{h}, {len(png):,} bytes, bbox {tuple(round(v, 2) for v in bbox)}")
except Exception as e:  # noqa: BLE001
    report("Radar", False, str(e)[:200])

# 3. Live ADS-B (adsb.lol, then airplanes.live)
for src in ("live", "airplanes.live", "adsb.lol"):
    feed = make_feed({"source": src, "poll_s": 5}, CENTER, 40)
    t0 = time.time()
    while time.time() - t0 < 20 and not feed.last_ok:
        time.sleep(0.5)
    n = len(feed.snapshot())
    feed.stop()
    if src == "airplanes.live" and not feed.last_ok:
        # backup feed; it has refused GitHub's cloud servers (HTTP 403) - not counted as a failure
        print(f"NOTE  ADS-B {src}: {feed.status} (backup feed; may refuse cloud servers - check from home)")
        continue
    report(f"ADS-B {src}", bool(feed.last_ok), f"{feed.name}: {feed.status} ({n} aircraft near Santa Maria)")

print()
print("NETWORK CHECK: " + ("ALL OK" if not FAILS else "FAILED: " + ", ".join(FAILS)))
sys.exit(1 if FAILS else 0)
