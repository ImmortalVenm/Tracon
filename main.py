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
SOURCES = ["none", "live", "sbs", "dump1090", "airplanes.live", "adsb.lol", "adsb.fi", "fr24"]
DEFAULTS = {
    "mode": "classic", "level": 2, "shift_minutes": 30, "source": "none",
    "sdr_host": "127.0.0.1", "sbs_port": 30003, "http_port": 8080, "poll_s": 5,
    "fr24_token": "", "airspace": "airspaces/central_coast.json",
    "live_overlay": True, "fill_with_sim": True, "real_weather": True,
    "fallback_wind": [290, 10], "sound": True, "voice": False, "voice_commands": True, "voice_send": "send", "window": "fit", "dpi": "auto", "chart_edge": "fade",
    "map_detail": 1, "chart_backdrop": False, "chart_override": "", "show_howto": True,
    "rules": "classic", "weather": "clear", "pilots": "perfect", "emergencies": "none", "equipment": "perfect",
    "traffic": "live", "weather_mode": "real", "sdr_link": "sbs", "show_real_marker": True, "radar_overlay": True,
    "fullscreen": False,
    "traffic_count": None, "traffic_minutes": 30,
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
            json.dump({k: v for k, v in cfg.items() if not k.startswith("_")}, f, indent=2)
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
    sim.set_wind(fw[0], fw[1] or 0)
    sim.radar = None
    if cfg.get("real_weather", True) and cfg.get("radar_overlay", True):
        from tracon.radar import Radar
        sim.radar = Radar(sp.center, sp.radius)
    if src == "fr24" and feed is None:
        sim.say("FR24 needs an API token in config.json (fr24_token)", "red")
    return sim, wx


def apply_weather(sim, wx, ui=None):
    """Use new METAR data whenever it arrives (every ~10 minutes): runways, runway changes, cloud base."""
    if wx is None or not wx.ready.is_set() or getattr(wx, "_applied", -1) == wx.version:
        return
    first = getattr(wx, "_applied", -1) == -1
    wx._applied = wx.version
    if not wx.winds:
        if first:
            sim.say(wx.status, "yellow")
            if ui is not None:
                ui.wx_line = f"Simulated wind {sim.cfg.get('fallback_wind')} ({wx.status})"
        return
    before = {ap.id: ap.active.id for ap in sim.airspace.airports}
    sim.airspace.set_wind(wx.winds)
    main = sim.airspace.raw.get("main_airport") or sim.airspace.airports[0].id
    mw = wx.winds.get(main) or next(iter(wx.winds.values()))
    sim.set_wind(mw[0], mw[1])
    for ap in sim.airspace.airports:
        if not first and before.get(ap.id) != ap.active.id:
            name = ap.id[1:] if len(ap.id) == 4 and ap.id[0] == "K" else ap.id
            sim.say(f"{name} TOWER: runway change - now using runway {ap.active.id} (wind shift). "
                    f"Aircraft already cleared keep their runway.", "yellow")
            if sim.audio:
                sim.audio.play("alert")
    obs = wx.obs.get(main) or next(iter(wx.obs.values()), None)
    sim.metar = dict(wx.obs)
    if obs is not None and sim.cfg.get("weather_mode", "real") in ("real", "real+storms"):
        base = "stormy" if sim.cfg.get("weather_mode") == "real+storms" else "clear"
        if base != "stormy":
            if obs["category"] in ("IFR", "LIFR"):
                base = "minimums"            # low cloud / fog: some approaches end in a go-around
            elif (obs["gust"] or 0) >= 25:
                base = "turbulent"
        if base != sim.weather:
            sim.weather = base
            if not first:
                sim.say(f"Weather now {obs['category']}: {base}", "cyan")
    from tracon.weather import describe
    line = describe(obs) if obs else "METAR ok"
    if first:
        sim.say(f"METAR {main}: {line}", "cyan")
    if ui is not None:
        ui.wx_line = f"{main}: {line}"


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
    if chart_file:
        png = charts.build_backdrop(chart_file, center, radius, charts.backdrop_name(center), progress=progress)
    else:
        png = charts.make_for(center, radius, name or cfg.get("chart_override", ""), progress,
                              join=cfg.get("chart_edge", "fade") == "join")
    cfg["chart_backdrop"] = True
    save_config(cfg)
    return png


def voice_model(cfg, progress=print):
    """Download the offline speech model used by voice commands (about 40 MB, once)."""
    from tracon import voice
    if not voice.available():
        raise RuntimeError("The voice add-on (vosk, sounddevice) isn't installed. "
                           "On Ubuntu also install libportaudio2.")
    return voice.download_model(progress)


def check_addons():
    """Packaged-build check: do the optional native libraries load? Writes addons.txt next to the config too
    (the Windows build has no console)."""
    lines, ok = [], True
    for name, mod in (("chart backdrop", "rasterio"), ("voice recognition", "vosk"), ("microphone", "sounddevice")):
        try:
            m = __import__(mod)
            extra = ""
            if mod == "sounddevice":
                extra = " - " + m.get_portaudio_version()[1]
            lines.append(f"OK    {name} ({mod} {getattr(m, '__version__', '')}){extra}")
        except Exception as e:  # noqa: BLE001
            lines.append(f"MISSING {name} ({mod}): {str(e)[:120]}")
            if mod in ("vosk", "sounddevice"):
                ok = False
    text = "\n".join(lines)
    print(text)
    try:
        os.makedirs(paths.USER_DIR, exist_ok=True)
        with open(os.path.join(paths.USER_DIR, "addons.txt"), "w", encoding="utf-8") as f:
            f.write(text + "\n")
    except OSError:
        pass
    return 0 if ok else 1


# ---------------------------------------------------------------------- menu
def menu(cfg):
    """Start screen. Returns 'play', ('lesson', n), 'demo', or None to quit."""
    from tracon import menus
    return menus.start_screen(cfg, {"save": save_config, "faa_update": faa_update, "chart_update": chart_update,
                                    "voice_model": voice_model})


# ---------------------------------------------------------------------- main
def play_session(cfg, audio, action):
    """One session (shift, lesson or demo). Returns True to go back to the menu, False to quit."""
    import pygame
    from tracon.ui import UI
    from tracon import lessons
    from tracon.autopilot import AIController
    while True:
        scfg = dict(cfg)
        lesson = None
        ai = None
        if isinstance(action, tuple):
            scfg.update(lessons.LESSON_CFG)
            lesson = lessons.LESSONS[action[1]]()
        elif action == "demo":
            scfg.update(lessons.LESSON_CFG, level=2, traffic_count=12, traffic_minutes=25, seed=11,
                        airspace=cfg.get("airspace", lessons.LESSON_CFG["airspace"]))
        elif not scfg.get("_cli_engine"):
            from tracon import options
            options.apply(scfg)                 # the start screen's Traffic / Weather choices
        sim, wx = build(scfg, audio)
        if lesson is not None:
            lesson.start(sim)
        elif action == "demo":
            lessons.Demo().start(sim)
            ai = AIController(sim)
        ui = UI(sim, scfg, audio)
        ui.wx_line = "WIND fetching METAR..." if wx else f"WIND (sim) {scfg.get('fallback_wind')}"
        clock = pygame.time.Clock()
        saved = False
        nxt = None
        while nxt is None:
            real_dt = min(0.1, clock.tick(60) / 1000.0)
            for ev in pygame.event.get():
                if ev.type == pygame.QUIT:
                    nxt = "quit"
                elif ev.type == pygame.KEYDOWN and ev.key == pygame.K_F12:
                    nxt = "menu"
                elif sim.over and ev.type == pygame.KEYDOWN:
                    if ev.key == pygame.K_n:
                        nxt = "again"
                    elif ev.key == pygame.K_ESCAPE:
                        nxt = "menu"
                elif ev.type == pygame.KEYDOWN and ev.key == pygame.K_ESCAPE and (lesson or ai) \
                        and not ui.text and not ui.show_help:
                    nxt = "menu"
                else:
                    ui.handle(ev)
            apply_weather(sim, wx, ui)
            if not ui.paused and not sim.over:
                left = real_dt * ui.speed
                while left > 1e-6:
                    step = min(0.25, left)
                    if ai is not None:
                        ai.tick(step)
                    sim.update(step)
                    left -= step
            ui.tick_sweep(real_dt)
            ui.draw()
            pygame.display.flip()
            if sim.over and not saved:
                saved = True
                if lesson is None and ai is None and not sim.no_record:
                    save_score(sim)
        if not sim.over and lesson is None and ai is None and sim.mode != "live-watch" and sim.time > 60:
            save_score(sim)
        ui.close_popout()
        if sim.feed:
            sim.feed.stop()
        if getattr(sim, "radar", None):
            sim.radar.stop()
        if wx is not None:
            wx.stop()
        if nxt != "again":
            return nxt != "quit"


def run(cfg, show_menu=True):
    import pygame
    from tracon.audio import Audio
    from tracon import display
    display.setup_scaling(cfg)              # must come before the window exists
    pygame.init()
    display.open_window(cfg)
    pygame.display.set_caption(f"TRACON 2026  v{__version__}")
    pygame.key.start_text_input()
    if show_menu and cfg.get("show_howto", True):
        from tracon import howto
        if not howto.run(cfg, save_config):
            pygame.quit()
            return
    audio = Audio(enabled=cfg.get("sound", True), voice=cfg.get("voice", False))
    while True:
        action = menu(cfg) if show_menu else "play"
        if action is None:
            break
        if not play_session(cfg, audio, action) or not show_menu:
            break
    pygame.quit()


def headless_test(cfg, seconds):
    """Run the simulation without graphics, with the AI controller playing (smoke test)."""
    from tracon.autopilot import AIController
    cfg = dict(cfg, real_weather=False)
    sim, _ = build(cfg)
    ai = AIController(sim)
    t = 0.0
    while t < seconds and not sim.over:
        ai.tick(0.5)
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
    ap.add_argument("--check-addons", action="store_true",
                    help="check the optional add-ons load (chart, voice); exit code 1 if voice can't")
    ap.add_argument("--faa-update", action="store_true", help="download FAA CIFP and build real airspace data")
    ap.add_argument("--cifp", help="use this CIFP_YYMMDD.zip / FAACIFP18 instead of downloading")
    ap.add_argument("--center", nargs=2, type=float, metavar=("LAT", "LON"))
    ap.add_argument("--radius", type=float)
    ap.add_argument("--name")
    ap.add_argument("--chart", nargs="?", const="", metavar="SECTIONAL",
                    help='download an FAA sectional backdrop, e.g. --chart "Los Angeles"')
    ap.add_argument("--chart-file", help="use a sectional GEO-TIFF zip/tif you downloaded yourself")
    ap.add_argument("--airport", metavar="CODE", help="build a sector around any US airport (e.g. KSBP) and use it")
    a = ap.parse_args()
    if a.check_addons:
        sys.exit(check_addons())
    cfg = load_config()
    if a.mode or a.source:
        cfg["_cli_engine"] = True               # --mode/--source given: use them as they are
    for k, v in (("mode", a.mode), ("level", a.level), ("source", a.source), ("sdr_host", a.host),
                 ("airspace", a.airspace)):
        if v is not None:
            cfg[k] = v
    if a.chart is not None or a.chart_file:
        print(chart_update(cfg, name=a.chart or None, chart_file=a.chart_file))
        return
    if a.airport:
        from tracon import sectors
        out = sectors.save_sector(a.airport)
        cfg["airspace"] = os.path.join("airspaces", os.path.basename(out))
        save_config(cfg)
        print(f"Built {out} - airspace set to {cfg['airspace']}")
        if not a.test:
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
