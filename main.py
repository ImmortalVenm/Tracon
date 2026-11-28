#!/usr/bin/env python3
"""TRACON 2026 - an approach-control radar game in the spirit of TRACON (1988),
with optional real ADS-B traffic from your own SDR or online feeds.

Run:  python main.py            (menu)
      python main.py --no-menu --mode classic --level 3
      python main.py --mode live-watch --source sbs --host 192.168.1.50
"""
import argparse
import json
import os
import sys
import time

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, HERE)

from tracon import __version__, paths         # noqa: E402
from tracon.airspace import Airspace          # noqa: E402
from tracon.feeds import make_feed            # noqa: E402
from tracon.sim import Sim                    # noqa: E402
from tracon.weather import Weather            # noqa: E402

CONFIG_PATH = paths.CONFIG_PATH
SCORES_PATH = paths.SCORES_PATH
MODES = ["classic", "live-seed", "live-watch"]
SOURCES = ["none", "sbs", "dump1090", "airplanes.live", "adsb.lol", "adsb.fi", "fr24"]
DEFAULTS = {
    "mode": "classic", "level": 2, "shift_minutes": 30, "source": "none",
    "sdr_host": "127.0.0.1", "sbs_port": 30003, "http_port": 8080, "poll_s": 5,
    "fr24_token": "", "airspace": "airspaces/central_coast.json", "display": "classic",
    "live_overlay": True, "fill_with_sim": True, "real_weather": True,
    "fallback_wind": [290, 10], "sound": True, "voice": False, "window": [1600, 960],
    "map_detail": 1, "chart_backdrop": False, "sectional": "Los Angeles", "show_howto": True,
}


def load_config():
    cfg = dict(DEFAULTS)
    if os.path.exists(CONFIG_PATH):
        try:
            with open(CONFIG_PATH, "r", encoding="utf-8") as f:
                cfg.update(json.load(f))
        except (OSError, json.JSONDecodeError) as e:
            print(f"config.json ignored: {e}")
    return cfg


def save_config(cfg):
    try:
        os.makedirs(os.path.dirname(CONFIG_PATH), exist_ok=True)
        with open(CONFIG_PATH, "w", encoding="utf-8") as f:
            json.dump(cfg, f, indent=2)
    except OSError:
        pass


def save_score(sim):
    try:
        os.makedirs(os.path.dirname(SCORES_PATH), exist_ok=True)
        scores = []
        if os.path.exists(SCORES_PATH):
            with open(SCORES_PATH, "r", encoding="utf-8") as f:
                scores = json.load(f)
        scores.append({"date": time.strftime("%Y-%m-%d %H:%M"), "score": sim.score, "rank": sim.rank(),
                       "mode": sim.mode, "level": sim.level, **sim.stats})
        scores.sort(key=lambda s: -s["score"])
        with open(SCORES_PATH, "w", encoding="utf-8") as f:
            json.dump(scores[:20], f, indent=1)
        return scores[:5]
    except (OSError, json.JSONDecodeError):
        return []


def build(cfg, audio=None):
    sp = Airspace(paths.resolve_airspace(cfg["airspace"]))
    fw = cfg.get("fallback_wind") or [None, 0]
    sp.set_wind({"*": (fw[0], fw[1])})
    wx = None
    if cfg.get("real_weather", True):
        wx = Weather([a.id for a in sp.airports])
        wx.fetch_async()
    src = cfg.get("source", "none")
    if cfg["mode"] in ("live-seed", "live-watch") and src == "none":
        src = cfg["source"] = "sbs"
    feed = make_feed(cfg, sp.center, sp.radius) if src != "none" else None
    sim = Sim(sp, cfg, audio=audio, feed=feed, seed=cfg.get("seed"))
    if src == "fr24" and feed is None:
        sim.say("FR24 needs an API token in config.json (fr24_token)", "red")
    return sim, wx


def apply_weather(sim, wx, ui=None):
    if wx is None or not wx.ready.is_set() or getattr(wx, "_applied", False):
        return
    wx._applied = True
    if wx.winds:
        sim.airspace.set_wind(wx.winds)
        parts = [f"{k[1:]} {('VRB' if v[0] is None else f'{v[0]:03d}')}/{v[1]}" for k, v in wx.winds.items()]
        line = "WIND " + " ".join(parts)
        sim.say(f"METAR: {line}", "cyan")
    else:
        line = f"WIND (sim) {sim.cfg.get('fallback_wind')}"
        sim.say(wx.status, "yellow")
    if ui is not None:
        ui.wx_line = line


# ---------------------------------------------------------------------- FAA data
def faa_update(cfg, cifp_path=None, center=None, radius=None, name=None, progress=print):
    """Download the current FAA CIFP and build a real-data version of the airspace."""
    from tracon.faa_update import build as faa_build
    src = paths.resolve_airspace(cfg["airspace"])
    base = {}
    try:
        with open(src, "r", encoding="utf-8") as f:
            base = json.load(f)
    except (OSError, json.JSONDecodeError):
        pass
    center = center or base.get("center") or [34.95, -120.35]
    radius = radius or base.get("radius_nm") or 55
    name = name or base.get("name", "TRACON").replace(" (FAA)", "")
    slug = "".join(c.lower() if c.isalnum() else "_" for c in name).strip("_")
    out = os.path.join(paths.WRITE_AIRSPACES, f"{slug}_faa.json")
    doc = faa_build(out, center, radius, name + " (FAA)", cifp_path=cifp_path, progress=progress,
                    ceiling=base.get("ceiling_ft", 17000))
    if base.get("coastline") and not doc.get("coastline"):
        doc["coastline"] = base["coastline"]
        with open(out, "w", encoding="utf-8") as f:
            json.dump(doc, f, indent=1)
    cfg["airspace"] = os.path.join("airspaces", os.path.basename(out))
    save_config(cfg)
    return out


def chart_update(cfg, name=None, chart_file=None, progress=print):
    """Download an FAA sectional and re-project it under the scope (needs rasterio)."""
    import subprocess
    from tracon import charts
    if not charts.available() and paths.FROZEN:
        raise RuntimeError("The chart add-on (rasterio) is missing from this build - rebuild the installer "
                           "with build_windows_installer.bat, which includes it.")
    if not charts.available():
        progress("Installing the optional chart packages (rasterio, numpy)... one time only")
        r = subprocess.run([sys.executable, "-m", "pip", "install", "rasterio"], capture_output=True, text=True)
        if r.returncode != 0:
            raise RuntimeError("pip install rasterio failed: " + (r.stderr or r.stdout)[-200:])
        import importlib
        importlib.invalidate_caches()
    src = paths.resolve_airspace(cfg["airspace"])
    with open(src, "r", encoding="utf-8") as f:
        base = json.load(f)
    center, radius = tuple(base["center"]), float(base.get("radius_nm", 50))
    path = chart_file or charts.download_sectional(name or cfg.get("sectional", "Los Angeles"), progress)
    png = charts.build_backdrop(path, center, radius, charts.backdrop_name(center), progress=progress)
    cfg["chart_backdrop"] = True
    save_config(cfg)
    return png


# ---------------------------------------------------------------------- menu
def menu(cfg):
    import pygame
    scr = pygame.display.get_surface()
    clock = pygame.time.Clock()
    name = pygame.font.match_font("consolas,dejavusansmono,liberationmono,couriernew,monospace")
    big = pygame.font.Font(name, 46) if name else pygame.font.Font(None, 52)
    f = pygame.font.Font(name, 20) if name else pygame.font.Font(None, 26)
    sm = pygame.font.Font(name, 15) if name else pygame.font.Font(None, 20)
    green, dim, bg = (90, 255, 120), (0, 150, 60), (0, 8, 0)
    editing = None
    buf = ""
    while True:
        for ev in pygame.event.get():
            if ev.type == pygame.QUIT:
                return False
            if ev.type == pygame.TEXTINPUT and editing:
                buf += ev.text
            if ev.type == pygame.KEYDOWN:
                if editing:
                    if ev.key == pygame.K_RETURN:
                        if editing == "sdr_host":
                            cfg["sdr_host"] = buf.strip() or cfg["sdr_host"]
                        elif editing == "fr24_token":
                            cfg["fr24_token"] = buf.strip()
                        editing = None
                    elif ev.key == pygame.K_ESCAPE:
                        editing = None
                    elif ev.key == pygame.K_BACKSPACE:
                        buf = buf[:-1]
                    continue
                k = ev.key
                if k in (pygame.K_1, pygame.K_2, pygame.K_3):
                    cfg["mode"] = MODES[k - pygame.K_1]
                elif k in (pygame.K_LEFT, pygame.K_RIGHT):
                    cfg["level"] = max(1, min(5, cfg["level"] + (1 if k == pygame.K_RIGHT else -1)))
                elif k in (pygame.K_UP, pygame.K_DOWN):
                    opts = [0, 15, 30, 45, 60, 90]
                    i = opts.index(cfg["shift_minutes"]) if cfg["shift_minutes"] in opts else 2
                    cfg["shift_minutes"] = opts[max(0, min(len(opts) - 1, i + (1 if k == pygame.K_UP else -1)))]
                elif k == pygame.K_s:
                    i = SOURCES.index(cfg["source"]) if cfg["source"] in SOURCES else 0
                    cfg["source"] = SOURCES[(i + 1) % len(SOURCES)]
                elif k == pygame.K_h:
                    editing, buf = "sdr_host", cfg["sdr_host"]
                elif k == pygame.K_t:
                    editing, buf = "fr24_token", ""
                elif k == pygame.K_d:
                    cfg["display"] = "modern" if cfg["display"] == "classic" else "classic"
                elif k == pygame.K_w:
                    cfg["real_weather"] = not cfg["real_weather"]
                elif k == pygame.K_g:
                    from tracon import howto
                    if not howto.run(cfg, save_config):
                        return False
                elif k == pygame.K_o:
                    cfg["show_howto"] = not cfg.get("show_howto", True)
                    save_config(cfg)
                elif k == pygame.K_v:
                    from tracon.charts import SECTIONALS
                    i = SECTIONALS.index(cfg["sectional"]) if cfg["sectional"] in SECTIONALS else -1
                    cfg["sectional"] = SECTIONALS[(i + 1) % len(SECTIONALS)]
                elif k == pygame.K_a:
                    files = paths.list_airspaces()
                    cur = os.path.basename(cfg["airspace"])
                    i = files.index(cur) if cur in files else -1
                    cfg["airspace"] = os.path.join("airspaces", files[(i + 1) % len(files)])
                elif k in (pygame.K_u, pygame.K_c):
                    lines = []
                    job = faa_update if k == pygame.K_u else chart_update

                    def prog(msg):
                        lines.append(str(msg))
                        scr.fill(bg)
                        for j, ln in enumerate(lines[-20:]):
                            scr.blit(sm.render(ln, True, green), (40, 40 + j * 22))
                        pygame.display.flip()
                        pygame.event.pump()
                    try:
                        job(cfg, progress=prog)
                        prog("Done - press any key")
                    except Exception as e:  # noqa: BLE001
                        prog(f"FAILED: {e}")
                        if job is faa_update:
                            prog("You can download CIFP_YYMMDD.zip yourself from the FAA CIFP page and run:")
                            prog("   python main.py --faa-update --cifp <path to the zip>")
                        else:
                            prog("Press V to try another sectional, or download the GEO-TIFF zip from the FAA")
                            prog("VFR charts page and run:  python main.py --chart-file <path to the zip>")
                        prog("Press any key")
                    waiting = True
                    while waiting:
                        for e2 in pygame.event.get():
                            if e2.type in (pygame.KEYDOWN, pygame.QUIT):
                                waiting = False
                        clock.tick(30)
                elif k in (pygame.K_RETURN, pygame.K_KP_ENTER):
                    save_config(cfg)
                    return True
                elif k == pygame.K_ESCAPE:
                    return False
        scr.fill(bg)
        w, h = scr.get_size()
        y = 70
        s = big.render("T R A C O N   2 0 2 6", True, green)
        scr.blit(s, s.get_rect(midtop=(w // 2, y)))
        y += 70
        s = sm.render(f"v{__version__}  -  approach control radar simulator  -  inspired by TRACON (Wesson International, 1988)", True, dim)
        scr.blit(s, s.get_rect(midtop=(w // 2, y)))
        y += 40
        src_note = {"none": "simulated traffic only", "sbs": f"your SDR via dump1090 SBS port {cfg['sbs_port']}",
                    "dump1090": f"your SDR via dump1090 web JSON port {cfg['http_port']}",
                    "airplanes.live": "free community feed (no key)", "adsb.lol": "free community feed (no key)",
                    "adsb.fi": "free community feed (no key)",
                    "fr24": "Flightradar24 API - token " + ("set" if cfg.get("fr24_token") else "MISSING (press T)")}
        rows = [
            ("1/2/3  MODE", cfg["mode"].upper(), {"classic": "generated traffic, like the original",
                                                    "live-seed": "real aircraft become your traffic",
                                                    "live-watch": "watch real traffic on the scope"}[cfg["mode"]]),
            ("<- ->  LEVEL", str(cfg["level"]), "traffic density 1-5"),
            ("UP/DN  SHIFT", f"{cfg['shift_minutes']} min" if cfg["shift_minutes"] else "ENDLESS", ""),
            ("S      SOURCE", cfg["source"], src_note.get(cfg["source"], "")),
            ("H      SDR HOST", cfg["sdr_host"] if editing != "sdr_host" else buf + "_", "PC running dump1090"),
            ("T      FR24 TOKEN", ("*" * min(12, len(cfg.get("fr24_token", "")))) if editing != "fr24_token" else buf + "_", "optional, paid"),
            ("D      DISPLAY", cfg["display"].upper(), "classic phosphor sweep / modern STARS-like"),
            ("W      REAL WEATHER", "ON" if cfg["real_weather"] else "OFF", "METAR winds pick runways"),
            ("A      AIRSPACE", os.path.splitext(os.path.basename(cfg["airspace"]))[0].replace("_tracon", "")[:16],
             "FAA data" if cfg["airspace"].endswith("_faa.json") else "built-in (approx.)"),
            ("U      UPDATE FAA DATA", "", "download current FAA CIFP: real fixes, SIDs, STARs, approaches"),
            ("V      SECTIONAL", cfg["sectional"][:16], "which FAA VFR chart covers your airspace"),
            ("C      GET CHART", "", "download + fit that sectional under the scope (F9 in game)"),
            ("G / O  HOW-TO GUIDE", "AT START " + ("ON" if cfg.get("show_howto", True) else "OFF"),
             "G = open the guide now,  O = show it at start on/off"),
        ]
        for key, val, note in rows:
            scr.blit(f.render(f"{key:<18} {val:<16}", True, green), (w // 2 - 420, y))
            scr.blit(sm.render(note, True, dim), (w // 2 + 110, y + 4))
            y += 34
        y += 20
        s = f.render("ENTER = start shift      ESC = quit", True, green)
        scr.blit(s, s.get_rect(midtop=(w // 2, y)))
        pygame.display.flip()
        clock.tick(30)


# ---------------------------------------------------------------------- main
def run(cfg, show_menu=True):
    import pygame
    from tracon.audio import Audio
    from tracon.ui import UI
    pygame.init()
    pygame.display.set_mode(tuple(cfg.get("window", [1600, 960])), pygame.RESIZABLE)
    pygame.display.set_caption(f"TRACON 2026  v{__version__}")
    pygame.key.start_text_input()
    if show_menu and cfg.get("show_howto", True):
        from tracon import howto
        if not howto.run(cfg, save_config):
            pygame.quit()
            return
    if show_menu and not menu(cfg):
        pygame.quit()
        return
    audio = Audio(enabled=cfg.get("sound", True), voice=cfg.get("voice", False))
    while True:
        sim, wx = build(cfg, audio)
        ui = UI(sim, cfg, audio)
        ui.wx_line = "WIND fetching METAR..." if wx else f"WIND (sim) {cfg.get('fallback_wind')}"
        clock = pygame.time.Clock()
        saved = False
        restart = False
        running = True
        while running:
            real_dt = min(0.1, clock.tick(60) / 1000.0)
            for ev in pygame.event.get():
                if ev.type == pygame.QUIT:
                    running = False
                elif sim.over and ev.type == pygame.KEYDOWN:
                    if ev.key == pygame.K_n:
                        restart, running = True, False
                    elif ev.key == pygame.K_ESCAPE:
                        running = False
                else:
                    ui.handle(ev)
            apply_weather(sim, wx, ui)
            if not ui.paused and not sim.over:
                left = real_dt * ui.speed
                while left > 1e-6:
                    step = min(0.25, left)
                    sim.update(step)
                    left -= step
            ui.tick_sweep(real_dt)
            ui.draw()
            pygame.display.flip()
            if sim.over and not saved:
                saved = True
                save_score(sim)
        if not sim.over and sim.mode != "live-watch" and sim.time > 60:
            save_score(sim)
        if sim.feed:
            sim.feed.stop()
        if not restart:
            break
    pygame.quit()


def headless_test(cfg, seconds):
    """Run the simulation without graphics (CI / smoke test)."""
    cfg = dict(cfg, real_weather=False)
    sim, _ = build(cfg)
    t = 0.0
    while t < seconds and not sim.over:
        # crude auto-controller so arrivals actually land in the test
        for a in sim.aircraft:
            if a.live:
                continue
            if a.state == "INCOMING":
                sim.command(f"{a.callsign} ACC")
            elif a.state == "OWNED" and a.kind == "ARR" and a.runway is None:
                rw = a.dest.active
                sim.command(f"{a.callsign} D{int((a.dest.elev + 3000) // 100) + 1} APP")
                # put it on a 12 NM final directly (test shortcut)
                from tracon.geo import move
                a.x, a.y = move(rw.thr_x, rw.thr_y, rw.course + 180, 12)
                a.hdg = a.tgt_hdg = rw.course
                a.alt = rw.airport.elev + 12 * 318 - 200
                a.tgt_alt = a.alt
            elif a.state == "OWNED" and a.established:
                sim.command(f"{a.callsign} HO")
            elif a.state == "OWNED" and a.kind in ("DEP", "OVR"):
                g = a.exit_gate
                alt = max(getattr(a, "exit_req", g.exit_alt), int(a.tgt_alt)) // 100
                if a.route:
                    sim.command(f"{a.callsign} C{alt} HO")
                else:
                    sim.command(f"{a.callsign} C{alt} DCT {g.id} HO")
        sim.update(0.5)
        t += 0.5
    return sim


def main():
    ap = argparse.ArgumentParser(description="TRACON 2026")
    ap.add_argument("--mode", choices=MODES)
    ap.add_argument("--level", type=int, choices=range(1, 6))
    ap.add_argument("--source", choices=SOURCES)
    ap.add_argument("--host", help="IP/hostname of the PC running dump1090")
    ap.add_argument("--airspace", help="path to an airspace JSON")
    ap.add_argument("--no-menu", action="store_true")
    ap.add_argument("--test", type=float, metavar="SECONDS", help="headless smoke test")
    ap.add_argument("--faa-update", action="store_true", help="download FAA CIFP and build real airspace data")
    ap.add_argument("--cifp", help="use this CIFP_YYMMDD.zip / FAACIFP18 instead of downloading")
    ap.add_argument("--center", nargs=2, type=float, metavar=("LAT", "LON"))
    ap.add_argument("--radius", type=float)
    ap.add_argument("--name")
    ap.add_argument("--chart", nargs="?", const="", metavar="SECTIONAL",
                    help='download an FAA sectional backdrop, e.g. --chart "Los Angeles"')
    ap.add_argument("--chart-file", help="use a sectional GEO-TIFF zip/tif you downloaded yourself")
    a = ap.parse_args()
    cfg = load_config()
    for k, v in (("mode", a.mode), ("level", a.level), ("source", a.source), ("sdr_host", a.host),
                 ("airspace", a.airspace)):
        if v is not None:
            cfg[k] = v
    if a.chart is not None or a.chart_file:
        print(chart_update(cfg, name=a.chart or None, chart_file=a.chart_file))
        return
    if a.faa_update:
        out = faa_update(cfg, cifp_path=a.cifp, center=a.center, radius=a.radius, name=a.name)
        print(f"Airspace set to {out}")
        return
    if a.test:
        sim = headless_test(cfg, a.test)
        for _, msg, _ in sim.log:
            print(msg)
        print(f"\nRESULT score={sim.score} rank={sim.rank()} stats={sim.stats}")
        return
    run(cfg, show_menu=not a.no_menu)


if __name__ == "__main__":
    main()
