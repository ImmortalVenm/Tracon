"""TRACON 2026 test suite - no window needed.   python tests/run_all.py

1. every built-in sector loads and the computer controller works a Classic shift
2. all six lessons can be completed by a scripted student
3. every screen draws (hidden display)
4. a sector can be built around any US airport
5. v1.4: chart picker, METAR decoding, live aircraft following their real path, menus, Commands panel
6. v1.5: the chart backdrop fills the scope at full zoom-out and stays lined up at every zoom
7. v1.5: voice commands - spoken ATC phrases become commands; hold V to talk, tap V to type V
8. v1.5: the window fits small / scaled / portrait screens, and two-finger touch zooms and pans
9. v1.5.1: charts are cut to their map (no printed margin), fade or join neighbours; touch keyboard
Exits non-zero if anything fails.
"""
import os
import sys
import tempfile
import traceback

os.environ.setdefault("SDL_VIDEODRIVER", "dummy")
os.environ.setdefault("SDL_AUDIODRIVER", "dummy")
ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, ROOT)
os.chdir(ROOT)

from main import build, load_config  # noqa: E402
from tracon import lessons  # noqa: E402
from tracon.autopilot import AIController  # noqa: E402
from tracon.geo import dist  # noqa: E402

SECTORS = ["central_coast", "los_angeles", "san_francisco", "chicago", "miami", "boston", "seattle"]
FAILS = []


def check(name, ok, detail=""):
    print(f"  {'PASS' if ok else 'FAIL'}  {name}  {detail}")
    if not ok:
        FAILS.append(name)


def cfg_for(**kw):
    cfg = load_config()
    cfg.update(real_weather=False, source="none", mode="classic", rules="classic", weather="clear",
               pilots="perfect", emergencies="none", equipment="perfect", traffic_count=None,
               traffic_minutes=30, level=2, seed=3)
    cfg.update(kw)
    return cfg


def ai_shift(airspace, minutes=90, **kw):
    sim, _ = build(cfg_for(airspace=f"airspaces/{airspace}.json", **kw))
    ai = AIController(sim)
    t = 0.0
    while not sim.over and t < minutes * 60:
        ai.tick(0.5)
        sim.update(0.5)
        t += 0.5
    return sim


def test_sectors():
    print("1. sectors + computer controller (Classic, level 2)")
    for name in SECTORS:
        try:
            sim = ai_shift(name)
            st = sim.stats
            handled = st["landed"] + st["departed"] + st["overflown"]
            ok = sim.over and "HANDLED" in sim.over_reason and st["midair"] == 0
            check(name, ok, f"{sim.over_reason or 'not finished'}; handled {handled}, sep errors {st['sep_errors']}")
        except Exception:  # noqa: BLE001
            traceback.print_exc()
            check(name, False, "crashed")


def student(k, sim, les, i):
    """Follows each lesson's instructions the way a new player would."""
    ac = les.ac.get("a")
    c = sim.command
    rw = sim.airspace.airport("KSMX").active
    if k == 0:
        [lambda: setattr(sim, "selected", ac), lambda: c("ACC"), lambda: c("H230"), lambda: c("D60"),
         lambda: c("S210"), lambda: None][i]()
    elif k == 1:
        if i == 0:
            sim.selected = ac
        elif i == 1:
            c(f"D{rw.faf_alt // 100}")
        elif i == 2:
            c(f"H{int(round(rw.course - 30)) % 360:03d}")
        elif i == 3 and sim._tower_check(ac, rw) is None:
            c("APP")
    elif k == 2:
        g = ac.exit_gate
        if i == 0:
            sim.selected = ac
        elif i == 1:
            c("ACC")
        elif i == 3:
            c(f"C{ac.exit_req // 100}")
        elif i == 4:
            c(f"DCT {g.id}")
        elif i == 5:
            c(f"S{ac.exit_spd}")
        elif i == 6 and dist(ac.x, ac.y, g.x, g.y) < 4.5:
            c("HO")
    elif k == 3:
        if i == 0:
            c("SWA1407 ACC")
            c("DAL88 ACC")
        elif i == 1:
            c("DAL88 D80")
    elif k == 4:
        g = ac.exit_gate
        if i == 0:
            c("AAL1922 ACC")
        elif i == 2:
            c("C150")
        elif i == 3 and dist(ac.x, ac.y, g.x, g.y) < 30:
            c("D130")
        elif i == 4 and dist(ac.x, ac.y, g.x, g.y) < 4.5 and abs(ac.alt - 13000) < 200:
            c("HO")
    elif k == 5:
        if i == 0:
            sim.selected = ac
        elif i == 1:
            c(f"DCT {rw.if_id}")
        elif i == 2:
            c(f"D{rw.faf_alt // 100}")
        elif i == 3 and dist(ac.x, ac.y, rw.if_x, rw.if_y) < 2.5:
            c(f"H{int(round(rw.course)) % 360 or 360:03d}")
        elif i == 4 and sim._tower_check(ac, rw) is None:
            c(f"APP SMX {rw.id}")


def test_lessons():
    print("2. lessons")
    for k, cls in enumerate(lessons.LESSONS):
        try:
            cfg = load_config()
            cfg.update(lessons.LESSON_CFG)
            sim, _ = build(cfg)
            les = cls()
            les.start(sim)
            t, acted = 0, {}
            while not sim.over and t < 3600:
                if t % 2 == 0 and acted.get(les.i, -99) < t - 6:
                    student(k, sim, les, les.i)
                    acted[les.i] = t
                sim.update(1.0)
                t += 1
            check(f"lesson {cls.id} {cls.title}", les.done and "COMPLETE" in sim.over_reason, sim.over_reason)
        except Exception:  # noqa: BLE001
            traceback.print_exc()
            check(f"lesson {k + 1}", False, "crashed")


def test_screens():
    print("3. screens draw")
    import pygame
    pygame.init()
    for size in ((1280, 720), (1600, 960), (1920, 1080)):
        try:
            pygame.display.set_mode(size)
            from tracon.ui import UI
            cfg = cfg_for(airspace="airspaces/central_coast.json", level=3, seed=5, window=list(size),
                          weather="stormy")
            sim, _ = build(cfg)
            ui = UI(sim, cfg, None)
            ai = AIController(sim)
            for i in range(1200):
                ai.tick(0.5)
                sim.update(0.5)
                if i % 10 == 0:
                    ui.tick_sweep(5.0)
            own = [a for a in sim.aircraft if a.state == "OWNED"]
            sim.selected = own[0] if own else None
            ui.text = f"{own[0].callsign} D40 DCT GVO" if own else ""
            for tab in ("strips", "messages", "weather"):
                ui.tab = tab
                ui.draw()
            ui.show_help = True
            ui.draw()
            check(f"game screen {size[0]}x{size[1]}", True, f"{len(sim.aircraft)} aircraft")
        except Exception:  # noqa: BLE001
            traceback.print_exc()
            check(f"game screen {size[0]}x{size[1]}", False, "crashed")
    try:
        cfg = load_config()
        cfg.update(lessons.LESSON_CFG)
        sim, _ = build(cfg)
        lessons.L2().start(sim)
        from tracon.ui import UI
        ui = UI(sim, cfg, None)
        sim.update(5)
        ui.draw()
        check("lesson panel", True)
    except Exception:  # noqa: BLE001
        traceback.print_exc()
        check("lesson panel", False, "crashed")


def test_sector_builder():
    print("4. build a sector around any US airport")
    from tracon import paths, sectors
    old = paths.WRITE_AIRSPACES
    with tempfile.TemporaryDirectory() as tmp:
        try:
            paths.WRITE_AIRSPACES = tmp
            hits = sectors.search("SAN LUIS", 8)
            check("search 'SAN LUIS' finds KSBP", any(h["id"] == "KSBP" for h in hits), str([h["id"] for h in hits][:5]))
            out = sectors.save_sector("KSBP")
            sim, _ = build(cfg_for(airspace=out))
            check("KSBP sector loads", sim.airspace.airport("KSBP") is not None, os.path.basename(out))
        except Exception:  # noqa: BLE001
            traceback.print_exc()
            check("sector builder", False, "crashed")
        finally:
            paths.WRITE_AIRSPACES = old


def test_v14():
    print("5. v1.4 features")
    import math
    import time as _t
    import pygame
    from tracon import options, menus
    from tracon.charts import sectional_for
    from tracon.weather import parse
    # chart follows the airport (FAA IAC 2 corner coordinates)
    for name, (lat, lon), want in (("KSMX", (34.899, -120.457), "Los Angeles"), ("KSFO", (37.619, -122.375), "San Francisco"),
                                   ("KORD", (41.978, -87.904), "Chicago"), ("KMIA", (25.795, -80.290), "Miami")):
        got = sectional_for(lat, lon)
        check(f"chart for {name}", got == want, str(got))
    # METAR decoding and flight categories
    for raw, cat, ceil in (("KSMX 301756Z 29012G20KT 10SM CLR 18/07 A3001", "VFR", None),
                           ("KSBP 301756Z 31008KT 1 1/2SM BR BKN008 OVC015 13/12 A3000", "IFR", 800),
                           ("KSMX 301756Z 00000KT 1/2SM FG VV002 12/12 A3001", "LIFR", 200),
                           ("KSBA 301753Z VRB04KT 4SM HZ BKN030 15/10 A2999", "MVFR", 3000)):
        p = parse(raw)
        check(f"METAR {cat}", p["category"] == cat and p["ceiling_ft"] == ceil, f"{p['category']} ceiling {p['ceiling_ft']}")
    # traffic choice -> engine settings
    c = {"traffic": "live", "weather_mode": "real"}
    options.apply(c)
    check("Traffic 'live' -> live-seed + live feed", (c["mode"], c["source"], c["real_weather"]) == ("live-seed", "live", True),
          str((c["mode"], c["source"])))
    # live aircraft follow their real path until instructed
    cfg = cfg_for(airspace="airspaces/central_coast.json", mode="live-seed", fill_with_sim=False)
    sim, _ = build(cfg)
    lat0, lon0 = sim.airspace.center

    class FakeFeed:
        name, status, last_ok = "test", "ok", _t.time()

        def __init__(self):
            self.t, self.p = 0, {"abc": dict(lat=lat0 + 5 / 60, lon=lon0 - 20 / 60 / math.cos(math.radians(lat0)),
                                             alt=9000, gs=240, trk=90)}

        def stop(self):
            pass

        def snapshot(self, max_age=60):
            return [dict(hex=h, lat=v["lat"], lon=v["lon"], alt=v["alt"], gs=v["gs"], track=v["trk"], callsign="TST1",
                         type="B738", ground=False, vr=0, t=self.t) for h, v in self.p.items()]
    f = FakeFeed()
    sim.feed = f

    def step(n):
        for _ in range(n):
            f.t += 1
            v = f.p["abc"]
            v["lon"] += v["gs"] / 3600 / 60 / math.cos(math.radians(v["lat"]))
            sim.update(1.0)
    step(30)
    a = sim.seeded.get("abc")
    x, y = sim.airspace.proj.to_xy(f.p["abc"]["lat"], f.p["abc"]["lon"])
    check("live aircraft follows its real path", a is not None and a.follow_real and math.hypot(a.x - x, a.y - y) < 0.5,
          "" if a is None else f"{math.hypot(a.x - x, a.y - y):.2f} NM from real")
    if a is not None:
        sim.command(f"{a.callsign} ACC")
        sim.command(f"{a.callsign} H180")
        step(40)
        x, y = sim.airspace.proj.to_xy(f.p["abc"]["lat"], f.p["abc"]["lon"])
        check("instruction takes it over", not a.follow_real and math.hypot(a.x - x, a.y - y) > 1.0,
              f"{math.hypot(a.x - x, a.y - y):.1f} NM from real")
    # menus and the Commands panel draw
    try:
        pygame.display.set_mode((1600, 960))
        scr = pygame.display.get_surface()
        mcfg = load_config()
        mcfg["airspace"] = "airspaces/central_coast.json"
        hooks = {"save": lambda c: None, "faa_update": None, "chart_update": None}
        for title, rows in menus.settings_tabs(mcfg, hooks):
            form = menus.Form(mcfg, rows)
            form.draw(scr, 300, 130, 820)
            if any(r.kind == "choice" for r in rows):
                form.activate(next(i for i, r in enumerate(rows) if r.kind == "choice"))
                form.draw_list(scr)
        check("Settings tabs draw", True, f"{len(menus.settings_tabs(mcfg, hooks))} tabs")
        from tracon.ui import UI
        cfg = cfg_for(airspace="airspaces/central_coast.json", level=3, seed=5)
        sim, _ = build(cfg)
        ui = UI(sim, cfg, None)
        ai = AIController(sim)
        for _ in range(900):
            ai.tick(0.5)
            sim.update(0.5)
        own = [x for x in sim.aircraft if x.state == "OWNED"]
        sim.selected = own[0] if own else None
        ui.tab = "commands"
        ui.draw()
        secs = ui.command_sections()
        check("Commands panel", bool(secs) and (sim.selected is None or secs[0][2]), f"{len(secs)} sections")
        ui.toggle_popout()
        ui.draw()
        opened = ui.popout is not None
        ui.close_popout()
        check("Commands pop-out window opens and closes", opened and ui.popout is None, "")
    except Exception:  # noqa: BLE001
        traceback.print_exc()
        check("menus / Commands panel", False, "crashed")


def test_v15_chart():
    print("6. v1.5 chart backdrop")
    import json
    import pygame
    from tracon import charts
    from tracon.ui import UI, ZOOM_MIN
    try:
        charts.CACHE = tempfile.mkdtemp()
        cfg = cfg_for(airspace="central_coast", chart_backdrop=True, chart_edge="join")   # no fade: test coverage
        sim, _ = build(cfg)
        rad = sim.airspace.radius
        mark = (12.0, -7.0)                       # a spot away from airports and range rings
        layers = []
        for n, (mult, px) in enumerate(charts.LAYERS):
            half = rad * mult
            img = pygame.Surface((px // 4, px // 4), pygame.SRCALPHA, 32)
            img.fill((40, 200, 40, 255))
            k = img.get_width() / (2 * half)       # image px per NM
            size = max(3, int(k))                  # a 1 NM red square
            img.fill((255, 0, 0, 255), (int((mark[0] + half) * k) - size // 2, int((half - mark[1]) * k) - size // 2, size, size))
            path = os.path.join(charts.CACHE, f"t_L{n}.png")
            pygame.image.save(img, path)
            layers.append({"png": path, "half_nm": half})
        name = charts.backdrop_name(sim.airspace.center)
        with open(os.path.join(charts.CACHE, name + ".json"), "w") as f:
            json.dump({"format": charts.FORMAT, "png": layers[0]["png"], "half_nm": layers[0]["half_nm"],
                       "layers": layers, "center": list(sim.airspace.center), "joined": True}, f)
        m = charts.load_backdrop(sim.airspace.center)
        check("new backdrop is not stale", m is not None and not charts.backdrop_stale(m, rad, True), "")
        old = dict(m, format=1, layers=None)
        check("v1.4 backdrop is rebuilt", charts.backdrop_stale(old, rad), "")
        for size in ((1600, 960), (2560, 1080)):
            pygame.display.set_mode(size)
            ui = UI(sim, cfg, None)
            for k in ui.layers:
                ui.layers[k] = k == "chart"
            ui.zoom, ui.pan = ZOOM_MIN, [0.0, 0.0]
            ui.draw()
            r = ui.scope_rect()
            corners = [ui.screen.get_at(p) for p in ((r.left + 3, r.top + 3), (r.right - 4, r.top + 3),
                                                       (r.left + 3, r.bottom - 4), (r.right - 4, r.bottom - 4))]
            check(f"chart fills scope corners at full zoom-out {size[0]}x{size[1]}",
                  all(c.g > c.r and c.g > c.b and c.g > 20 for c in corners), str([tuple(c)[:3] for c in corners]))
        for z in (ZOOM_MIN, 1.6, 4.0):
            ui.zoom = z
            ui.draw()
            x, y = ui.to_px(*mark)
            c = ui.screen.get_at((x, y))
            check(f"chart lined up at zoom {z}", c.r > c.g and c.r > 20, f"{tuple(c)[:3]} at {x},{y}")
    except Exception:  # noqa: BLE001
        traceback.print_exc()
        check("chart backdrop", False, "crashed")


def test_v15_voice():
    print("7. v1.5 voice commands")
    import time as _t
    import pygame
    from tracon import voice, commands
    from tracon.ui import UI
    try:
        cfg = cfg_for(airspace="central_coast", voice_commands=True, voice_send="send")
        sim, _ = build(cfg)
        for _ in range(3000):
            sim.update(1.0)
            live = [a for a in sim.aircraft if a.state != "DONE" and not a.live]
            if len(live) >= 2 and any(x.state == "INCOMING" for x in live):
                break
        a = next(x for x in live if x.state == "INCOMING")      # an airborne handoff
        cs = a.callsign
        say = " ".join(voice.callsign_phrases(cs)[0])
        sim.selected = a
        for spoken, want in ((f"{say} turn left heading two seven zero", f"{cs} L270"),
                             (f"{say}, turn right heading zero niner zero", f"{cs} R090"),
                             ("descend and maintain four thousand", "D40"),
                             ("climb and maintain eleven thousand five hundred", "C115"),
                             ("reduce speed to one eight zero", "S180"),
                             ("maintain two one zero knots", "S210"),
                             ("proceed direct golf victor oscar", "DCT GVO"),
                             ("cleared i l s runway three zero approach", "ILS 30"),
                             ("radar contact", "ACC"), ("contact tower", "HO"), ("go around", "GA"),
                             (f"{say} turn left heading two four zero descend and maintain five thousand",
                              f"{cs} L240 D50")):
            got, _ = voice.translate(sim, spoken)
            check(f"voice: {spoken[:48]}", got == want, got)
        # real mishearings from the speech test (espeak-ng voice -> Vosk)
        cs_say = voice.callsign_phrases(cs)[0]
        name = [w for w in cs_say if w not in voice.NUMBER_WORDS]
        same_airline = [x for x in live if voice.callsign_phrases(x.callsign)[0][:len(name)] == name]
        if len(same_airline) == 1:
            got, _ = voice.translate(sim, " ".join(name) + " six zero sixteen right heading one two zero")
            check("airline name alone is enough when it's the only one", got == f"{cs} R120", got)
        got, _ = voice.translate(sim, "cleared niner left runway three zero approach")
        check("misheard approach type still clears runway 30", got == "APP 30", got)
        check("rare number words left out", "sixteen" not in voice.base_vocabulary(), "")
        bad = []
        for x in live:
            for ph in voice.callsign_phrases(x.callsign):
                got, _ = voice.translate(sim, " ".join(ph) + " expedite")
                if got != x.callsign + " X":
                    bad.append((ph, got))
        check("every way of saying each callsign finds it", not bad, str(bad[:2]))
        vocab = voice.vocabulary(sim)
        check("recogniser word list", "heading" in vocab and all(w == w.lower() for w in vocab), f"{len(vocab)} words")

        class FakeListener:                      # stands in for the microphone + Vosk
            model, status, message, level = object(), "ready", "", 0.4

            def __init__(self, text):
                self.text, self._r, self.started, self.cancelled = text, None, 0, 0

            def prepare(self):
                pass

            def start(self):
                self.started += 1
                self.status = "recording"
                return True

            def cancel(self):
                self.cancelled += 1
                self.status = "ready"

            def stop(self, vocab):
                self._r, self.status = self.text, "ready"

            def result(self):
                r, self._r = self._r, None
                return r
        pygame.display.set_mode((1600, 960))
        ui = UI(sim, cfg, None)
        ui.listener = FakeListener(f"{say} turn right heading one two zero")
        ui.text = ""
        # quick tap types V
        ui.handle(pygame.event.Event(pygame.KEYDOWN, key=pygame.K_v, mod=0))
        ui.handle(pygame.event.Event(pygame.TEXTINPUT, text="v"))
        ui.handle(pygame.event.Event(pygame.KEYUP, key=pygame.K_v, mod=0))
        check("tap V types V", ui.text == "V" and ui.listener.cancelled == 1, repr(ui.text))
        ui.text = ""
        sim.command(f"{cs} ACC")                  # take the handoff first, as a player would
        # hold V, speak, release
        ui.handle(pygame.event.Event(pygame.KEYDOWN, key=pygame.K_v, mod=0))
        ui.handle(pygame.event.Event(pygame.TEXTINPUT, text="v"))
        ui.draw()
        rec = ui.voice_line()
        ui._ptt_t0 -= 1.0
        ui.handle(pygame.event.Event(pygame.KEYUP, key=pygame.K_v, mod=0))
        ui.draw()
        check("hold V shows Listening", rec is not None and rec[0] == "rec", str(rec))
        check("spoken command is sent", ui.text == "" and a.tgt_hdg == 120 and ui.history[-1] == f"{cs} R120",
              f"hdg {a.tgt_hdg}, history {ui.history[-1:]}")
        check("voice note shows what was heard", ui.voice_line() and ui.voice_line()[0] == "ok", str(ui.voice_line()))
        # wait-for-Enter mode puts it in the box instead
        cfg["voice_send"] = "enter"
        ui.listener.text = "descend and maintain three thousand"
        ui.handle(pygame.event.Event(pygame.KEYDOWN, key=pygame.K_v, mod=0))
        ui._ptt_t0 -= 1.0
        ui.handle(pygame.event.Event(pygame.KEYUP, key=pygame.K_v, mod=0))
        ui.draw()
        check("wait-for-Enter leaves it in the box", ui.text == "D30", repr(ui.text))
        # nonsense is not sent
        cfg["voice_send"] = "send"
        ui.text = ""
        ui.listener.text = "good morning everybody"
        ui.handle(pygame.event.Event(pygame.KEYDOWN, key=pygame.K_v, mod=0))
        ui._ptt_t0 -= 1.0
        ui.handle(pygame.event.Event(pygame.KEYUP, key=pygame.K_v, mod=0))
        ui.draw()
        check("no command heard -> nothing sent", ui.text == "" and ui.voice_line()[0] == "warn", str(ui.voice_line()))
        # Esc while holding V drops the recording
        ui.handle(pygame.event.Event(pygame.KEYDOWN, key=pygame.K_v, mod=0))
        ui.handle(pygame.event.Event(pygame.KEYDOWN, key=pygame.K_ESCAPE, mod=0))
        check("Esc cancels a recording", ui._ptt_t0 is None, "")
        del commands, _t
    except Exception:  # noqa: BLE001
        traceback.print_exc()
        check("voice commands", False, "crashed")


def test_v15_screens():
    print("8. v1.5 screen sizes and touch")
    import pygame
    from tracon import display
    from tracon.ui import UI
    try:
        check("1600x960 fits a 125% laptop (1536x864)", display.fit_size((1600, 960), (1536, 864)) == (1520, 768), "")
        check("'fit' fills a 1920x1080 screen", display.fit_size(display.wanted({"window": "fit"}), (1920, 1080))
              == (1904, 984), "")
        check("a small window is left alone", display.fit_size((1280, 720), (1920, 1080)) == (1280, 720), "")
        cfg = cfg_for(airspace="central_coast")
        sim, _ = build(cfg)
        for size in ((1024, 768), (1280, 720), (1920, 1080), (800, 1232)):
            pygame.display.set_mode(size)
            ui = UI(sim, cfg, None)
            ui.draw()
            sr, pr = ui.scope_rect(), ui.panel_rect()
            ok = ui.screen.get_size() == size and not sr.colliderect(pr) and pr.right <= size[0] \
                and pr.bottom <= size[1] and sr.w >= 300 and sr.h >= 300
            check(f"game screen uses the whole {size[0]}x{size[1]} window", ok,
                  f"scope {tuple(sr)} panel {tuple(pr)} portrait={ui.portrait()}")
        r = ui.scope_rect()
        w, h = ui.screen.get_size()
        before = ui.to_nm(r.centerx, r.centery)
        for _ in range(5):
            ui.handle(pygame.event.Event(pygame.MULTIGESTURE, touch_id=0, x=r.centerx / w, y=r.centery / h,
                                         rotated=0.0, pinched=0.05, num_fingers=2))
        after = ui.to_nm(r.centerx, r.centery)
        check("pinch zooms around the fingers", ui.zoom > 1.5 and abs(before[0] - after[0]) < 0.01, f"{ui.zoom:.2f}")
    except Exception:  # noqa: BLE001
        traceback.print_exc()
        check("screen sizes", False, "crashed")


def test_v151():
    print("9. v1.5.1 chart edges and touch keyboard")
    import pygame
    from tracon import charts, osk
    from tracon.ui import UI
    try:
        ring = charts.neatline("Los Angeles")
        lats = [p[0] for p in ring]
        lons = [p[1] for p in ring]
        check("Los Angeles map body from the FAA corner table", 32.0 < min(lats) < 32.05 and 36.0 < max(lats) < 36.1
              and -122.0 < min(lons) < -121.95 and -114.6 < max(lons) < -114.5,
              f"{min(lats):.3f}-{max(lats):.3f}N {min(lons):.3f}-{max(lons):.3f}")
        check("charts named from their file", charts._name_from_path("x/Los_Angeles_20261029.zip") == "Los Angeles"
              and charts._name_from_path("San Francisco.tif") == "San Francisco", "")
        near = charts.charts_around((34.9, -120.46), 55 * 3.2, "Los Angeles")
        check("neighbours of Santa Maria", near[0] == "Los Angeles" and "San Francisco" in near, str(near))
        m = {"format": charts.FORMAT, "png": __file__, "half_nm": 200, "layers": [{"png": __file__, "half_nm": 200}],
             "joined": False}
        check("changing to 'join' rebuilds the chart", charts.backdrop_stale(m, 55, True)
              and not charts.backdrop_stale(m, 55, False), "")
        check("v1.5.0 charts (margin not trimmed) rebuild", charts.backdrop_stale(dict(m, format=2), 55), "")
        # fade: alpha is full inside the airspace and gone well outside it
        cfg = cfg_for(airspace="central_coast")
        sim, _ = build(cfg)
        pygame.display.set_mode((1280, 800))
        ui = UI(sim, cfg, None)
        rad = sim.airspace.radius
        img = pygame.Surface((400, 400), pygame.SRCALPHA, 32)
        img.fill((50, 150, 50, 255))
        ui._fade_edges(img, rad * 3.2)
        k = 400 / (2 * rad * 3.2)
        at = lambda nm: img.get_at((int(200 + nm * k), 200)).a  # noqa: E731
        try:
            import numpy  # noqa: F401
            has_np = True
        except ImportError:
            has_np = False
        check("chart fades just past the airspace ring", not has_np or at(0) == 255 and at(rad) == 255 and at(rad * 1.6) == 0
              and 0 < at(rad * 1.3) < 255, f"{at(0)} {at(rad)} {at(rad * 1.3)} {at(rad * 1.6)}")
        # touch keyboard (Windows only; a stand-in here)
        calls = []
        real = (osk.supported, osk.show, osk.hide)
        osk.supported = lambda: True
        osk.show = lambda done=None: (calls.append("show"), done and done(True, ""))
        osk.hide = lambda done=None: calls.append("hide")
        try:
            ui.draw()
            f = ui.cmd_field
            ui.handle(pygame.event.Event(pygame.MOUSEBUTTONDOWN, button=1, pos=(f.x + 50, f.centery), touch=True))
            check("finger on the command box opens the touch keyboard", calls == ["show"] and ui.osk_open, str(calls))
            ui.handle(pygame.event.Event(pygame.MOUSEBUTTONDOWN, button=1, pos=(f.x + 50, f.centery), touch=False))
            check("a mouse click doesn't", calls == ["show"], str(calls))
            ui.draw()
            kb = [r for r, cb in ui.buttons if getattr(cb, "__name__", "") == "toggle_keyboard"]
            ui.handle(pygame.event.Event(pygame.MOUSEBUTTONDOWN, button=1, pos=kb[0].center, touch=False))
            check("keyboard button closes it", calls == ["show", "hide"] and not ui.osk_open, str(calls))
        finally:
            osk.supported, osk.show, osk.hide = real
        check("no touch keyboard calls off Windows", osk.is_open() is None or os.name == "nt", "")
    except Exception:  # noqa: BLE001
        traceback.print_exc()
        check("chart edges / touch keyboard", False, "crashed")


if __name__ == "__main__":
    test_sectors()
    test_lessons()
    test_screens()
    test_sector_builder()
    test_v14()
    test_v15_chart()
    test_v15_voice()
    test_v15_screens()
    test_v151()
    print()
    if FAILS:
        print(f"{len(FAILS)} FAILED: {', '.join(FAILS)}")
        sys.exit(1)
    print("ALL TESTS PASSED")
