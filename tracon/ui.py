"""pygame front end: radar scope, flight strips, message log, command line."""
import math
import time
from datetime import datetime, timezone

import pygame

from .aircraft import INCOMING, OWNED, HANDED, WAITING
from .geo import bearing, move

PANEL_W = 420
BLOCK_W, BLOCK_H = 96, 42
# Data-block positions by numeric-keypad direction (7 8 9 / 4 5 6 / 1 2 3), like a real STARS scope.
KEYPAD = {9: (16, -38), 6: (20, -21), 3: (16, 10), 8: (-48, -62), 2: (-48, 18),
          7: (-112, -38), 4: (-116, -21), 1: (-112, 10)}
AUTO_ORDER = (9, 3, 7, 1, 6, 4, 8, 2)
CMD_H = 64

THEMES = {
    "classic": dict(bg=(0, 8, 0), ring=(0, 55, 20), map=(0, 110, 40), coast=(0, 70, 30),
                    rwy=(120, 255, 140), text=(90, 255, 120), dim=(0, 150, 60), own=(120, 255, 140),
                    handed=(0, 140, 60), incoming=(220, 255, 220), live=(255, 176, 0),
                    warn=(255, 255, 0), alarm=(255, 60, 40), panel=(0, 18, 6), sweep=(0, 255, 90),
                    sel=(255, 255, 255), cmd=(0, 30, 10)),
    "modern": dict(bg=(6, 10, 18), ring=(30, 40, 55), map=(90, 110, 140), coast=(50, 65, 85),
                   rwy=(220, 230, 240), text=(220, 230, 240), dim=(120, 135, 160), own=(255, 255, 255),
                   handed=(120, 160, 200), incoming=(0, 220, 255), live=(255, 176, 0),
                   warn=(255, 220, 0), alarm=(255, 70, 70), panel=(14, 20, 32), sweep=(0, 0, 0),
                   sel=(0, 255, 140), cmd=(20, 28, 44)),
}
LOGCOL = {"green": "text", "yellow": "warn", "red": "alarm", "cyan": "incoming", "white": "own", "grey": "dim",
          "amber": "live"}

HELP = """COMMANDS  (type, then ENTER - callsign optional if an aircraft is selected)
  H270 / L270 / R270   heading (shortest / turn left / turn right)
  A50  C50  D50        altitude in hundreds of feet (5,000)
  S210                 speed in knots
  DCT RZS              direct to a fix, gate or airport      HOLD GVO   hold at fix
  APP 30  |  ILS 30    cleared approach rwy 30 at destination
  APP SBA 25           approach to another airport           APP        active runway
  ILS 30 / RNAV 30     a specific approach    RTE  resume route   DVIA / CVIA  descend/climb via
  DCT <fix> APP 30     "proceed direct X, cleared approach" - flies the published approach from X
  X  expedite    GA  go around    HO  hand off    ACC accept handoff / REL release a departure
  DB1-DB9   move the data block (keypad layout: 7 8 9 / 4 5 6 / 1 2 3),  DB5 = auto
  Combine: AAL123 ACC H250 D60 S210

MOUSE   left-click target/strip = select   right-click target = accept handoff
        drag a data block = move it (busy traffic)   F10 = put all blocks back to auto
        CTRL+click map = vector selected aircraft toward that point
        SHIFT+click fix = direct to that fix     wheel = zoom    right-drag = pan
KEYS    TAB next aircraft   UP/DOWN command history   ESC clear
        F1 help  F2 classic/modern scope  F3 live overlay  F4 map detail  F9 chart  F5 pause
        F6/F7 slower/faster  F8 sound  HOME reset view  F11 fullscreen  F12 menu

RULES   Keep 3 NM or 1000 FT between aircraft (2.5 NM on the same final).
  CLASSIC (the 1990 manual): ARRIVALS - descend to the final approach fix altitude (SMX30F 019 on the
        scope), turn within 30 deg of the final course, then APP: that hands it to the tower.
        Off by >200 ft or >30 deg = missed approach.  DEPARTURES wait until you release them (ENTER).
        HAND OFF to Center within 5 NM of the exit fix, at the strip's altitude/speed (e.g. COAST 120/280).
        Every command costs 10, every minute of delay 20, each sweep in conflict 1,000.
  RELAXED: APP to clear the approach, HO to the tower once established (LOC).        F1 to close"""


class UI:
    def __init__(self, sim, cfg, audio):
        self.sim = sim
        self.cfg = cfg
        self.audio = audio
        flags = pygame.RESIZABLE
        self.screen = pygame.display.set_mode(tuple(cfg.get("window", [1600, 960])), flags)
        from . import __version__
        pygame.display.set_caption(f"TRACON 2026 v{__version__} - " + sim.airspace.name)
        self.theme_name = cfg.get("display", "classic")
        self.t = THEMES[self.theme_name]
        self.font_cache = {}
        self.text = ""
        self.history, self.hist_i = [], 0
        self.speed = 1
        self.paused = False
        self.show_help = False
        self.sound = True
        self.zoom = 1.0
        self.pan = [0.0, 0.0]
        self.drag = None
        self.block_drag = None            # (aircraft, mouse_start, offset_start, moved)
        self.block_rects = []
        self.sweep = 0.0
        self.last_sweep = 0.0
        self.strip_rects = []
        self.fullscreen = False
        self.detail = int(cfg.get("map_detail", 1))     # 0 basic, 1 +airways/airspace, 2 +all fixes
        self.chart = None                                  # optional FAA sectional backdrop (F9)
        self.chart_on = bool(cfg.get("chart_backdrop", False))
        self._chart_cache = (None, None)
        try:
            from .charts import load_backdrop
            m = load_backdrop(sim.airspace.center)
            if m:
                self.chart = (pygame.image.load(m["png"]).convert(), float(m["half_nm"]))
        except Exception:  # noqa: BLE001 - backdrop is optional
            self.chart = None
        pygame.key.start_text_input()
        pygame.key.set_repeat(350, 35)

    # ----------------------------------------------------------------- utils
    def font(self, size, bold=False):
        k = (size, bold)
        if k not in self.font_cache:
            name = pygame.font.match_font("consolas,dejavusansmono,liberationmono,couriernew,monospace")
            f = pygame.font.Font(name, size) if name else pygame.font.Font(None, size + 4)
            f.set_bold(bold)
            self.font_cache[k] = f
        return self.font_cache[k]

    def blit(self, txt, pos, col, size=15, bold=False, anchor="topleft"):
        s = self.font(size, bold).render(txt, True, col)
        r = s.get_rect(**{anchor: pos})
        self.screen.blit(s, r)
        return r

    def scope_rect(self):
        w, h = self.screen.get_size()
        return pygame.Rect(0, 0, max(200, w - PANEL_W), max(200, h - CMD_H))

    def scale(self):
        r = self.scope_rect()
        return min(r.w, r.h) / (2.2 * self.sim.airspace.radius) * self.zoom

    def to_px(self, x, y):
        r = self.scope_rect()
        s = self.scale()
        return (int(r.centerx + (x - self.pan[0]) * s), int(r.centery - (y - self.pan[1]) * s))

    def to_nm(self, px, py):
        r = self.scope_rect()
        s = self.scale()
        return ((px - r.centerx) / s + self.pan[0], -(py - r.centery) / s + self.pan[1])

    # ----------------------------------------------------------------- events
    def handle(self, ev):
        sim = self.sim
        if ev.type == pygame.TEXTINPUT:
            if ev.text.isprintable():
                self.text += ev.text.upper()
        elif ev.type == pygame.KEYDOWN:
            k = ev.key
            if k in (pygame.K_RETURN, pygame.K_KP_ENTER):
                t = self.text.strip()
                if t:
                    sim.command(t)
                    self.history.append(t)
                    self.hist_i = len(self.history)
                elif sim.selected and sim.selected.state in (INCOMING, WAITING):
                    sim.command(f"{sim.selected.callsign} ACC")
                self.text = ""
            elif k == pygame.K_BACKSPACE:
                self.text = self.text[:-1]
            elif k == pygame.K_ESCAPE:
                if self.show_help:
                    self.show_help = False
                elif self.text:
                    self.text = ""
                else:
                    sim.selected = None
            elif k == pygame.K_UP and self.history:
                self.hist_i = max(0, self.hist_i - 1)
                self.text = self.history[self.hist_i]
            elif k == pygame.K_DOWN and self.history:
                self.hist_i = min(len(self.history), self.hist_i + 1)
                self.text = self.history[self.hist_i] if self.hist_i < len(self.history) else ""
            elif k == pygame.K_TAB:
                self.cycle()
            elif k == pygame.K_F1:
                self.show_help = not self.show_help
            elif k == pygame.K_F2:
                self.theme_name = "modern" if self.theme_name == "classic" else "classic"
                self.t = THEMES[self.theme_name]
            elif k == pygame.K_F3:
                sim.show_live_overlay = not sim.show_live_overlay
                if not sim.show_live_overlay:
                    for a in sim.aircraft:
                        if a.live and sim.mode != "live-watch":
                            a.state = "DONE"
                sim.say(f"live overlay {'ON' if sim.show_live_overlay else 'OFF'}", "cyan")
            elif k == pygame.K_F4:
                self.detail = (self.detail + 1) % 3
                sim.say(["map: basic", "map: + airways & airspace", "map: + all fixes"][self.detail], "cyan")
            elif k == pygame.K_F9:
                if self.chart is None:
                    sim.say("no chart backdrop yet - press C in the menu to download one", "yellow")
                else:
                    self.chart_on = not self.chart_on
                    self.cfg["chart_backdrop"] = self.chart_on
            elif k == pygame.K_F10:
                for a in sim.aircraft:
                    a.db_off = a.db_key = None
                sim.say("data blocks: automatic placement", "cyan")
            elif k in (pygame.K_F5, pygame.K_PAUSE):
                if self.paused:
                    self.paused = False
                elif sim.S["pause"] and not sim.free_pause and not sim.over and sim.mode != "live-watch":
                    if time.time() - getattr(self, "_pause_warn", 0) < 3:
                        sim.pause_penalty()
                        self.paused = True
                    else:
                        self._pause_warn = time.time()
                        sim.say(f"Classic rules: pausing costs {sim.S['pause']:,} points (as in the original). "
                                f"Press F5 again within 3 s to pause anyway, or slow time with F6.", "yellow")
                else:
                    self.paused = True
            elif k == pygame.K_F6:
                self.speed = max(1, self.speed // 2)
            elif k == pygame.K_F7:
                self.speed = min(8, self.speed * 2)
            elif k == pygame.K_F8:
                self.sound = not self.sound
                if self.audio:
                    self.audio.ok = self.sound and bool(self.audio.sounds)
            elif k == pygame.K_PAGEUP:
                self.zoom = min(6.0, self.zoom * 1.25)
            elif k == pygame.K_PAGEDOWN:
                self.zoom = max(0.4, self.zoom / 1.25)
            elif k == pygame.K_HOME:
                self.zoom, self.pan = 1.0, [0.0, 0.0]
            elif k == pygame.K_F11:
                self.fullscreen = not self.fullscreen
                if self.fullscreen:
                    self.screen = pygame.display.set_mode((0, 0), pygame.FULLSCREEN)
                else:
                    self.screen = pygame.display.set_mode(tuple(self.cfg.get("window", [1600, 960])),
                                                          pygame.RESIZABLE)
        elif ev.type == pygame.MOUSEWHEEL:
            mx, my = pygame.mouse.get_pos()
            if self.scope_rect().collidepoint(mx, my):
                before = self.to_nm(mx, my)
                self.zoom = max(0.4, min(6.0, self.zoom * (1.15 if ev.y > 0 else 1 / 1.15)))
                after = self.to_nm(mx, my)
                self.pan[0] += before[0] - after[0]
                self.pan[1] += before[1] - after[1]
        elif ev.type == pygame.MOUSEBUTTONDOWN:
            if ev.button == 1:
                hit = self.pick_block(ev.pos)
                if hit is not None:                      # grab a data block to move it
                    a, rect, off = hit
                    self.block_drag = (a, ev.pos, off, False)
                    if not a.live:
                        sim.selected = a
                else:
                    self.click(ev.pos)
            elif ev.button == 3:
                a = self.pick(ev.pos)
                if a and a.state == INCOMING:
                    sim.selected = a
                    sim.command("ACC")
                else:
                    self.drag = (ev.pos, tuple(self.pan))
            elif ev.button == 2:
                self.drag = (ev.pos, tuple(self.pan))
        elif ev.type == pygame.MOUSEBUTTONUP and ev.button == 1 and self.block_drag:
            self.block_drag = None
        elif ev.type == pygame.MOUSEBUTTONUP and ev.button in (2, 3):
            self.drag = None
        elif ev.type == pygame.MOUSEMOTION and self.block_drag:
            a, (sx, sy), (ox, oy), moved = self.block_drag
            dx, dy = ev.pos[0] - sx, ev.pos[1] - sy
            if moved or abs(dx) + abs(dy) > 3:
                a.db_off = (max(-200, min(200, ox + dx)), max(-150, min(150, oy + dy)))
                a.db_key = None
                self.block_drag = (a, (sx, sy), (ox, oy), True)
        elif ev.type == pygame.MOUSEMOTION and self.drag:
            (sx, sy), (px, py) = self.drag
            s = self.scale()
            self.pan = [px - (ev.pos[0] - sx) / s, py + (ev.pos[1] - sy) / s]

    def cycle(self):
        sim = self.sim
        lst = [a for a in sim.aircraft if not a.live and a.state in (INCOMING, WAITING, OWNED)]
        lst.sort(key=lambda a: ({INCOMING: 0, WAITING: 1}.get(a.state, 2), a.uid))
        if not lst:
            return
        if sim.selected in lst:
            sim.selected = lst[(lst.index(sim.selected) + 1) % len(lst)]
        else:
            sim.selected = lst[0]

    def pick(self, pos, radius=22):
        best, bd = None, radius
        for a in self.sim.aircraft:
            px, py = self.to_px(a.disp_x, a.disp_y)
            d = math.hypot(px - pos[0], py - pos[1])
            if d < bd:
                best, bd = a, d
        return best

    def click(self, pos):
        sim = self.sim
        for rect, a in self.strip_rects:
            if rect.collidepoint(pos):
                sim.selected = a
                return
        if not self.scope_rect().collidepoint(pos):
            return
        mods = pygame.key.get_mods()
        sel = sim.selected
        if sel is not None and not sel.live and (mods & (pygame.KMOD_CTRL | pygame.KMOD_SHIFT)):
            x, y = self.to_nm(*pos)
            if mods & pygame.KMOD_SHIFT:
                fix = self.pick_fix(pos)
                if fix:
                    sim.command(f"{sel.callsign} DCT {fix.id}")
                    return
            h = int(round(bearing(sel.x, sel.y, x, y))) or 360
            sim.command(f"{sel.callsign} H{h:03d}")
            return
        a = self.pick(pos)
        if a is not None:
            sim.selected = a if not a.live else sim.selected
            if a.live:
                sim.say(f"LIVE {a.callsign} {a.actype or '----'} {int(a.alt):,} FT {int(a.spd)} KT "
                        f"TRK {int(a.hdg):03d}", "amber")

    def pick_block(self, pos):
        for rect, a, off in reversed(self.block_rects):
            if rect.collidepoint(pos):
                return a, rect, off
        return None

    def _block_offsets(self, drawn):
        """Manual positions first (dragged or DBn), then auto positions avoid them."""
        out, placed = {}, []
        for a, px, py in drawn:
            off = getattr(a, "db_off", None)
            key = getattr(a, "db_key", None)
            if off is None and key in KEYPAD:
                off = KEYPAD[key]
            if off is not None:
                out[a.uid] = off
                placed.append(pygame.Rect(px + off[0], py + off[1], BLOCK_W, BLOCK_H))
        for a, px, py in drawn:
            if a.uid in out:
                continue
            best = KEYPAD[9]
            for k in AUTO_ORDER:
                cx, cy = KEYPAD[k]
                r = pygame.Rect(px + cx, py + cy, BLOCK_W, BLOCK_H)
                # also keep clear of other aircraft symbols
                if r.collidelist(placed) < 0 and not any(r.collidepoint(qx, qy) for b, qx, qy in drawn if b is not a):
                    best = (cx, cy)
                    break
            out[a.uid] = best
            placed.append(pygame.Rect(px + best[0], py + best[1], BLOCK_W, BLOCK_H))
        return out

    def pick_fix(self, pos):
        best, bd = None, 20
        seen = set()
        for f in self.sim.airspace.fixes.values():
            if id(f) in seen:
                continue
            seen.add(id(f))
            px, py = self.to_px(f.x, f.y)
            d = math.hypot(px - pos[0], py - pos[1])
            if d < bd:
                best, bd = f, d
        return best

    # ----------------------------------------------------------------- frame
    def tick_sweep(self, real_dt):
        """Classic ASR sweep: 4.8 s per revolution. Targets repaint as it passes."""
        prev = self.sweep
        self.sweep = (self.sweep + real_dt * 360.0 / 4.8) % 360.0
        for a in self.sim.aircraft:
            if self.theme_name != "classic":
                a.disp_x, a.disp_y, a.disp_alt, a.disp_spd = a.x, a.y, a.alt, a.spd
                continue
            b = bearing(0, 0, a.x, a.y)
            passed = (prev <= b < self.sweep) if prev <= self.sweep else (b >= prev or b < self.sweep)
            if passed or not getattr(a, "_painted", False):
                if getattr(a, "_painted", False):
                    a.history.appendleft((a.disp_x, a.disp_y))
                a.disp_x, a.disp_y, a.disp_alt, a.disp_spd = a.x, a.y, a.alt, a.spd
                a._painted = True

    def draw(self):
        t = self.t
        scr = self.screen
        scr.fill(t["bg"])
        r = self.scope_rect()
        scr.set_clip(r)
        self.draw_map()
        self.draw_weather()
        if self.theme_name == "classic":
            self.draw_sweep()
        self.draw_traffic()
        self.draw_lesson()
        scr.set_clip(None)
        self.draw_panel()
        self.draw_cmd()
        if self.show_help:
            self.draw_help()
        if self.sim.over:
            self.draw_over()
        if self.paused:
            self.blit("PAUSED (F5)", (r.centerx, 30), t["warn"], 28, True, "midtop")

    def draw_chart(self):
        img, half = self.chart
        r = self.scope_rect()
        key = (round(self.zoom, 4), round(self.pan[0], 3), round(self.pan[1], 3), r.size, self.theme_name)
        if self._chart_cache[0] != key:
            x0, y0 = self.to_px(-half, half)                  # chart top-left on screen
            x1, y1 = self.to_px(half, -half)
            sw, sh = img.get_size()
            fx, fy = sw / max(1, x1 - x0), sh / max(1, y1 - y0)
            vx0, vy0 = max(r.left, x0), max(r.top, y0)
            vx1, vy1 = min(r.right, x1), min(r.bottom, y1)
            if vx1 <= vx0 or vy1 <= vy0:
                self._chart_cache = (key, None)
                return
            src = pygame.Rect(int((vx0 - x0) * fx), int((vy0 - y0) * fy),
                              max(1, int((vx1 - vx0) * fx)), max(1, int((vy1 - vy0) * fy))).clip(img.get_rect())
            part = pygame.transform.smoothscale(img.subsurface(src), (vx1 - vx0, vy1 - vy0))
            tint = (45, 75, 45) if self.theme_name == "classic" else (62, 66, 80)
            part.fill(tint, special_flags=pygame.BLEND_MULT)
            self._chart_cache = (key, (part, (vx0, vy0)))
        cached = self._chart_cache[1]
        if cached:
            self.screen.blit(*cached)

    def draw_map(self):
        t, sp, scr = self.t, self.sim.airspace, self.screen
        if self.chart is not None and self.chart_on:
            self.draw_chart()
        s = self.scale()
        c = self.to_px(0, 0)
        for rng in range(10, int(sp.radius) + 1, 10):
            pygame.draw.circle(scr, t["ring"], c, int(rng * s), 1)
        pygame.draw.circle(scr, t["map"], c, int(sp.radius * s), 2)
        if len(sp.coast) > 1:
            pygame.draw.lines(scr, t["coast"], False, [self.to_px(x, y) for x, y in sp.coast], 1)
        if self.detail >= 1:
            for cls, name, pts in sp.classes:                    # Class B/C/D outlines
                if len(pts) > 2:
                    self._dashed_poly([self.to_px(x, y) for x, y in pts], t["coast"], 6 if cls == "D" else 10)
            for name, pts in sp.airways:
                if len(pts) > 1:
                    pygame.draw.lines(scr, t["ring"], False, [self.to_px(x, y) for x, y in pts], 1)
        if self.detail >= 2:
            for f in sp.map_fixes:
                px, py = self.to_px(f.x, f.y)
                pygame.draw.polygon(scr, t["ring"], [(px, py - 3), (px - 3, py + 2), (px + 3, py + 2)], 1)
                if self.zoom >= 1.6:
                    self.blit(f.id, (px + 4, py - 5), t["ring"], 11)
        for ap in sp.airports:
            for rw in ap.runways:
                pygame.draw.line(scr, t["rwy"] if rw is ap.active else t["dim"],
                                 self.to_px(rw.thr_x, rw.thr_y), self.to_px(rw.end_x, rw.end_y), 3)
            rw = ap.active
            for i in range(1, 11):                    # dashed extended centreline, 10 NM
                if i % 2:
                    continue
                a0 = math.radians(rw.course + 180)
                p0 = (rw.thr_x + math.sin(a0) * (i - 1), rw.thr_y + math.cos(a0) * (i - 1))
                p1 = (rw.thr_x + math.sin(a0) * i, rw.thr_y + math.cos(a0) * i)
                pygame.draw.line(scr, t["dim"], self.to_px(*p0), self.to_px(*p1), 1)
            if hasattr(rw, "faf_x"):              # ILS-style funnel to the final approach fix (TRACON II)
                fl = move(rw.faf_x, rw.faf_y, rw.course + 90, 1.0)
                fr = move(rw.faf_x, rw.faf_y, rw.course - 90, 1.0)
                thr = self.to_px(rw.thr_x, rw.thr_y)
                col = t["dim"] if ap.id not in self.sim.closed else t["alarm"]
                pygame.draw.line(scr, col, thr, self.to_px(*fl), 1)
                pygame.draw.line(scr, col, thr, self.to_px(*fr), 1)
                fp = self.to_px(rw.faf_x, rw.faf_y)
                pygame.draw.line(scr, col, (fp[0] - 4, fp[1]), (fp[0] + 4, fp[1]), 1)
                pygame.draw.line(scr, col, (fp[0], fp[1] - 4), (fp[0], fp[1] + 4), 1)
                if self.zoom >= 1.3 or self.detail >= 2:
                    self.blit(f"{rw.faf_id} {rw.faf_alt // 100:03d}", (fp[0] + 6, fp[1] + 2), col, 11)
            px, py = self.to_px(ap.x, ap.y)
            name = ap.id[1:] if len(ap.id) == 4 and ap.id[0] == "K" else ap.id
            closed = "  CLOSED" if ap.id in self.sim.closed else ""
            self.blit(f"{name} {rw.id}{closed}", (px + 8, py + 6), t["alarm"] if closed else t["dim"], 13)
        seen = set()
        for f in sp.fixes.values():
            if f.kind in ("AIRPORT", "FIX", "ENRT", "EXIT") or id(f) in seen:
                continue
            seen.add(id(f))
            px, py = self.to_px(f.x, f.y)
            if f.kind == "GATE":
                pts = [(px, py - 6), (px - 5, py + 4), (px + 5, py + 4)]
                pygame.draw.polygon(scr, t["map"], pts, 1)
                self.blit(f"{f.id} {f.in_alt // 100:03d}", (px + 7, py - 7), t["dim"], 12)
            else:
                pts = [(px + 6 * math.cos(math.radians(a)), py + 6 * math.sin(math.radians(a)))
                       for a in range(0, 360, 60)]
                pygame.draw.polygon(scr, t["map"], pts, 1)
                self.blit(f.id, (px + 8, py - 6), t["dim"], 12)

    def draw_weather(self):
        sim = self.sim
        if not sim.storms:
            return
        s = self.scale()
        surf = pygame.Surface(self.screen.get_size(), pygame.SRCALPHA)
        for st in sim.storms:
            c = self.to_px(st.x, st.y)
            pygame.draw.circle(surf, (255, 200, 0, 45), c, int(st.r * s))
            pygame.draw.circle(surf, (255, 90, 40, 70), c, int(st.r * s * 0.55))
            pygame.draw.circle(surf, (255, 200, 0, 140), c, int(st.r * s), 1)
        self.screen.blit(surf, (0, 0))

    def draw_lesson(self):
        les = self.sim.lesson
        if les is None:
            return
        r = self.scope_rect()
        lines = les.panel_lines(self.sim)
        w = 560
        h = 16 + 22 * len(lines)
        box = pygame.Rect(r.x + 14, r.y + 14, w, h)
        surf = pygame.Surface(box.size, pygame.SRCALPHA)
        surf.fill((0, 20, 8, 220) if self.theme_name == "classic" else (12, 20, 32, 230))
        self.screen.blit(surf, box.topleft)
        pygame.draw.rect(self.screen, self.t["incoming"], box, 2)
        for i, (txt, kind) in enumerate(lines):
            col = {"title": self.t["incoming"], "done": self.t["dim"], "now": self.t["own"],
                   "hint": self.t["warn"], "text": self.t["text"]}.get(kind, self.t["text"])
            self.blit(txt, (box.x + 12, box.y + 8 + i * 22), col, 15, kind in ("title", "now"))

    def _dashed_poly(self, pts, col, dash):
        on = True
        for a, b in zip(pts, pts[1:]):
            seg = math.hypot(b[0] - a[0], b[1] - a[1])
            n = max(1, int(seg // dash))
            for i in range(n):
                if on:
                    p0 = (a[0] + (b[0] - a[0]) * i / n, a[1] + (b[1] - a[1]) * i / n)
                    p1 = (a[0] + (b[0] - a[0]) * (i + 1) / n, a[1] + (b[1] - a[1]) * (i + 1) / n)
                    pygame.draw.line(self.screen, col, p0, p1, 1)
                on = not on

    def draw_sweep(self):
        c = self.to_px(0, 0)
        R = self.sim.airspace.radius * self.scale()
        for i in range(14):
            a = math.radians(self.sweep - i * 2.0)
            col = tuple(int(v * (1 - i / 14) * 0.55) for v in self.t["sweep"])
            end = (c[0] + math.sin(a) * R, c[1] - math.cos(a) * R)
            pygame.draw.line(self.screen, col, c, end, 2 if i == 0 else 1)

    def draw_traffic(self):
        t, scr, sim = self.t, self.screen, self.sim
        blink = int(time.time() * 2) % 2 == 0
        show = [a for a in sim.aircraft if a.state != WAITING
                and not (a.live and not (sim.mode == "live-watch" or sim.show_live_overlay))]
        drawn = [(a, *self.to_px(a.disp_x, a.disp_y)) for a in show]
        offsets = self._block_offsets(drawn)
        self.block_rects = []
        for a, px, py in drawn:
            if a.live:
                col = t["live"]
            elif a.state == INCOMING:
                col = t["incoming"] if blink else t["dim"]
            elif a.state == HANDED:
                col = t["handed"]
            else:
                col = t["own"]
            if a.conflict == 2:
                col = t["alarm"] if blink or self.theme_name == "modern" else t["warn"]
            elif a.conflict == 1:
                col = t["warn"]
            # history trail
            for i, (hx, hy) in enumerate(a.history):
                hp = self.to_px(hx, hy)
                fade = max(40, 200 - i * 25)
                hc = tuple(min(255, int(v * fade / 255)) for v in col)
                pygame.draw.circle(scr, hc, hp, 2)
            # symbol
            if a.live:
                pygame.draw.polygon(scr, col, [(px, py - 5), (px + 5, py), (px, py + 5), (px - 5, py)], 1)
            elif a.state == HANDED:
                pygame.draw.rect(scr, col, (px - 4, py - 4, 9, 9), 1)
            else:
                pygame.draw.rect(scr, col, (px - 4, py - 4, 9, 9))
            if a.conflict == 2:
                pygame.draw.circle(scr, t["alarm"], (px, py), int(3.0 * self.scale() / 2), 1)
            # 1-minute velocity vector (modern) / short leader (classic)
            vlen = a.disp_spd / 60.0 * self.scale() if self.theme_name == "modern" else 0
            if vlen:
                hr = math.radians(a.hdg)
                pygame.draw.line(scr, col, (px, py), (px + math.sin(hr) * vlen, py - math.cos(hr) * vlen), 1)
            if not sim.tag_visible(a):            # equipment failure: primary target only
                continue
            # data block (auto-placed, or wherever you dragged it / put it with DB1-9)
            ox, oy = offsets[a.uid]
            brect = pygame.Rect(px + ox, py + oy, BLOCK_W, BLOCK_H)
            self.block_rects.append((brect, a, (ox, oy)))
            ax = min(max(px, brect.left - 2), brect.right - 4)       # leader line to nearest edge
            ay = min(max(py, brect.top + 6), brect.bottom - 6)
            if not brect.collidepoint(px, py):
                pygame.draw.line(scr, col, (px, py), (ax, ay), 1)
            if self.block_drag and self.block_drag[0] is a:
                pygame.draw.rect(scr, t["sel"], brect.inflate(4, 2), 1)
            alt = int(round(a.disp_alt / 100.0))
            arrow = "^" if a.vs > 100 else "v" if a.vs < -100 else "="
            l1 = a.callsign + ("*" if a is sim.selected else "")
            if a.live:
                l2 = f"{alt:03d}{arrow} {int(a.disp_spd) // 10:02d}"
                l3 = (a.actype or "")[:4]
            else:
                tgt = int(round(a.tgt_alt / 100.0))
                l2 = f"{alt:03d}{arrow}{tgt:03d} {int(a.disp_spd) // 10:02d}"
                where = (a.dest.id[1:] if a.kind == "ARR" and a.dest else
                         a.exit_gate.id if a.exit_gate else "")
                l3 = f"{where} {a.actype}"
                if a.emer:
                    l3 = ("MAYDAY " if a.emer["mayday"] else "EMR ") + a.emer["kind"]
                elif a.req:
                    l3 += " REQ"
                elif a.established:
                    l3 += " LOC"
                elif a.runway:
                    l3 += f" A{a.runway.id}"
            fs = 14
            self.blit(l1, (px + ox, py + oy), col, fs, a is sim.selected)
            self.blit(l2, (px + ox, py + oy + 14), col, fs)
            l3col = t["alarm"] if a.emer else (t["warn"] if a.req else col)
            self.blit(l3, (px + ox, py + oy + 28), l3col, fs)
            if a is sim.selected:
                pygame.draw.circle(scr, t["sel"], (px, py), 12, 1)
                if not a.live:
                    self._draw_intent(a, px, py)

    def _draw_intent(self, a, px, py):
        t = self.t
        if a.mode == "RTE" and a.route:
            prev = (px, py)
            for f in a.route[a.route_i:]:
                p = self.to_px(f.x, f.y)
                pygame.draw.line(self.screen, t["dim"], prev, p, 1)
                pygame.draw.polygon(self.screen, t["dim"], [(p[0], p[1] - 4), (p[0] - 4, p[1] + 3), (p[0] + 4, p[1] + 3)], 1)
                lab = f.id + (" " + f.alt_text() if f.alt else "") + (f" {f.spd}K" if f.spd else "")
                self.blit(lab, (p[0] + 6, p[1] - 6), t["dim"], 12)
                prev = p
        elif a.mode in ("DCT", "HOLD") and a.fix:
            pygame.draw.line(self.screen, t["dim"], (px, py), self.to_px(a.fix.x, a.fix.y), 1)
        else:
            hr = math.radians(a.tgt_hdg)
            L = 8 * self.scale()
            pygame.draw.line(self.screen, t["dim"], (px, py),
                             (px + math.sin(hr) * L, py - math.cos(hr) * L), 1)
        if a.runway:
            rw = a.runway
            p = self.to_px(rw.thr_x, rw.thr_y)
            pygame.draw.circle(self.screen, t["sel"], p, 5, 1)

    def draw_panel(self):
        t, sim, scr = self.t, self.sim, self.screen
        w, h = scr.get_size()
        x0 = w - PANEL_W
        pygame.draw.rect(scr, t["panel"], (x0, 0, PANEL_W, h))
        pygame.draw.line(scr, t["map"], (x0, 0), (x0, h), 2)
        y = 8
        self.blit("TRACON 2026", (x0 + 12, y), t["text"], 22, True)
        utc = datetime.now(timezone.utc).strftime("%H%MZ")
        self.blit(utc, (w - 12, y + 4), t["dim"], 16, anchor="topright")
        y += 30
        self.blit(sim.airspace.name, (x0 + 12, y), t["dim"], 14)
        y += 20
        m, s = divmod(int(sim.time), 60)
        shift = f" / {int(sim.shift // 60)}:00" if sim.shift > 0 and sim.mode != "live-watch" and not sim.classic else ""
        if sim.classic and sim.mode == "classic":
            shift = f"   {len(sim.schedule)} to come"
        self.blit(f"TIME {m:02d}:{s:02d}{shift}   x{self.speed}{'  PAUSED' if self.paused else ''}",
                  (x0 + 12, y), t["text"], 15)
        y += 20
        if sim.mode != "live-watch":
            eff = f" {sim.efficiency():.0%}" if sim.classic else ""
            self.blit(f"SCORE {sim.score:>7,}{eff}  {sim.rank()}"[:46], (x0 + 12, y), t["own"], 15, True)
            y += 20
            st = sim.stats
            self.blit(f"LND {st['landed']}  DEP {st['departed']}  OVR {st['overflown']}  "
                      f"SEP {st['sep_errors']}  GA {st['go_arounds']}", (x0 + 12, y), t["dim"], 13)
            y += 18
        mode = (f"{sim.rules.upper()} RULES  {sim.weather.upper()}  PILOTS {sim.pilots.upper()}"
                if sim.mode == "classic" else f"MODE {sim.mode.upper()}  LVL {sim.level}")
        self.blit(mode, (x0 + 12, y), t["dim"], 13)
        y += 17
        if sim.feed is not None:
            age = time.time() - sim.feed.last_ok if sim.feed.last_ok else None
            ok = age is not None and age < 20
            self.blit(f"FEED {sim.feed.name}: {sim.feed.status}"[:52], (x0 + 12, y),
                      t["text"] if ok else t["warn"], 13)
            y += 17
        wx = getattr(self, "wx_line", "")
        if wx:
            self.blit(wx[:56], (x0 + 12, y), t["dim"], 13)
            y += 17
        rw = "  ".join(f"{ap.id[1:]}{ap.active.id}" for ap in sim.airspace.airports)
        self.blit("RWY " + rw, (x0 + 12, y), t["dim"], 13)
        y += 22

        # flight strips
        pygame.draw.line(scr, t["map"], (x0, y), (w, y), 1)
        y += 4
        self.blit("FLIGHT STRIPS", (x0 + 12, y), t["text"], 14, True)
        y += 20
        self.strip_rects = []
        strips = [a for a in sim.aircraft if not a.live]
        strips.sort(key=lambda a: (0 if a.emer else 1, {INCOMING: 0, WAITING: 1, OWNED: 2, HANDED: 3}.get(a.state, 4), a.uid))
        log_top = h - 230
        blink = int(time.time() * 2) % 2 == 0
        pend = sim.pending() if sim.classic else []
        if pend:
            txt = "PENDING  " + "  ".join(f"{e['cs']} {e['kind']} {max(0, int(e['t'] - sim.time)) // 60}:"
                                          f"{max(0, int(e['t'] - sim.time)) % 60:02d}" for e in pend[:3])
            if len(pend) > 3:
                txt += f"  +{len(pend) - 3}"
            self.blit(txt[:54], (x0 + 12, y), t["dim"], 13)
            y += 18
        for a in strips:
            if y > log_top - 40:
                self.blit(f"+{len(strips) - len(self.strip_rects)} more", (x0 + 12, y), t["dim"], 13)
                break
            rect = pygame.Rect(x0 + 8, y, PANEL_W - 16, 38)
            col = (t["incoming"] if blink else t["dim"]) if a.state in (INCOMING, WAITING) else \
                t["handed"] if a.state == HANDED else t["own"]
            if a.state == WAITING and a.release_at is not None:
                col = t["dim"]
            if a.conflict:
                col = t["alarm"] if a.conflict == 2 else t["warn"]
            if a.emer:
                col = t["alarm"]
            pygame.draw.rect(scr, t["cmd"], rect)
            pygame.draw.rect(scr, t["sel"] if a is sim.selected else col, rect, 1)
            kind = {"ARR": "ARR", "DEP": "DEP", "OVR": "OVR"}[a.kind]
            if a.kind == "ARR" and a.dest:
                target = a.dest.id
            elif a.exit_gate:
                req = getattr(a, 'exit_req', a.exit_gate.exit_alt) // 100
                target = (f"{a.exit_gate.id} {req:03d}/{getattr(a, 'exit_spd', 0)}" if sim.classic
                          else f"{a.exit_gate.id} {req:03d}+")
            else:
                target = ""
            mode = a.mode
            if a.mode == "RTE":
                mode = a.route_name + (" DVIA" if a.via == "D" else " CVIA" if a.via == "C" else "")
            st = {INCOMING: "HANDOFF - ENTER", OWNED: mode, HANDED: "HANDED OFF",
                  WAITING: ("READY - ENTER TO RELEASE" if a.release_at is None else "RELEASED, ROLLING")}.get(a.state, "")
            if a.emer:
                left = int(a.emer["deadline"] - sim.time)
                st = f"{'MAYDAY' if a.emer['mayday'] else 'EMERGENCY'} {a.emer['kind']} {max(0, left) // 60}:{max(0, left) % 60:02d}"
            elif a.req:
                st = "REQ " + a.req["text"][:26]
            self.blit(f"{a.callsign:<8} {a.actype:<4} {kind} {target}", (rect.x + 6, rect.y + 3), col, 14)
            if a.state == WAITING:
                line2 = f"{a.origin.id} RWY {a.origin.active.id}   {st}"
            else:
                line2 = (f"{int(a.alt) // 100:03d}>{int(a.tgt_alt) // 100:03d}  H{int(a.hdg):03d}  "
                         f"{int(a.spd):3d}KT  {st}")
            self.blit(line2[:56], (rect.x + 6, rect.y + 20), t["alarm"] if a.emer else (t["warn"] if a.req else t["dim"]), 13)
            self.strip_rects.append((rect, a))
            y += 42

        # message log
        pygame.draw.line(scr, t["map"], (x0, log_top), (w, log_top), 1)
        yy = h - CMD_H - 4
        for _, msg, c in reversed(sim.log[-40:]):
            col = t[LOGCOL.get(c, "text")]
            for line in reversed(self._wrap(msg, 50)):
                yy -= 16
                if yy < log_top + 4:
                    break
                self.blit(line, (x0 + 10, yy), col, 13)
            if yy < log_top + 4:
                break

    @staticmethod
    def _wrap(text, n):
        out, line = [], ""
        for w in text.split(" "):
            if len(line) + len(w) + 1 > n:
                out.append(line)
                line = w
            else:
                line = f"{line} {w}" if line else w
        out.append(line)
        return out

    def draw_cmd(self):
        t, scr, sim = self.t, self.screen, self.sim
        w, h = scr.get_size()
        r = pygame.Rect(0, h - CMD_H, w, CMD_H)
        pygame.draw.rect(scr, t["cmd"], r)
        pygame.draw.line(scr, t["map"], r.topleft, r.topright, 2)
        sel = sim.selected
        who = f"[{sel.callsign}] " if sel and not sel.live else ""
        cursor = "_" if int(time.time() * 2) % 2 else " "
        self.blit(f"> {who}{self.text}{cursor}", (14, r.y + 8), t["own"], 20, True)
        hint = "F1 help | TAB next | ENTER = accept handoff / release departure | e.g. H270 D50 S210 APP HO"
        if sel and not sel.live:
            hint = (f"{sel.callsign} {sel.actype} {sel.kind}  ALT {int(sel.alt):,}  HDG {int(sel.hdg):03d}  "
                    f"SPD {int(sel.spd)}  SQK {sel.squawk}  " + hint[:40])
        self.blit(hint, (14, r.y + 38), t["dim"], 13)

    def draw_help(self):
        w, h = self.screen.get_size()
        lines = HELP.split("\n")
        bw, bh = 900, 24 + len(lines) * 19
        box = pygame.Rect((w - bw) // 2, (h - bh) // 2, bw, bh)
        pygame.draw.rect(self.screen, self.t["panel"], box)
        pygame.draw.rect(self.screen, self.t["text"], box, 2)
        for i, ln in enumerate(lines):
            self.blit(ln, (box.x + 16, box.y + 12 + i * 19), self.t["text"], 15)

    def draw_over(self):
        sim, t = self.sim, self.t
        w, h = self.screen.get_size()
        box = pygame.Rect(w // 2 - 330, h // 2 - 170, 660, 340)
        pygame.draw.rect(self.screen, t["panel"], box)
        pygame.draw.rect(self.screen, t["text"], box, 2)
        st = sim.stats
        eff = f"   ({sim.efficiency():.0%} of the points available)" if sim.classic else ""
        lines = [sim.over_reason, "", f"FINAL SCORE  {sim.score:,}{eff}", f"RATING       {sim.rank()}", "",
                 f"Arrivals landed {st['landed']}   Departures out {st['departed']}   Overflights {st['overflown']}",
                 f"Separation errors {st['sep_errors']}   Midair {st['midair']}   Go-arounds {st['go_arounds']}",
                 f"Handoff errors {st['handoff_errors']}   Near misses {st['near_miss']}   Commands {st['commands']}",
                 ("Score not recorded (crash)." if sim.no_record else ""), "N = go again      ESC = menu"]
        for i, ln in enumerate(lines):
            self.blit(ln, (box.centerx, box.y + 22 + i * 30), t["text"], 22 if i < 4 else 16, i < 4, "midtop")
