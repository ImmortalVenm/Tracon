"""Full-screen menus: airport picker, setup options, lessons list."""
import json
import os

import pygame

from . import paths
from . import style as S

GREEN, DIM, BG, HI, WARN = S.TEXT, S.MUTED, S.BG, S.ACCENT, S.WARN
ROW_HI, FIELD = (22, 33, 46), S.FIELD

PRESETS = [
    ("central_coast.json", "CENTRAL COAST", "Santa Maria, San Luis Obispo, Santa Barbara  (home sector)"),
    ("los_angeles.json", "LOS ANGELES", "LAX, Burbank, Long Beach, Van Nuys, John Wayne  (original TRACON sector)"),
    ("san_francisco.json", "SAN FRANCISCO", "SFO, Oakland, San Jose  (original sector)"),
    ("chicago.json", "CHICAGO", "O'Hare, Midway  (original sector)"),
    ("miami.json", "MIAMI", "Miami, Fort Lauderdale, Opa-locka  (original sector)"),
    ("boston.json", "BOSTON", "Logan and surrounding fields  (original sector)"),
    ("seattle.json", "SEATTLE", "Sea-Tac, Boeing Field, Paine  (original sector)"),
]

SETUP_ROWS = [
    ("rules", "RULES", ["classic", "relaxed"],
     "CLASSIC = the 1990 manual's handoffs and scoring.  RELAXED = gentler v1.1 rules"),
    ("traffic_count", "AIRCRAFT", [6, 8, 10, 12, 15, 18, 22, 26, 30, 36, 45, 60, 80, 99],
     "how many aircraft in the session (Classic rules)"),
    ("traffic_minutes", "OVER (MINUTES)", [15, 20, 30, 45, 60, 90, 99], "the time they arrive over"),
    ("weather", "WEATHER", ["clear", "minimums", "turbulent", "stormy"],
     "minimums: missed approaches · turbulent: bumps · stormy: moving storm cells"),
    ("pilots", "PILOTS", ["perfect", "average", "lousy"], "average/lousy pilots miss calls, read back wrong, drift"),
    ("emergencies", "EMERGENCIES", ["none", "maybe", "nightmare"], "fuel, engine, fire, closed runways"),
    ("equipment", "EQUIPMENT", ["perfect", "unreliable", "off"], "unreliable: data blocks drop out · off: blobs only"),
    ("real_weather", "REAL WIND (METAR)", [True, False], "live airport winds choose the runways"),
    ("wind_dir", "WIND FROM (if not real)", list(range(0, 360, 30)), "degrees"),
    ("wind_spd", "WIND SPEED", [0, 5, 10, 15, 20, 25, 30], "knots (aloft it's 1.5x)"),
]


def _fonts():
    return S.font(32, 700), S.font(16, 400, mono=True), S.font(13)


def _title(scr, big, sm, title, sub):
    w = scr.get_width()
    s = big.render(title, True, GREEN)
    r = s.get_rect(midtop=(w // 2 + 20, 38))
    S.logo(scr, (r.x - 26, r.centery), 15)
    scr.blit(s, r)
    s = sm.render(sub, True, DIM)
    scr.blit(s, s.get_rect(midtop=(w // 2, 92)))


def _user_airspaces():
    out = []
    preset_files = {p[0] for p in PRESETS}
    for fn in paths.list_airspaces():
        if fn in preset_files:
            continue
        p = paths.resolve_airspace(fn)
        try:
            with open(p, "r", encoding="utf-8") as f:
                d = json.load(f)
            name = d.get("name", fn)
        except (OSError, json.JSONDecodeError):
            continue
        out.append((fn, name[:30], "FAA data (fixes, airways, procedures)" if fn.endswith("_faa.json") else "your airport"))
    return out


def airport_picker(cfg):
    """Returns True if an airspace was chosen (cfg['airspace'] updated), False to go back."""
    from . import sectors
    scr = pygame.display.get_surface()
    clock = pygame.time.Clock()
    big, f, sm = _fonts()
    query = ""
    sel = 0
    msg = ""
    while True:
        rows = [("file", p[0], p[1], p[2]) for p in PRESETS] + [("file", *u) for u in _user_airspaces()]
        results = sectors.search(query, 8) if len(query) >= 2 else []
        rows += [("build", a["id"], f"{a['id']}  {a['name'][:26]}", a.get("city", "")) for a in results]
        sel = max(0, min(sel, len(rows) - 1))
        for ev in pygame.event.get():
            if ev.type == pygame.QUIT:
                return False
            if ev.type == pygame.TEXTINPUT and (ev.text.isalnum() or ev.text in " -"):
                query = (query + ev.text.upper())[:24]
                sel = len(PRESETS) + len(_user_airspaces())        # jump to the search results
            if ev.type == pygame.KEYDOWN:
                if ev.key == pygame.K_ESCAPE:
                    return False
                if ev.key == pygame.K_BACKSPACE:
                    query = query[:-1]
                elif ev.key == pygame.K_UP:
                    sel -= 1
                elif ev.key == pygame.K_DOWN:
                    sel += 1
                elif ev.key in (pygame.K_RETURN, pygame.K_KP_ENTER) and rows:
                    kind, key, label, note = rows[sel]
                    if kind == "file":
                        cfg["airspace"] = os.path.join("airspaces", key)
                        return True
                    try:
                        out = sectors.save_sector(key)
                        cfg["airspace"] = os.path.join("airspaces", os.path.basename(out))
                        return True
                    except Exception as e:  # noqa: BLE001
                        msg = f"Could not build {key}: {e}"
        scr.fill(BG)
        w, h = scr.get_size()
        _title(scr, big, sm, "CHOOSE YOUR AIRPORT", "UP/DOWN + ENTER to pick  ·  type any US airport code or name to search  ·  ESC back")
        x = max(40, w // 2 - 470)
        y = 130
        box = pygame.Rect(x, y, 940, 34)
        S.rrect(scr, box, FIELD, S.ACCENT, 9)
        scr.blit(f.render(f"SEARCH: {query}_", True, HI), (x + 10, y + 5))
        y += 50
        current = os.path.basename(cfg.get("airspace", ""))
        section = None
        for i, (kind, key, label, note) in enumerate(rows):
            sec = "SECTORS" if i < len(PRESETS) else ("YOUR AIRSPACES" if kind == "file" else "SEARCH RESULTS - ENTER builds a sector around it")
            if sec != section:
                section = sec
                scr.blit(sm.render(sec, True, DIM), (x, y + 6))
                y += 26
            if y > h - 60:
                break
            col = HI if i == sel else GREEN
            if i == sel:
                S.rrect(scr, pygame.Rect(x - 8, y - 3, 954, 30), ROW_HI, S.ACCENT, 7)
            mark = "*" if kind == "file" and key == current else " "
            scr.blit(f.render(f"{mark} {label:<30}", True, col), (x, y))
            scr.blit(sm.render(note[:58], True, DIM), (x + 430, y + 4))
            y += 30
        if msg:
            scr.blit(sm.render(msg[:110], True, WARN), (x, h - 40))
        pygame.display.flip()
        clock.tick(30)


def setup_screen(cfg):
    scr = pygame.display.get_surface()
    clock = pygame.time.Clock()
    big, f, sm = _fonts()
    sel = 0
    fw = cfg.get("fallback_wind") or [300, 10]
    vals = dict(cfg)
    if vals.get("traffic_count") is None:                 # automatic: the level's number
        from .sim import LEVELS
        vals["traffic_count"] = LEVELS.get(int(cfg.get("level", 2)), LEVELS[2])[2]
    if vals.get("traffic_minutes") is None:
        vals["traffic_minutes"] = 30
    vals["wind_dir"], vals["wind_spd"] = int(fw[0] or 0) // 30 * 30, int(fw[1] or 0) // 5 * 5
    while True:
        for ev in pygame.event.get():
            if ev.type == pygame.QUIT:
                return
            if ev.type == pygame.KEYDOWN:
                if ev.key in (pygame.K_ESCAPE, pygame.K_RETURN, pygame.K_KP_ENTER):
                    for key, _, _, _ in SETUP_ROWS:
                        if key not in ("wind_dir", "wind_spd"):
                            cfg[key] = vals[key]
                    cfg["fallback_wind"] = [vals["wind_dir"], vals["wind_spd"]]
                    return
                if ev.key == pygame.K_UP:
                    sel = (sel - 1) % len(SETUP_ROWS)
                elif ev.key == pygame.K_DOWN:
                    sel = (sel + 1) % len(SETUP_ROWS)
                elif ev.key in (pygame.K_LEFT, pygame.K_RIGHT):
                    key, _, opts, _ = SETUP_ROWS[sel]
                    cur = vals.get(key, opts[0])
                    i = opts.index(cur) if cur in opts else 0
                    vals[key] = opts[(i + (1 if ev.key == pygame.K_RIGHT else -1)) % len(opts)]
        scr.fill(BG)
        w, h = scr.get_size()
        _title(scr, big, sm, "SESSION SETUP", "UP/DOWN choose  ·  LEFT/RIGHT change  ·  ENTER or ESC done")
        x = max(40, w // 2 - 470)
        y = 150
        for i, (key, label, opts, note) in enumerate(SETUP_ROWS):
            v = vals.get(key, opts[0])
            vs = ("ON" if v else "OFF") if isinstance(v, bool) else str(v).upper()
            col = HI if i == sel else GREEN
            if i == sel:
                S.rrect(scr, pygame.Rect(x - 8, y - 5, 954, 34), ROW_HI, S.ACCENT, 7)
            scr.blit(f.render(f"{label:<24} < {vs:^10} >", True, col), (x, y))
            scr.blit(sm.render(note, True, DIM), (x + 470, y + 4))
            y += 40
        pygame.display.flip()
        clock.tick(30)


def lessons_menu():
    """Returns a lesson index (0-5), 'demo', or None."""
    from .lessons import LESSONS
    scr = pygame.display.get_surface()
    clock = pygame.time.Clock()
    big, f, sm = _fonts()
    blurbs = ["select, accept a handoff, heading, altitude, speed",
              "descend to the FAF altitude, 30 deg intercept, APP to the tower",
              "release from the tower, climb, direct the exit fix, hand off to Center",
              "two converging arrivals: 3 NM or 1,000 ft",
              "overflights leave at their original altitude; pilot requests",
              "a fuel emergency: get it on the ground"]
    while True:
        for ev in pygame.event.get():
            if ev.type == pygame.QUIT:
                return None
            if ev.type == pygame.KEYDOWN:
                if ev.key == pygame.K_ESCAPE:
                    return None
                if pygame.K_1 <= ev.key <= pygame.K_6:
                    return ev.key - pygame.K_1
                if ev.key in (pygame.K_d, pygame.K_7):
                    return "demo"
        scr.fill(BG)
        w, h = scr.get_size()
        _title(scr, big, sm, "LESSONS", "press a number  ·  ESC back")
        x = max(40, w // 2 - 470)
        y = 150
        for i, cls in enumerate(LESSONS):
            scr.blit(f.render(f"{i + 1}  {cls.title:<34}", True, GREEN), (x, y))
            scr.blit(sm.render(blurbs[i], True, DIM), (x + 470, y + 4))
            y += 44
        y += 16
        scr.blit(f.render("D  DEMO - watch the computer work a shift", True, GREEN), (x, y))
        pygame.display.flip()
        clock.tick(30)
