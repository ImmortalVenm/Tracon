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
    "fr24_token": "", "airspace": "airspaces/central_coast.json",
    "live_overlay": True, "fill_with_sim": True, "real_weather": True,
    "fallback_wind": [290, 10], "sound": True, "voice": False, "window": [1600, 960],
    "map_detail": 1, "chart_backdrop": False, "chart_override": "", "show_howto": True,
    "rules": "classic", "weather": "clear", "pilots": "perfect", "emergencies": "none", "equipment": "perfect",
    "traffic": "live", "weather_mode": "real", "sdr_link": "sbs", "show_real_marker": True, "radar_overlay": True,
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
        png = charts.make_for(center, radius, name or cfg.get("chart_override", ""), progress)
    cfg["chart_backdrop"] = True
    save_config(cfg)
    return png


# ---------------------------------------------------------------------- menu
def menu(cfg):
    """Main menu. Returns 'play', ('lesson', n), 'demo', or None to quit."""
    import pygame
    from tracon import screens
    from tracon.sim import LEVELS
    scr = pygame.display.get_surface()
    clock = pygame.time.Clock()
    from tracon import style as S
    editing = None
    buf = ""
    hits = []                                   # (rect, key) - rows and buttons are clickable

    def progress_job(job):
        lines = []

        def prog(msg):
            lines.append(str(msg))
            scr.fill(S.BG)
            S.text(scr, "Working...", (40, 30), S.ACCENT, 18, 700)
            for j, ln in enumerate(lines[-20:]):
                col = S.ALARM_TXT if ln.startswith("FAILED") else S.TEXT2
                S.text(scr, ln, (40, 70 + j * 24), col, 14, mono=True)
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
        while True:
            e2 = pygame.event.wait()
            if e2.type in (pygame.KEYDOWN, pygame.QUIT):
                return

    while True:
        for ev in pygame.event.get():
            if ev.type == pygame.QUIT:
                return None
            if ev.type == pygame.TEXTINPUT and editing:
                buf += ev.text
            if ev.type == pygame.MOUSEBUTTONDOWN and ev.button == 1 and not editing:
                for r, key in hits:
                    if r.collidepoint(ev.pos):
                        pygame.event.post(pygame.event.Event(pygame.KEYDOWN, key=key, mod=0, unicode="", scancode=0))
                        break
            if ev.type != pygame.KEYDOWN:
                continue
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
            elif k == pygame.K_m:
                cfg["mode"] = MODES[(MODES.index(cfg["mode"]) + 1) % len(MODES)] if cfg["mode"] in MODES else MODES[0]
            elif k in (pygame.K_LEFT, pygame.K_RIGHT):
                cfg["level"] = (cfg["level"] - 1 + (1 if k == pygame.K_RIGHT else -1)) % 5 + 1
                cfg["traffic_count"] = LEVELS[cfg["level"]][2]
            elif k in (pygame.K_UP, pygame.K_DOWN):
                opts = [0, 15, 30, 45, 60, 90]
                i = opts.index(cfg["shift_minutes"]) if cfg["shift_minutes"] in opts else 2
                cfg["shift_minutes"] = opts[max(0, min(len(opts) - 1, i + (1 if k == pygame.K_UP else -1)))]
            elif k == pygame.K_a:
                screens.airport_picker(cfg)
                save_config(cfg)
            elif k == pygame.K_r:
                cfg["rules"] = "relaxed" if cfg.get("rules", "classic") == "classic" else "classic"
            elif k == pygame.K_e:
                screens.setup_screen(cfg)
                save_config(cfg)
            elif k == pygame.K_l:
                choice = screens.lessons_menu()
                if choice == "demo":
                    return "demo"
                if choice is not None:
                    return ("lesson", choice)
            elif k == pygame.K_p:
                return "demo"
            elif k == pygame.K_s:
                i = SOURCES.index(cfg["source"]) if cfg["source"] in SOURCES else 0
                cfg["source"] = SOURCES[(i + 1) % len(SOURCES)]
            elif k == pygame.K_h:
                editing, buf = "sdr_host", cfg["sdr_host"]
            elif k == pygame.K_t:
                editing, buf = "fr24_token", ""
            elif k == pygame.K_g:
                from tracon import howto
                if not howto.run(cfg, save_config):
                    return None
            elif k == pygame.K_o:
                cfg["show_howto"] = not cfg.get("show_howto", True)
                save_config(cfg)
            elif k == pygame.K_v:
                from tracon.charts import SECTIONALS
                i = SECTIONALS.index(cfg["sectional"]) if cfg["sectional"] in SECTIONALS else -1
                cfg["sectional"] = SECTIONALS[(i + 1) % len(SECTIONALS)]
            elif k in (pygame.K_u, pygame.K_c):
                progress_job(faa_update if k == pygame.K_u else chart_update)
            elif k in (pygame.K_RETURN, pygame.K_KP_ENTER):
                save_config(cfg)
                return "play"
            elif k == pygame.K_ESCAPE:
                return None
        scr.fill(S.BG)
        w, h = scr.get_size()
        hits = []
        try:
            with open(paths.resolve_airspace(cfg["airspace"]), "r", encoding="utf-8") as fh:
                apname = json.load(fh).get("name", "")
        except (OSError, json.JSONDecodeError):
            apname = "?"
        classic = cfg.get("rules", "classic") == "classic"
        src_note = {"none": "simulated traffic only", "sbs": f"your SDR via dump1090 SBS port {cfg['sbs_port']}",
                    "dump1090": f"your SDR via dump1090 web JSON port {cfg['http_port']}",
                    "airplanes.live": "free community feed (no key)", "adsb.lol": "free community feed (no key)",
                    "adsb.fi": "free community feed (no key)",
                    "fr24": "Flightradar24 API - token " + ("set" if cfg.get("fr24_token") else "MISSING (press T)")}
        K = pygame
        session = [
            ("A", K.K_a, "Airport", apname, "pick a sector, or type any US airport"),
            ("M", K.K_m, "Mode", cfg["mode"].upper(), {"classic": "generated traffic, like the original",
                                                          "live-seed": "real aircraft become your traffic",
                                                          "live-watch": "watch real traffic on the scope"}[cfg["mode"]]),
            ("R", K.K_r, "Rules", cfg.get("rules", "classic").title(), "Classic = the 1990 manual · Relaxed = gentler"),
            ("← →", K.K_RIGHT, "Level", f"{cfg['level']}  ({cfg.get('traffic_count') or LEVELS[cfg['level']][2]} aircraft)"
             if classic else str(cfg["level"]), "traffic 1-5 (fine-tune in Setup)"),
            ("E", K.K_e, "Setup", f"{cfg.get('weather', 'clear').title()} · {cfg.get('pilots', 'perfect')} pilots · "
             + ("no" if cfg.get("emergencies", "none") == "none" else cfg.get("emergencies")) + " emergencies",
             "weather, wind, pilots, equipment, traffic"),
        ]
        if not classic:
            session.append(("↑ ↓", K.K_UP, "Shift", f"{cfg['shift_minutes']} min" if cfg["shift_minutes"] else "Endless", ""))
        learn = [
            ("L", K.K_l, "Lessons", "6 lessons", "learn step by step"),
            ("P", K.K_p, "Demo", "", "watch the computer work a shift"),
            ("G  O", K.K_g, "How-to guide", "at start: " + ("on" if cfg.get("show_howto", True) else "off"),
             "G opens it · O switches it on/off at start"),
        ]
        live = [
            ("S", K.K_s, "Traffic source", cfg["source"], src_note.get(cfg["source"], "")),
            ("H", K.K_h, "SDR host", cfg["sdr_host"] if editing != "sdr_host" else buf + "|", "PC running dump1090"),
            ("T", K.K_t, "FR24 token", ("•" * min(12, len(cfg.get("fr24_token", "")))) if editing != "fr24_token" else buf + "|",
             "optional, paid"),
        ]
        maps = [
            ("U", K.K_u, "FAA data", "download", "real fixes, SIDs, STARs and approaches for this airport"),
            ("V  C", K.K_v, "Chart", cfg["sectional"], "V picks the FAA sectional, C downloads it (F9 in game)"),
        ]
        cw = min(1040, w - 60)
        x0 = (w - cw) // 2
        y = 34
        S.logo(scr, (x0 + 22, y + 22), 20)
        S.text(scr, "TRACON 2026", (x0 + 56, y + 2), S.TEXT, 34, 700)
        S.text(scr, f"v{__version__} · approach control radar simulator · inspired by TRACON (Wesson International, 1988)",
               (x0 + 58, y + 46), S.MUTED, 13)
        y += 86
        colw = (cw - 24) // 2

        def section(x, y, title, rows):
            S.text(scr, title, (x, y), S.MUTED, 11, 600)
            y += 20
            box = pygame.Rect(x, y, colw, 12 + 46 * len(rows))
            S.rrect(scr, box, S.CARD, S.CARD_LINE, 12)
            yy = y + 6
            mouse = pygame.mouse.get_pos()
            for badge, key, label, val, note in rows:
                rr = pygame.Rect(x + 6, yy, colw - 12, 44)
                if rr.collidepoint(mouse):
                    S.rrect(scr, rr, (22, 33, 46), None, 8)
                hits.append((rr, key))
                bw = max(30, S.width(badge, 11, 600, True) + 14)
                b = pygame.Rect(rr.x + 8, rr.y + 11, bw, 22)
                S.rrect(scr, b, S.CHIP, S.CHIP_LINE, 6)
                S.text(scr, badge, b.center, S.ACCENT, 11, 600, True, "center")
                lx = rr.x + 8 + 64
                S.text(scr, label, (lx, rr.y + 5), S.TEXT, 13, 600)
                S.text(scr, S.fit(note, colw - 64 - 30, 11), (lx, rr.y + 24), S.MUTED, 11)
                if val:
                    S.text(scr, S.fit(str(val), colw - 64 - 30 - S.width(label, 13, 600) - 30, 13, 600),
                           (rr.right - 10, rr.y + 5), S.ACCENT, 13, 600, anchor="topright")
                yy += 46
            return box.bottom + 18

        ly = section(x0, y, "SESSION", session)
        ly = section(x0, ly, "LEARN", learn)
        ry = section(x0 + colw + 24, y, "LIVE TRAFFIC", live)
        ry = section(x0 + colw + 24, ry, "MAPS & FAA DATA", maps)
        y = max(ly, ry) + 4
        bx = x0
        for label, key, primary in (("Start  ·  ENTER", K.K_RETURN, True), ("Lessons  ·  L", K.K_l, False),
                                    ("Demo  ·  P", K.K_p, False), ("Quit  ·  ESC", K.K_ESCAPE, False)):
            bw = S.width(label, 14, 600) + 40
            b = pygame.Rect(bx, y, bw, 44)
            S.button(scr, b, label, primary=primary, size=14, hover=b.collidepoint(pygame.mouse.get_pos()))
            hits.append((b, key))
            bx += bw + 10
        if editing:
            S.text(scr, "Type, then ENTER to save or ESC to cancel", (bx + 10, y + 14), S.WARN, 13)
        pygame.display.flip()
        clock.tick(30)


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
    pygame.init()
    pygame.display.set_mode(tuple(cfg.get("window", [1600, 960])), pygame.RESIZABLE)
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
