"""TRACON 2026 test suite - no window needed.   python tests/run_all.py

1. every built-in sector loads and the computer controller works a Classic shift
2. all six lessons can be completed by a scripted student
3. every screen draws (hidden display)
4. a sector can be built around any US airport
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


if __name__ == "__main__":
    test_sectors()
    test_lessons()
    test_screens()
    test_sector_builder()
    print()
    if FAILS:
        print(f"{len(FAILS)} FAILED: {', '.join(FAILS)}")
        sys.exit(1)
    print("ALL TESTS PASSED")
