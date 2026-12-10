"""pygame front end, TRACON 2026 look: top bar, layer rail, radar scope, strips panel, command bar."""
import math
import time
from datetime import datetime, timezone

import pygame

from . import commands, radio
from . import style as S
from .aircraft import INCOMING, OWNED, HANDED, WAITING
from .geo import bearing, dist, move

TOP_H, RAIL_W, PANEL_W, CMD_H = 56, 60, 380, 76
PANEL_MIN = 300                 # the side panel narrows to this on small or portrait screens
ZOOM_MIN, ZOOM_MAX = 0.8, 6.0
SEL_H = 196                                  # selected-aircraft section at the bottom of the panel
BLOCK_W, BLOCK_H = 112, 46
# Data-block positions by numeric-keypad direction (7 8 9 / 4 5 6 / 1 2 3), like a real STARS scope.
KEYPAD = {9: (18, -42), 6: (22, -23), 3: (18, 12), 8: (-56, -66), 2: (-56, 20),
          7: (-130, -42), 4: (-134, -23), 1: (-130, 12)}
AUTO_ORDER = (9, 3, 7, 1, 6, 4, 8, 2)
LOGCOL = {"green": S.TEXT2, "yellow": S.WARN, "red": S.ALARM_TXT, "cyan": S.ACCENT, "white": S.TEXT,
          "grey": S.FAINT, "amber": S.LIVE}
CAT_COL = {"VFR": (61, 220, 132), "MVFR": (90, 160, 255), "IFR": (255, 90, 78), "LIFR": (230, 110, 230)}
LAYERS = [("rings", "Range rings"), ("fixes", "All fixes"), ("airways", "Airways"), ("airspace", "Airspace"),
          ("chart", "Chart backdrop (F9)"), ("live", "Live traffic (F3)"), ("real", "Real position of live aircraft"),
          ("weather", "Weather")]

COMMAND_GROUPS = [
    ("Turning", [("H", "H270", "fly heading 270 (shortest turn)"), ("L", "L090", "turn left to heading 090"),
                 ("R", "R090", "turn right to heading 090"), ("DCT ", "DCT GVO", "fly direct to a fix, exit or airport"),
                 ("HOLD ", "HOLD GVO", "hold at a fix")]),
    ("Altitude", [("D", "D50", "descend to 5,000 ft (hundreds of feet)"), ("C", "C120", "climb to 12,000 ft"),
                  ("X", "X", "expedite the climb or descent")]),
    ("Speed", [("S", "S210", "speed 210 knots")]),
    ("Approach", [("APP", "APP", "cleared approach to the active runway (hands it to the tower in Classic)"),
                  ("APP ", "APP 30", "cleared approach, runway 30"), ("ILS ", "ILS 30", "a specific approach type"),
                  ("GA", "GA", "go around")]),
    ("Handoffs", [("ACC", "ACC", "accept a handoff (or ENTER / Accept button)"),
                  ("REL", "REL", "release a departure waiting at the runway"),
                  ("HO", "HO", "hand off: to Center at the exit, or the tower (Relaxed)")]),
    ("Routes (FAA data)", [("RTE", "RTE", "resume the published route"), ("DVIA", "DVIA", "descend via the arrival"),
                           ("CVIA", "CVIA", "climb via the departure")]),
    ("Tags", [("DB", "DB1-DB9", "move the data block (keypad layout), DB5 = automatic"),
              ("F10", "F10", "put every data block back to automatic")]),
    ("Voice (hold V, speak, release)", [
        ("L", "L270", 'say "American four one two, turn left heading two seven zero"'),
        ("D", "D40", 'say "descend and maintain four thousand"'),
        ("S", "S180", 'say "reduce speed to one eight zero"'),
        ("DCT ", "DCT GVO", 'say "proceed direct golf victor oscar"'),
        ("ILS ", "ILS 30", 'say "cleared I-L-S runway three zero approach"'),
        ("ACC", "ACC", 'say "radar contact"; "contact tower" hands off')]),
]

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

MOUSE   click target/strip = select   right-click target = accept   buttons on the strips work too
        drag a data block = move it (busy traffic)   F10 = put all blocks back to auto
        CTRL+click map = vector selected aircraft toward that point
        SHIFT+click fix = direct to that fix     wheel = zoom    right-drag = pan
KEYS    TAB next aircraft   UP/DOWN command history   ESC clear   hold V talk (voice commands)
        F1 help  F3 live traffic  F4 map detail  F9 chart  F5 pause  F6/F7 slower/faster
        F8 sound  HOME reset view  F11 fullscreen  F12 menu

RULES   Keep 3 NM or 1,000 FT between aircraft (2.5 NM on the same final).
  CLASSIC (the 1990 manual): ARRIVALS - descend to the final approach fix altitude (SMX30F 019 on the
        scope), turn within 30 deg of the final course, then APP: that hands it to the tower.
        Off by >200 ft or >30 deg = missed approach.  DEPARTURES wait until you release them (ENTER).
        HAND OFF to Center within 5 NM of the exit fix, at the strip's altitude/speed (e.g. COAST 120/280).
        Every command costs 10, every minute of delay 20, each sweep in conflict 1,000.
  RELAXED: APP to clear the approach, HO to the tower once established (LOC).        F1 or ESC to close"""


class UI:
    def __init__(self, sim, cfg, audio):
        self.sim = sim
        self.cfg = cfg
        self.audio = audio
        cur = pygame.display.get_surface()
        if cur is not None and bool(cur.get_flags() & pygame.FULLSCREEN) == bool(cfg.get("fullscreen")):
            self.screen = cur                # keep the window the player already has (and its size)
        else:
            from .display import open_window
            self.screen = open_window(cfg)
        self.fullscreen = bool(self.screen.get_flags() & pygame.FULLSCREEN)
        from . import __version__
        pygame.display.set_caption(f"TRACON 2026 v{__version__} - " + sim.airspace.name)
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
        self.strip_rects = []
        self.buttons = []                 # (rect, callback) rebuilt every frame
        self.tab = "strips"
        self.strip_scroll = 0
        self.cmd_scroll = 0
        self.pop_scroll = 0
        self.popout = None               # Commands in a window of their own
        self.pop_buttons = []
        self.radar_t = 0.0                # history dots are sampled at radar rate (4.8 s)
        self.detail = int(cfg.get("map_detail", 1))
        self.layers = {"rings": True, "fixes": self.detail >= 2, "airways": self.detail >= 1,
                       "airspace": self.detail >= 1, "chart": bool(cfg.get("chart_backdrop", False)),
                       "weather": True, "real": bool(cfg.get("show_real_marker", True))}
        self.chart = None                 # optional FAA sectional backdrop (F9)
        self._chart_cache = {}
        self.wx_line = ""
        self._radar_scaled = (None, None)
        stale = False
        try:
            from .charts import load_backdrop, backdrop_stale
            m = load_backdrop(sim.airspace.center)
            if m:
                self.chart = self._load_chart(m)
                stale = backdrop_stale(m, sim.airspace.radius, cfg.get("chart_edge", "fade") == "join")
        except Exception:  # noqa: BLE001 - backdrop is optional
            self.chart = None
        pygame.key.start_text_input()
        pygame.key.set_repeat(350, 35)
        # Windows touch keyboard (tablet mode): opened by tapping the command box or its keyboard button.
        self.cmd_field = pygame.Rect(0, 0, 0, 0)
        self.osk_open, self._osk_check = False, 0.0
        # Voice commands (hold V). The model loads in the background if it's already downloaded.
        self.listener, self._ptt_t0, self.voice_note = None, None, None
        if cfg.get("voice_commands", True):
            from . import voice
            if voice.available():
                self.listener = voice.Listener()
                if voice.model_ready():
                    self.listener.prepare()
        if stale and self.layers["chart"]:
            self.fetch_chart(rebuild=True)    # older, smaller backdrop: widen it so zoom-out stays covered

    # compatibility for code that still reads these
    @property
    def chart_on(self):
        return self.layers["chart"] and self.chart is not None

    # ----------------------------------------------------------------- geometry
    def scope_rect(self):
        w, h = self.screen.get_size()
        pr = self.panel_rect()
        if self.portrait():
            return pygame.Rect(RAIL_W, TOP_H, w - RAIL_W, max(200, pr.top - TOP_H))
        return pygame.Rect(RAIL_W, TOP_H, max(200, w - RAIL_W - pr.w), max(200, h - TOP_H - CMD_H))

    def portrait(self):
        """Tall window (a 2-in-1 in tablet mode, turned upright): the panel goes under the scope."""
        w, h = self.screen.get_size()
        return h > w * 1.15

    def panel_rect(self):
        """Strips/Messages/Weather/Commands panel: on the right (380 px, narrower on small screens),
        or along the bottom in portrait."""
        w, h = self.screen.get_size()
        avail = h - TOP_H - CMD_H
        if self.portrait():
            ph = int(max(260, min(480, avail * 0.38)))
            return pygame.Rect(0, h - CMD_H - ph, w, ph)
        pw = int(max(PANEL_MIN, min(PANEL_W, w - RAIL_W - avail)))
        return pygame.Rect(w - pw, TOP_H, pw, avail)

    def panel_w(self):
        return self.panel_rect().w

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

    def blit(self, txt, pos, col, size=13, bold=False, anchor="topleft", mono=False):
        return S.text(self.screen, txt, pos, col, size, 600 if bold else 400, mono, anchor)

    # ----------------------------------------------------------------- actions
    def send(self, cmd):
        self.sim.command(cmd)

    def toggle_pause(self):
        sim = self.sim
        if self.paused:
            self.paused = False
        elif sim.S["pause"] and not sim.free_pause and not sim.over and sim.mode != "live-watch":
            if time.time() - getattr(self, "_pause_warn", 0) < 3:
                sim.pause_penalty()
                self.paused = True
            else:
                self._pause_warn = time.time()
                sim.say(f"Classic rules: pausing costs {sim.S['pause']:,} points (as in the original). "
                        f"Press pause again within 3 s to pause anyway, or slow time down.", "yellow")
        else:
            self.paused = True

    def toggle_layer(self, name):
        sim = self.sim
        if name == "live":
            sim.show_live_overlay = not sim.show_live_overlay
            if not sim.show_live_overlay:
                for a in sim.aircraft:
                    if a.live and sim.mode != "live-watch":
                        a.state = "DONE"
            sim.say(f"live traffic {'ON' if sim.show_live_overlay else 'OFF'}", "cyan")
            return
        if name == "chart" and self.chart is None:
            self.fetch_chart()
            return
        self.layers[name] = not self.layers[name]
        if name == "chart":
            self.cfg["chart_backdrop"] = self.layers["chart"]
        if name == "real":
            self.cfg["show_real_marker"] = self.layers["real"]

    def _load_chart(self, m):
        """Chart layers as [(surface, half_nm), ...], widest first. With "chart_edge": "fade" (the default)
        the chart fades into the dark scope just outside the airspace ring, like a radar video map,
        so its paper edges never show."""
        from .charts import backdrop_layers
        out = []
        for p, h in backdrop_layers(m):
            img = pygame.image.load(p).convert_alpha()
            if self.cfg.get("chart_edge", "fade") == "fade":
                self._fade_edges(img, h)
            out.append((img, h))
        return out or None

    def _fade_edges(self, img, half_nm):
        """Multiply the chart's alpha by a soft ring: full inside 1.1x the airspace radius, gone by 1.5x."""
        try:
            import numpy as np                   # comes with the chart add-on (rasterio needs it)
        except ImportError:
            return
        rad = self.sim.airspace.radius
        w = img.get_width()
        nm = (np.arange(w) + 0.5) / w * 2 * half_nm - half_nm
        d = np.hypot(nm[:, None], nm[None, :])               # NM from the centre, indexed [x, y]
        f = np.clip((rad * 1.5 - d) / (rad * 0.4), 0.0, 1.0)
        f = f * f * (3 - 2 * f)                              # smooth start and finish
        a = pygame.surfarray.pixels_alpha(img)
        a[...] = (a * f).astype(np.uint8)
        del a

    def fetch_chart(self, rebuild=False):
        """First time the chart layer is switched on: download the airport's sectional in the background."""
        from . import charts
        sim = self.sim
        if getattr(self, "_chart_job", None) is not None and self._chart_job.is_alive():
            sim.say("chart still downloading...", "cyan")
            return
        if not charts.available():
            sim.say("The chart add-on isn't installed - open Settings > Maps & FAA data > Download chart", "yellow")
            return
        name = charts.chart_for(sim.airspace.center, self.cfg.get("chart_override", ""))
        if name is None:
            sim.say("No FAA sectional chart covers this airport", "yellow")
            return
        join = self.cfg.get("chart_edge", "fade") == "join"
        if rebuild:
            sim.say("Updating the chart backdrop (trimming its printed margin"
                    + (", joining the neighbouring charts" if join else "") + ")...", "cyan")
        else:
            sim.say(f"Downloading the {name} sectional for the backdrop - it appears when ready", "cyan")
        import threading

        def job():
            try:
                charts.make_for(sim.airspace.center, sim.airspace.radius,
                                self.cfg.get("chart_override", ""), progress=lambda m: None, join=join)
                self._chart_ready = True
            except Exception as e:  # noqa: BLE001
                self._chart_error = str(e)[:90]
        self._chart_ready, self._chart_error = False, None
        self._chart_job = threading.Thread(target=job, daemon=True)
        self._chart_job.start()

    def _poll_chart(self):
        if getattr(self, "_chart_ready", False):
            self._chart_ready = False
            from .charts import load_backdrop
            m = load_backdrop(self.sim.airspace.center)
            if m:
                self.chart = self._load_chart(m)
                self._chart_cache = {}
                self.layers["chart"] = True
                self.cfg["chart_backdrop"] = True
                self.sim.say("Chart backdrop ready", "cyan")
        if getattr(self, "_chart_error", None):
            self.sim.say("Chart download failed: " + self._chart_error, "red")
            self._chart_error = None

    def layer_on(self, name):
        if name == "live":
            return self.sim.show_live_overlay
        return self.chart_on if name == "chart" else self.layers[name]

    def prefill(self, verb):
        sel = self.sim.selected
        if sel is None:
            return
        self.text = f"{sel.callsign} {verb}"

    # ----------------------------------------------------------------- events
    def handle(self, ev):
        sim = self.sim
        if self.is_popout_event(ev):
            return
        if ev.type == pygame.TEXTINPUT:
            if self._ptt_t0 is not None and ev.text in ("v", "V"):
                return                       # V is held for push-to-talk; a quick tap is typed on release
            if ev.text.isprintable():
                self.text += ev.text.upper()
        elif ev.type == pygame.KEYUP and ev.key == pygame.K_v and self._ptt_t0 is not None:
            self.ptt_release()
        elif self._ptt_t0 is not None and (ev.type == pygame.WINDOWFOCUSLOST or
                                           (ev.type == pygame.KEYDOWN and ev.key == pygame.K_ESCAPE)):
            self._ptt_t0 = None               # focus lost (no key-up will come) or Esc: drop the recording
            self.listener.cancel()
        elif ev.type == pygame.KEYDOWN and ev.key == pygame.K_v and self.listener is not None \
                and not (ev.mod & (pygame.KMOD_CTRL | pygame.KMOD_ALT)):
            if self._ptt_t0 is None:
                self.ptt_press()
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
            elif k == pygame.K_F3:
                self.toggle_layer("live")
            elif k == pygame.K_F4:
                self.detail = (self.detail + 1) % 3
                self.layers["airways"] = self.layers["airspace"] = self.detail >= 1
                self.layers["fixes"] = self.detail >= 2
                sim.say(["map: basic", "map: + airways & airspace", "map: + all fixes"][self.detail], "cyan")
            elif k == pygame.K_F9:
                self.toggle_layer("chart")
            elif k == pygame.K_F10:
                for a in sim.aircraft:
                    a.db_off = a.db_key = None
                sim.say("data blocks: automatic placement", "cyan")
            elif k in (pygame.K_F5, pygame.K_PAUSE):
                self.toggle_pause()
            elif k == pygame.K_F6:
                self.speed = max(1, self.speed // 2)
            elif k == pygame.K_F7:
                self.speed = min(8, self.speed * 2)
            elif k == pygame.K_F8:
                self.sound = not self.sound
                if self.audio:
                    self.audio.ok = self.sound and bool(self.audio.sounds)
            elif k == pygame.K_PAGEUP:
                self._zoom(1.25)
            elif k == pygame.K_PAGEDOWN:
                self._zoom(1 / 1.25)
            elif k == pygame.K_HOME:
                self.reset_view()
            elif k == pygame.K_F11:
                self.fullscreen = not self.fullscreen
                if self.fullscreen:
                    self.screen = pygame.display.set_mode((0, 0), pygame.FULLSCREEN)
                else:
                    from .display import open_window
                    self.screen = open_window(dict(self.cfg, fullscreen=False))
        elif ev.type == pygame.MULTIGESTURE and ev.num_fingers == 2:
            self.touch_gesture(ev.x, ev.y, ev.pinched)
        elif ev.type == pygame.MOUSEWHEEL:
            mx, my = pygame.mouse.get_pos()
            if self.scope_rect().collidepoint(mx, my):
                before = self.to_nm(mx, my)
                self.zoom = max(ZOOM_MIN, min(ZOOM_MAX, self.zoom * (1.15 if ev.y > 0 else 1 / 1.15)))
                after = self.to_nm(mx, my)
                self.pan[0] += before[0] - after[0]
                self.pan[1] += before[1] - after[1]
            elif self.panel_rect().collidepoint(mx, my):
                if self.tab == "commands":
                    self.cmd_scroll = max(0, self.cmd_scroll - ev.y * 40)
                else:
                    self.strip_scroll = max(0, self.strip_scroll - ev.y * 40)
        elif ev.type == pygame.MOUSEBUTTONDOWN:
            if ev.button == 1 and getattr(ev, "touch", False) and self.cmd_field.collidepoint(ev.pos):
                self.open_keyboard()                     # a finger on the command box: bring up the keyboard
                return
            if ev.button == 1:
                for rect, cb in reversed(self.buttons):
                    if rect.collidepoint(ev.pos):
                        cb()
                        return
                close = self.pick(ev.pos, radius=10)
                if close is not None and self.scope_rect().collidepoint(ev.pos) and \
                        not (pygame.key.get_mods() & (pygame.KMOD_CTRL | pygame.KMOD_SHIFT)):
                    self.click(ev.pos)                   # a click right on a target always selects it
                    return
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
                a.db_off = (max(-220, min(220, ox + dx)), max(-160, min(160, oy + dy)))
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
            if a.state == WAITING:
                continue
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

    def _real_points(self, drawn):
        """Screen points of the real-position markers that will be drawn this frame."""
        if not self.layers.get("real"):
            return []
        now, pts = time.time(), []
        for a, px, py in drawn:
            real = getattr(a, "real", None)
            if real is not None and not getattr(a, "follow_real", True) and now - real[5] <= 30:
                pts.append(self.to_px(real[0], real[1]))
        return pts

    def _block_offsets(self, drawn):
        """Manual positions first (dragged or DBn), then auto positions avoid them."""
        out, placed = {}, []
        extra = self._real_points(drawn)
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
                if (r.collidelist(placed) < 0 and not any(r.collidepoint(qx, qy) for b, qx, qy in drawn if b is not a)
                        and not any(r.inflate(70, 20).collidepoint(q) for q in extra)):
                    best = (cx, cy)
                    break
            out[a.uid] = best
            placed.append(pygame.Rect(px + best[0], py + best[1], BLOCK_W, BLOCK_H))
        return out

    # ----------------------------------------------------------------- frame
    def tick_sweep(self, real_dt):
        """Targets move smoothly; the history trail is sampled at radar rate (one dot per 4.8 s)."""
        if not self.paused:
            self.radar_t += real_dt * self.speed
        sample = self.radar_t >= 4.8
        if sample:
            self.radar_t = 0.0
        for a in self.sim.aircraft:
            if sample and getattr(a, "_painted", False):
                a.history.appendleft((a.disp_x, a.disp_y))
            a.disp_x, a.disp_y, a.disp_alt, a.disp_spd = a.x, a.y, a.alt, a.spd
            a._painted = True

    def draw(self):
        scr = self.screen
        scr.fill(S.BG)
        self.buttons = []
        self._poll_chart()
        self.poll_voice()
        self.poll_keyboard()
        r = self.scope_rect()
        scr.blit(S.radial_bg(r.size), r.topleft)
        scr.set_clip(r)
        self._layout_traffic()
        self.draw_map()
        self.draw_weather()
        self._flush_labels()
        self.draw_traffic()
        self.draw_scope_overlays()
        scr.set_clip(None)
        self.draw_top()
        self.draw_rail()
        self.draw_panel()
        self.draw_cmd()
        if self.osk_open:
            self.draw_typing_mirror()
        if self.show_help:
            self.draw_help()
        if self.sim.over:
            self.draw_over()
        self.draw_popout()

    # ----------------------------------------------------------------- top bar
    def draw_top(self):
        scr, sim = self.screen, self.sim
        w, _ = scr.get_size()
        pygame.draw.rect(scr, S.BAR, (0, 0, w, TOP_H))
        pygame.draw.line(scr, S.LINE, (0, TOP_H - 1), (w, TOP_H - 1))
        S.logo(scr, (29, TOP_H // 2), 12)
        S.text(scr, "TRACON 2026", (50, 11), S.TEXT, 15, 700)
        srcd = sim.airspace.raw.get("source") or {}
        src = (f"FAA cycle {srcd['cifp_cycle']}" if isinstance(srcd, dict) and srcd.get("cifp_cycle")
               else "built-in data")
        S.text(scr, S.fit(f"{sim.airspace.name} · {src}", 216, 11), (50, 31), S.MUTED, 11)
        x = 276
        pygame.draw.line(scr, S.CARD_LINE, (x, 14), (x, TOP_H - 14))
        x += 16
        if sim.mode != "live-watch":
            r = S.text(scr, f"{sim.score:,}", (x, TOP_H // 2), S.TEXT, 22, 600, True, "midleft")
            x = r.right + 8
            rank = sim.rank()
            good = sim.score >= 0
            pill = pygame.Rect(x, TOP_H // 2 - 10, S.width(rank, 11, 700) + 14, 20)
            S.rrect(scr, pill, S.GOOD if good else S.ALARM, None, 5)
            S.text(scr, rank, pill.center, S.BG, 11, 700, anchor="center")
            x = pill.right + 14
        left_end = x
        # right side, built right to left
        rx = w - 16
        speeds = [("pause", None)] + [(f"{n}×", n) for n in (1, 2, 4, 8)]
        bw = 34
        box = pygame.Rect(rx - bw * len(speeds) - 4, TOP_H // 2 - 15, bw * len(speeds) + 4, 30)
        S.rrect(scr, box, S.CHIP, S.CHIP_LINE, 8)
        for i, (lab, n) in enumerate(speeds):
            b = pygame.Rect(box.x + 2 + i * bw, box.y + 2, bw, 26)
            on = (n is None and self.paused) or (n == self.speed and not self.paused)
            if on:
                S.rrect(scr, b, S.ACCENT, None, 6)
            col = S.ACCENT_DK if on else S.TEXT2
            if n is None:
                S.icon(scr, "play" if self.paused else "pause", b.center, col, 16)
                self.buttons.append((b, self.toggle_pause))
            else:
                S.text(scr, lab, b.center, col, 12, 700 if on else 600, anchor="center")
                self.buttons.append((b, lambda n=n: self._set_speed(n)))
        rx = box.x - 10
        main = sim.airspace.raw.get("main_airport") or sim.airspace.airports[0].id
        ap = sim.airspace.airport(main) or sim.airspace.airports[0]
        wd, wsp = getattr(sim, "wind", (None, 0))
        wtxt = "CALM" if not wsp else (f"VRB/{int(wsp)}" if wd is None else f"{int(wd):03d}/{int(wsp)}")
        label = f"{ap.id[1:] if len(ap.id) == 4 and ap.id[0] == 'K' else ap.id} {wtxt} · RWY {ap.active.id}"
        cw = S.width(label, 12, 500, True) + 20
        S.chip(scr, (rx - cw, TOP_H // 2 - 14), label, mono=True, h=28)
        rx -= cw + 8
        obs = getattr(sim, "metar", {}).get(ap.id)
        if obs:
            cat = obs["category"]
            pw = S.width(cat, 11, 700) + 14
            pill = pygame.Rect(rx - pw, TOP_H // 2 - 10, pw, 20)
            S.rrect(scr, pill, CAT_COL.get(cat, S.MUTED), None, 5)
            S.text(scr, cat, pill.center, S.BG, 11, 700, anchor="center")
            rx -= pw + 8
        nlive = sum(1 for a in sim.aircraft if a.live)
        if sim.feed is not None:
            age = time.time() - sim.feed.last_ok if sim.feed.last_ok else None
            ok = age is not None and age < 20
            label = f"{sim.feed.name} · {nlive} targets" if ok else f"{sim.feed.name} · {sim.feed.status}"[:34]
            dot = S.GOOD if ok else S.WARN
        else:
            label, dot = "Simulated traffic", S.FAINT
        cw = S.width(label, 12, 500) + 34
        if rx - cw > left_end + 8:                # narrow window: leave the traffic chip out
            S.chip(scr, (rx - cw, TOP_H // 2 - 14), label, h=28, dot=dot)
            rx -= cw + 16
        # left: landed / departed / errors, as many as fit (Errors is kept to the last)
        if sim.mode != "live-watch":
            st = sim.stats
            errs = st["sep_errors"] + st["handoff_errors"] + st["go_arounds"] + st["exits_bad"]
            items = [("Landed", st["landed"], S.TEXT), ("Departed", st["departed"], S.TEXT),
                     ("Errors", errs, S.ALARM_TXT if errs else S.TEXT)]

            def width(it):
                return S.width(it[0], 12) + 4 + S.width(str(it[1]), 12, 700) + 12
            while items and x + sum(width(it) for it in items) > rx - 8:
                items.pop(0 if len(items) > 1 and items[0][0] != "Errors" else -1)
            for lab, val, col in items:
                r = S.text(scr, lab, (x, TOP_H // 2), S.MUTED, 12, anchor="midleft")
                r = S.text(scr, str(val), (r.right + 4, TOP_H // 2), col, 12, 700, anchor="midleft")
                x = r.right + 12
        # centre: clock + progress
        cx_left, cx_right = x + 10, rx
        if cx_right - cx_left > 260:
            mid = (cx_left + cx_right) // 2
            utc = datetime.now(timezone.utc).strftime("%H:%M:%SZ")
            r = S.text(scr, utc, (mid - 70, TOP_H // 2), S.TEXT, 19, 600, True, "midright")
            frac, cap = self._progress()
            bar = pygame.Rect(mid - 56, TOP_H // 2 - 8, 130, 4)
            S.rrect(scr, bar, S.CARD_LINE, None, 2)
            S.rrect(scr, pygame.Rect(bar.x, bar.y, int(bar.w * frac), 4), S.ACCENT, None, 2)
            S.text(scr, cap, (bar.x, bar.bottom + 5), S.MUTED, 11)

    def _set_speed(self, n):
        self.speed = n
        if self.paused:
            self.paused = False

    def _progress(self):
        sim = self.sim
        m, s = divmod(int(sim.time), 60)
        total = getattr(sim, "total_traffic", 0)
        if sim.classic and sim.mode == "classic" and total:
            active = sum(1 for a in sim.aircraft if not a.live and a.state != "DONE")
            done = max(0, total - len(sim.schedule) - active)
            return done / total, f"{m:02d}:{s:02d} · {done} of {total} handled"
        if sim.shift > 0 and sim.mode != "live-watch":
            return min(1.0, sim.time / sim.shift), f"Shift {m:02d}:{s:02d} of {int(sim.shift // 60)}:00"
        return 0.0, f"Time {m:02d}:{s:02d}"

    # ----------------------------------------------------------------- layer rail
    def draw_rail(self):
        scr = self.screen
        h = self.scope_rect().bottom + CMD_H       # the rail runs beside the scope only
        pygame.draw.rect(scr, S.BAR, (0, TOP_H, RAIL_W, h - TOP_H - CMD_H))
        pygame.draw.line(scr, S.LINE, (RAIL_W - 1, TOP_H), (RAIL_W - 1, h - CMD_H))
        mouse = pygame.mouse.get_pos()
        tip = None
        n_low = 4                                          # zoom in, zoom out, reset view, help
        low_top = h - CMD_H - 8 - n_low * 46
        step = max(36, min(50, (low_top - TOP_H - 20) // len(LAYERS)))
        size = min(44, step - 4)
        y = TOP_H + 10
        for name, label in LAYERS:
            r = pygame.Rect(30 - size // 2, y, size, size)
            on = self.layer_on(name)
            live = name == "live"
            if on:
                S.rrect(scr, r, (42, 32, 16) if live else (20, 34, 49), (90, 68, 32) if live else (36, 67, 90), 10)
            col = (S.LIVE if live else S.ACCENT) if on else S.MUTED
            S.icon(scr, name, r.center, col, 20)
            self.buttons.append((r, lambda n=name: self.toggle_layer(n)))
            if r.collidepoint(mouse):
                tip = (label + (" - on" if on else " - off"), r)
            y += step
        y = max(y + 6, low_top)
        for name, cb, label in (("plus", lambda: self._zoom(1.25), "Zoom in (wheel / PAGE UP)"),
                                ("minus", lambda: self._zoom(1 / 1.25), "Zoom out (wheel / PAGE DOWN)"),
                                ("fit", self.reset_view, "Reset view (HOME)"),
                                ("help", lambda: setattr(self, "show_help", not self.show_help), "Commands (F1)")):
            r = pygame.Rect(8, y, 44, 42)
            S.icon(scr, name, r.center, S.MUTED, 18)
            self.buttons.append((r, cb))
            if r.collidepoint(mouse):
                tip = (label, r)
            y += 46
        if tip:
            lab, r = tip
            tw = S.width(lab, 12, 500) + 16
            tr = pygame.Rect(r.right + 10, r.centery - 13, tw, 26)
            S.rrect(scr, tr, S.CARD, S.CARD_LINE, 6)
            S.text(scr, lab, tr.center, S.TEXT2, 12, 500, anchor="center")

    def touch_gesture(self, nx, ny, pinched):
        """Two fingers on a touchscreen: pinch to zoom around them, move them together to pan.
        nx, ny: the fingers' centre as 0-1 of the window (SDL gives normalised touch positions)."""
        w, h = self.screen.get_size()
        px, py = nx * w, ny * h
        now = time.time()
        prev = getattr(self, "_gesture", None)
        self._gesture = (px, py, now)
        if not self.scope_rect().collidepoint(px, py):
            return
        before = self.to_nm(px, py)
        self.zoom = max(ZOOM_MIN, min(ZOOM_MAX, self.zoom * (1 + pinched * 3)))
        after = self.to_nm(px, py)
        self.pan[0] += before[0] - after[0]
        self.pan[1] += before[1] - after[1]
        if prev and now - prev[2] < 0.25:            # same gesture: follow the fingers
            s = self.scale()
            self.pan[0] -= (px - prev[0]) / s
            self.pan[1] += (py - prev[1]) / s

    def reset_view(self):
        self.zoom, self.pan = 1.0, [0.0, 0.0]

    def _zoom(self, f):
        self.zoom = max(ZOOM_MIN, min(ZOOM_MAX, self.zoom * f))

    # ----------------------------------------------------------------- scope
    # ----------------------------------------------------------------- touch keyboard
    def open_keyboard(self):
        from . import osk

        def done(ok, err):
            self.osk_open = ok
            self._osk_check = time.time()
            if not ok:
                self.sim.say(f"Couldn't open the touch keyboard ({err}) - use the keyboard icon on the taskbar",
                             "yellow")
        osk.show(done)

    def toggle_keyboard(self):
        from . import osk
        if self.osk_open:
            self.osk_open = False
            osk.hide()
        else:
            self.open_keyboard()

    def poll_keyboard(self):
        """While we think the keyboard is up, ask Windows now and then (the player can close it themselves)."""
        if not self.osk_open or time.time() - self._osk_check < 1.5:
            return
        self._osk_check = time.time()
        from . import osk

        def job():
            if osk.is_open() is False:
                self.osk_open = False
        import threading
        threading.Thread(target=job, daemon=True).start()

    def draw_typing_mirror(self):
        """The touch keyboard covers the bottom of the screen, command box included: show what's being typed
        at the top of the scope while it's up."""
        r = self.scope_rect()
        box = pygame.Rect(0, 0, min(640, r.w - 40), 44)
        box.midtop = (r.centerx, r.top + 12)
        S.rrect(self.screen, box, S.FIELD, S.ACCENT, 10)
        cursor = "▏" if int(time.time() * 2) % 2 else " "
        shown = S.fit(self.text, box.w - 60, 16, mono=True) if self.text else ""
        x = S.text(self.screen, "›", (box.x + 14, box.centery), S.ACCENT, 18, mono=True, anchor="midleft").right + 8
        if shown:
            S.text(self.screen, shown + cursor, (x, box.centery), S.TEXT, 16, mono=True, anchor="midleft")
        else:
            S.text(self.screen, cursor + " type a command, then Enter", (x, box.centery), S.FAINT, 14,
                   anchor="midleft")

    # ----------------------------------------------------------------- voice
    def ptt_press(self):
        """V went down: start recording straight away so the first word isn't lost."""
        self._ptt_t0 = time.time()
        L = self.listener
        if L.model is None:
            L.prepare()                       # downloads/loads in the background; this press can't be used
        else:
            L.start()

    def ptt_release(self):
        from . import voice
        held = time.time() - self._ptt_t0
        self._ptt_t0 = None
        L = self.listener
        if held < voice.TAP_SECS:             # just a tap: type the letter V as before
            L.cancel()
            self.text += "V"
            return
        if L.model is None:
            L.cancel()
            self.voice_note = (time.time(), "warn", L.message or "Voice model is loading...", "")
            return
        L.stop(voice.vocabulary(self.sim))

    def poll_voice(self):
        L = self.listener
        if L is None:
            return
        if self._ptt_t0 is not None and time.time() - self._ptt_t0 > 20:
            self.ptt_release()                # a stuck key: stop after 20 seconds
        heard = L.result()
        if heard is None:
            return
        from . import commands, voice
        sim = self.sim
        if not heard.strip():
            self.voice_note = (time.time(), "warn", "Didn't catch that - hold V a little longer and try again", "")
            return
        cmd, unknown = voice.translate(sim, heard)
        if not cmd:
            self.voice_note = (time.time(), "warn", f'Heard "{heard}" - no command in it', "")
            return
        try:
            commands.parse(sim, cmd, sim.selected)
        except commands.CommandError as e:
            self.text = cmd                   # leave it in the box to fix by hand
            self.voice_note = (time.time(), "warn", f'Heard "{heard}" - {e}', cmd)
            return
        self.voice_note = (time.time(), "ok", f'Heard "{heard}"', cmd)
        if self.cfg.get("voice_send", "send") == "enter":
            self.text = cmd
        else:
            sim.command(cmd)
            self.history.append(cmd)
            self.hist_i = len(self.history)
            self.text = ""

    def voice_line(self):
        """What the command bar's second row should say about voice, or None."""
        L = self.listener
        if L is None:
            return None
        if self._ptt_t0 is not None and L.status == "recording":
            return ("rec", "Listening... release V to send", "")
        if L.status == "thinking":
            return ("busy", "Working out what you said...", "")
        if L.status in ("downloading", "loading") and self._ptt_t0 is not None:
            return ("busy", L.message or "Getting voice ready...", "")
        if L.status == "error" and self._ptt_t0 is not None:
            return ("warn", L.message, "")
        if self.voice_note and time.time() - self.voice_note[0] < 6:
            return self.voice_note[1:]
        return None

    def draw_chart(self):
        """Draw the sectional: the wide layer first, then sharper layers on top once zoomed in enough
        that the wide one would look blurry. Areas the chart doesn't cover stay transparent."""
        r = self.scope_rect()
        s = self.scale()
        key = (round(self.zoom, 4), round(self.pan[0], 3), round(self.pan[1], 3), r.size)
        prev_density = None
        for i, (img, half) in enumerate(self.chart):
            density = img.get_width() / (2 * half)          # image pixels per NM
            if prev_density is not None and s <= prev_density:
                break                                       # the wider layer is already sharp enough here
            prev_density = density
            if self._chart_cache.get(i, (None,))[0] != key:
                self._chart_cache[i] = (key, self._chart_piece(img, half, r))
            piece = self._chart_cache[i][1]
            if piece:
                self.screen.blit(*piece)

    def _chart_piece(self, img, half, r):
        """The part of one chart layer that's on screen, scaled and dimmed, with its exact screen position."""
        sw, sh = img.get_size()
        s = self.scale()
        # Screen position of the image's top-left corner (floats, no rounding yet).
        ox = r.centerx + (-half - self.pan[0]) * s
        oy = r.centery - (half - self.pan[1]) * s
        k = (2 * half * s) / sw                             # screen pixels per image pixel
        # Visible screen rect -> image pixels, clamped to the image.
        ix0 = max(0, int((r.left - ox) / k))
        iy0 = max(0, int((r.top - oy) / k))
        ix1 = min(sw, int((r.right - ox) / k) + 1)
        iy1 = min(sh, int((r.bottom - oy) / k) + 1)
        if ix1 <= ix0 or iy1 <= iy0:
            return None
        # Back to screen from the clamped image rect, so the piece lands exactly where it belongs.
        dx0, dy0 = round(ox + ix0 * k), round(oy + iy0 * k)
        dx1, dy1 = round(ox + ix1 * k), round(oy + iy1 * k)
        if dx1 <= dx0 or dy1 <= dy0:
            return None
        part = pygame.transform.smoothscale(img.subsurface((ix0, iy0, ix1 - ix0, iy1 - iy0)),
                                            (dx1 - dx0, dy1 - dy0))
        part.fill((58, 64, 78), special_flags=pygame.BLEND_RGB_MULT)
        # The scope is clipped by the caller's clip rect; keep only the on-screen part.
        vis = pygame.Rect(dx0, dy0, dx1 - dx0, dy1 - dy0).clip(r)
        if vis.w <= 0 or vis.h <= 0:
            return None
        return part.subsurface((vis.x - dx0, vis.y - dy0, vis.w, vis.h)).copy(), vis.topleft

    def draw_map(self):
        sp, scr, sim = self.sim.airspace, self.screen, self.sim
        if self.chart_on:
            self.draw_chart()
        s = self.scale()
        c = self.to_px(0, 0)
        if self.layers["rings"]:
            for rng in range(10, int(sp.radius) + 1, 10):
                pygame.draw.circle(scr, S.RING, c, int(rng * s), 1)
        S.dashed_circle(scr, S.BOUNDARY, c, sp.radius * s, 7, 7, 1)
        if len(sp.coast) > 1:
            pygame.draw.lines(scr, S.COAST, False, [self.to_px(x, y) for x, y in sp.coast], 2)
        if self.layers["airspace"]:
            for cls, name, pts in sp.classes:
                if len(pts) > 2:
                    q = [self.to_px(x, y) for x, y in pts]
                    for a, b in zip(q, q[1:] + q[:1]):
                        S.dashed_line(scr, S.CLASS_AS, a, b, 7, 5)
        if self.layers["airways"]:
            for name, pts in sp.airways:
                if len(pts) > 1:
                    pygame.draw.lines(scr, S.AIRWAY, False, [self.to_px(x, y) for x, y in pts], 1)
        if self.layers["fixes"]:
            for f in sp.map_fixes:
                px, py = self.to_px(f.x, f.y)
                pygame.draw.polygon(scr, S.FAINT, [(px, py - 3), (px - 3, py + 2), (px + 3, py + 2)], 1)
                if self.zoom >= 2.0:
                    self._lab(5, f.id, (px + 5, py - 6), S.FAINT, 10)
        for ap in sp.airports:
            closed = ap.id in sim.closed
            for rw in ap.runways:
                pygame.draw.line(scr, S.RWY if rw is ap.active else S.FIX,
                                 self.to_px(rw.thr_x, rw.thr_y), self.to_px(rw.end_x, rw.end_y), 3)
            rw = ap.active
            a0 = math.radians(rw.course + 180)
            p0 = self.to_px(rw.thr_x, rw.thr_y)
            p1 = self.to_px(rw.thr_x + math.sin(a0) * 10, rw.thr_y + math.cos(a0) * 10)
            S.dashed_line(scr, S.ALARM if closed else S.CENTRELINE, p0, p1, 4, 6)
            if hasattr(rw, "faf_x"):              # final approach fix (TRACON II): funnel + cross
                fl = move(rw.faf_x, rw.faf_y, rw.course + 90, 1.0)
                fr = move(rw.faf_x, rw.faf_y, rw.course - 90, 1.0)
                col = S.FUNNEL if not closed else S.ALARM_LINE
                pygame.draw.line(scr, col, p0, self.to_px(*fl), 1)
                pygame.draw.line(scr, col, p0, self.to_px(*fr), 1)
                fp = self.to_px(rw.faf_x, rw.faf_y)
                pygame.draw.line(scr, S.FIX, (fp[0] - 4, fp[1]), (fp[0] + 4, fp[1]), 1)
                pygame.draw.line(scr, S.FIX, (fp[0], fp[1] - 4), (fp[0], fp[1] + 4), 1)
                ip = self.to_px(rw.if_x, rw.if_y)
                pygame.draw.circle(scr, S.FIX, ip, 3, 1)
                if self._label_approach(ap):
                    self._lab(3, f"{rw.faf_id} {rw.faf_alt // 100:03d}", (fp[0] + 6, fp[1] + 2), S.FIX_TXT, 10, mono=True)
                    self._lab(4, rw.if_id, (ip[0] + 6, ip[1] + 2), S.FIX_TXT, 10, mono=True)
            px, py = self.to_px(ap.x, ap.y)
            name = ap.id[1:] if len(ap.id) == 4 and ap.id[0] == "K" else ap.id
            if closed:
                self._lab(0, f"{name} CLOSED", (px + 9, py + 5), S.ALARM_TXT, 12, 600)
            else:
                self._lab(1, f"{name} {rw.id}", (px + 9, py + 5), S.TEXT2, 12, 600)
        seen = set()
        for f in sp.fixes.values():
            if f.kind in ("AIRPORT", "FIX", "ENRT", "EXIT", "FAF", "IF") or id(f) in seen:
                continue
            seen.add(id(f))
            px, py = self.to_px(f.x, f.y)
            if f.kind == "GATE":
                pygame.draw.polygon(scr, S.FAINT, [(px, py - 5), (px - 5, py + 3), (px + 5, py + 3)], 1)
                self._lab(2, f"{f.id} {f.in_alt // 100:03d}", (px + 8, py - 7), S.FAINT, 11)
            else:
                pygame.draw.polygon(scr, S.FIX, [(px, py - 6), (px - 6, py + 4), (px + 6, py + 4)], 1)
                self._lab(2, f.id, (px + 9, py - 6), S.FIX_TXT, 12, 500)

    def _label_approach(self, ap):
        """Approach-fix labels: main airport, the selected arrival's airport, or when zoomed / all fixes on."""
        if self.zoom >= 2.0 or self.layers["fixes"]:
            return True
        main = self.sim.airspace.raw.get("main_airport") or self.sim.airspace.airports[0].id
        sel = self.sim.selected
        return ap.id == main or (sel is not None and not sel.live and sel.dest is ap and sel.kind == "ARR")

    def _radar_surface(self):
        """Decode new radar images on the main thread; start/pause fetching with the weather layer."""
        rd = getattr(self.sim, "radar", None)
        if rd is None:
            return None
        if self.layers["weather"]:
            rd.start()
        else:
            rd.pause()
            return None
        if rd.png is not None and getattr(self, "_radar_ver", -1) != rd.version:
            import io
            try:
                img = pygame.image.load(io.BytesIO(rd.png)).convert_alpha()
                img.fill((255, 255, 255, 125), special_flags=pygame.BLEND_RGBA_MULT)   # see the map through it
                self._radar_img = (img, rd.bbox)
                self._radar_scaled = (None, None)
            except pygame.error:
                self._radar_img = None
            self._radar_ver = rd.version
        return getattr(self, "_radar_img", None)

    def draw_radar(self):
        got = self._radar_surface()
        if not got:
            return
        img, (lon0, lat0, lon1, lat1) = got
        proj = self.sim.airspace.proj
        x0, y0 = proj.to_xy(lat1, lon0)          # top-left (north-west)
        x1, y1 = proj.to_xy(lat0, lon1)          # bottom-right (south-east)
        p0, p1 = self.to_px(x0, y0), self.to_px(x1, y1)
        size = (max(1, p1[0] - p0[0]), max(1, p1[1] - p0[1]))
        if size[0] > 6000 or size[1] > 6000:
            return
        key = (size, getattr(self, "_radar_ver", 0))
        if self._radar_scaled[0] != key:
            self._radar_scaled = (key, pygame.transform.smoothscale(img, size))
        self.screen.blit(self._radar_scaled[1], p0)

    def draw_weather(self):
        sim = self.sim
        self.draw_radar()
        if not sim.storms or not self.layers["weather"]:
            return
        s = self.scale()
        surf = pygame.Surface(self.screen.get_size(), pygame.SRCALPHA)
        for st in sim.storms:
            c = self.to_px(st.x, st.y)
            pygame.draw.circle(surf, (245, 165, 36, 40), c, int(st.r * s))
            pygame.draw.circle(surf, (255, 90, 78, 60), c, int(st.r * s * 0.55))
            pygame.draw.circle(surf, (245, 165, 36, 150), c, int(st.r * s), 1)
        self.screen.blit(surf, (0, 0))

    def conflict_pairs(self):
        mine = [a for a in self.sim.aircraft if a.conflict == 2 and a.state != WAITING and not a.live]
        pairs = []
        for i, a in enumerate(mine):
            for b in mine[i + 1:]:
                d = dist(a.x, a.y, b.x, b.y)
                if d < 3.0 and abs(a.alt - b.alt) < 1000:
                    pairs.append((d, a, b))
        return sorted(pairs, key=lambda p: p[0])

    def _layout_traffic(self):
        """Where every target and data block goes this frame. Map labels then keep clear of them."""
        sim = self.sim
        show = [a for a in sim.aircraft if a.state != WAITING
                and not (a.live and not (sim.mode == "live-watch" or sim.show_live_overlay))]
        drawn = [(a, *self.to_px(a.disp_x, a.disp_y)) for a in show]
        offsets = self._block_offsets(drawn)
        self._traffic = (show, drawn, offsets)
        occ = []
        for a, px, py in drawn:
            occ.append(pygame.Rect(px - 9, py - 9, 18, 18))
            if sim.tag_visible(a):
                ox, oy = offsets[a.uid]
                occ.append(pygame.Rect(px + ox - 2, py + oy - 2, BLOCK_W + 4, BLOCK_H + 4))
        for q in self._real_points(drawn):
            occ.append(pygame.Rect(q[0] - 7, q[1] - 7, 70, 16))
        self._occupied = occ
        self._labels = []

    def _lab(self, prio, txt, pos, col, size, weight=400, mono=False):
        """Queue a map label; drawn later in priority order, skipped if it would overlap."""
        self._labels.append((prio, txt, pos, col, size, weight, mono))

    def _flush_labels(self):
        scr = self.screen
        placed = list(self._occupied)
        for prio, txt, pos, col, size, weight, mono in sorted(self._labels, key=lambda l: l[0]):
            w, h = S.font(size, weight, mono).size(str(txt))
            r = pygame.Rect(pos[0], pos[1], w, h)
            if prio > 0 and r.inflate(4, 2).collidelist(placed) >= 0:
                continue                      # would sit on a target, a tag or a more important label
            S.text(scr, txt, pos, col, size, weight, mono)
            placed.append(r.inflate(4, 2))
        self._labels = []

    def draw_traffic(self):
        scr, sim = self.screen, self.sim
        now = time.time()
        show, drawn, offsets = self._traffic
        self.block_rects = []
        for d, a, b in self.conflict_pairs():
            S.dashed_line(scr, S.ALARM, self.to_px(a.disp_x, a.disp_y), self.to_px(b.disp_x, b.disp_y), 3, 3, 2)
        sel = sim.selected
        if sel is not None and not sel.live and sel in show:
            self._draw_intent(sel, *self.to_px(sel.disp_x, sel.disp_y))
        for a, px, py in drawn:
            if a.live:
                col, txt, txt2 = S.LIVE, S.LIVE, S.LIVE_DIM
            elif a.conflict == 2:
                col, txt, txt2 = S.ALARM, S.ALARM_TXT, S.ALARM_TXT
            elif a.conflict == 1:
                col, txt, txt2 = S.WARN, S.WARN, S.WARN
            elif a.state == INCOMING:
                col, txt, txt2 = S.ACCENT, S.ACCENT, (143, 217, 234)
            elif a.state == HANDED:
                col, txt, txt2 = S.FIX, S.FIX, S.FAINT
            else:
                col, txt, txt2 = S.TEXT, S.TEXT, S.TEXT2
            # history trail (fading dots)
            for i, (hx, hy) in enumerate(list(a.history)[:5]):
                hc = S.blend(S.SCOPE_IN, col, max(0.12, 0.5 - i * 0.1))
                pygame.draw.circle(scr, hc, self.to_px(hx, hy), max(1, 2 - i // 3))
            # 1-minute velocity vector
            hr = math.radians(a.hdg)
            vlen = a.disp_spd / 60.0 * self.scale()
            pygame.draw.line(scr, col, (px, py), (px + math.sin(hr) * vlen, py - math.cos(hr) * vlen), 1)
            # symbol
            if a.live:
                pygame.draw.polygon(scr, col, [(px, py - 6), (px + 6, py), (px, py + 6), (px - 6, py)], 2)
            elif a.state == HANDED:
                pygame.draw.circle(scr, col, (px, py), 5, 1)
            else:
                pygame.draw.circle(scr, col, (px, py), 5)
            if a.state == INCOMING:
                ph = (now * 1.2) % 1.0
                for k in (0.0, 0.5):
                    rr = 7 + ((ph + k) % 1.0) * 12
                    pygame.draw.circle(scr, S.blend(S.SCOPE_IN, S.ACCENT, 1 - (ph + k) % 1.0), (px, py), int(rr), 1)
            if a.conflict == 2 and not a.live:
                pygame.draw.circle(scr, S.ALARM, (px, py), 16, 1)
            if a is sel:
                pygame.draw.circle(scr, S.ACCENT, (px, py), 13, 2)
            if not sim.tag_visible(a):            # equipment failure: target only
                continue
            ox, oy = offsets[a.uid]
            brect = pygame.Rect(px + ox, py + oy, BLOCK_W, BLOCK_H)
            self.block_rects.append((brect, a, (ox, oy)))
            box = brect.inflate(12, 8) if a is sel else brect
            ax = min(max(px, box.left), box.right)
            ay = min(max(py, box.top), box.bottom)
            if not box.collidepoint(px, py):
                lead = S.ACCENT if a is sel else (S.ALARM if a.conflict == 2 else S.FIX)
                ang = math.atan2(ay - py, ax - px)
                pygame.draw.line(scr, lead, (px + math.cos(ang) * 8, py + math.sin(ang) * 8), (ax, ay), 1)
            if a is sel:
                S.rrect(scr, box, S.SEL_BG, S.ACCENT, 6)
            if self.block_drag and self.block_drag[0] is a:
                S.rrect(scr, brect.inflate(14, 10), None, S.ACCENT, 6)
            alt = int(round(a.disp_alt / 100.0))
            arrow = "↑" if a.vs > 100 else "↓" if a.vs < -100 else "="
            l3col = txt2
            if a.live:
                l2 = f"{alt:03d}{arrow} {int(a.disp_spd) // 10:02d}"
                l3 = f"{(a.actype or '')[:4]} LIVE"
            else:
                tgt = int(round(a.tgt_alt / 100.0))
                l2 = f"{alt:03d}{arrow}{tgt:03d} {int(a.disp_spd) // 10:02d}"
                where = (a.dest.id[1:] if a.kind == "ARR" and a.dest and len(a.dest.id) == 4 else
                         a.dest.id if a.kind == "ARR" and a.dest else a.exit_gate.id if a.exit_gate else "")
                l3 = f"{where} {a.actype}"
                if a.emer:
                    l3, l3col = ("MAYDAY " if a.emer["mayday"] else "EMR ") + a.emer["kind"], S.ALARM_TXT
                elif a.req:
                    l3, l3col = l3 + " REQ", S.WARN
                elif a.established:
                    l3, l3col = f"LOC{a.runway.id} {a.actype}", S.GOOD
                elif a.runway:
                    l3 += f" A{a.runway.id}"
            l1 = a.callsign + (" ◂ HO" if a.state == INCOMING else "")
            S.text(scr, l1, (brect.x, brect.y), S.TEXT if a is sel else txt, 13, 600, True)
            S.text(scr, l2, (brect.x, brect.y + 15), S.ACCENT_SOFT if a is sel else txt2, 13, mono=True)
            S.text(scr, l3, (brect.x, brect.y + 30), (143, 182, 196) if a is sel and l3col is txt2 else l3col,
                   13, mono=True)
        if self.layers["real"]:
            self._draw_real_markers(drawn)

    def _draw_real_markers(self, drawn):
        """Faint outline where a live aircraft you've taken over really is (its real flight carries on)."""
        scr = self.screen
        now = time.time()
        for a, px, py in drawn:
            real = getattr(a, "real", None)
            if real is None or getattr(a, "follow_real", True) or now - real[5] > 30:
                continue
            rx, ry = self.to_px(real[0], real[1])
            if abs(rx - px) + abs(ry - py) < 6:
                continue
            col = S.blend(S.SCOPE_IN, S.LIVE, 0.55)
            S.dashed_line(scr, S.blend(S.SCOPE_IN, S.LIVE, 0.35), (px, py), (rx, ry), 2, 4, 1)
            pygame.draw.polygon(scr, col, [(rx, ry - 5), (rx + 5, ry), (rx, ry + 5), (rx - 5, ry)], 1)
            if self.zoom >= 1.3:
                S.text(scr, f"real {int(real[2]) // 100:03d}", (rx + 8, ry - 6), col, 10, mono=True)

    def _draw_intent(self, a, px, py):
        scr = self.screen
        end = None
        if a.mode == "RTE" and a.route:
            prev = (px, py)
            for f in a.route[a.route_i:]:
                p = self.to_px(f.x, f.y)
                S.dashed_line(scr, S.ACCENT, prev, p, 2, 5, 2)
                lab = f.id + (" " + f.alt_text() if f.alt else "") + (f" {f.spd}K" if f.spd else "")
                S.text(scr, lab, (p[0] + 7, p[1] - 7), S.ACCENT, 11, mono=True)
                prev = p
            end = prev
        elif a.mode in ("DCT", "HOLD") and a.fix:
            end = self.to_px(a.fix.x, a.fix.y)
            S.dashed_line(scr, S.ACCENT, (px, py), end, 2, 5, 2)
        else:
            hr = math.radians(a.tgt_hdg)
            L = 8 * self.scale()
            end = (int(px + math.sin(hr) * L), int(py - math.cos(hr) * L))
            S.dashed_line(scr, S.ACCENT, (px, py), end, 2, 5, 2)
        if end and abs(a.tgt_alt - a.alt) > 150:
            lab = f"{int(a.tgt_alt) // 100:03d}"
            r = pygame.Rect(end[0] - 50, end[1] - 26, S.width(lab, 12, mono=True) + 14, 18)
            S.rrect(scr, r, S.SEL_BG, S.ACCENT, 4)
            S.text(scr, lab, r.center, S.ACCENT, 12, mono=True, anchor="center")
        if a.runway:
            pygame.draw.circle(scr, S.ACCENT, self.to_px(a.runway.thr_x, a.runway.thr_y), 6, 1)

    def draw_scope_overlays(self):
        scr, sim = self.screen, self.sim
        r = self.scope_rect()
        # conflict banner
        pairs = self.conflict_pairs()
        if pairs:
            d, a, b = pairs[0]
            msg = f"{a.callsign} / {b.callsign} · {d:.1f} NM · {int(abs(a.alt - b.alt)):,} FT"
            w = 30 + S.width("CONFLICT", 13, 700) + 12 + S.width(msg, 13, mono=True) + 12 + 60
            box = pygame.Rect(r.right - 14 - w, r.y + 14, w, 40)
            S.rrect(scr, box, S.ALARM_BG, S.ALARM_LINE, 10)
            S.icon(scr, "alert", (box.x + 18, box.centery), S.ALARM, 16)
            x = S.text(scr, "CONFLICT", (box.x + 32, box.centery), S.ALARM_TXT, 13, 700, anchor="midleft").right
            S.text(scr, msg, (x + 12, box.centery), (255, 210, 205), 13, mono=True, anchor="midleft")
            bt = pygame.Rect(box.right - 62, box.y + 6, 54, 28)
            S.button(scr, bt, "Select", danger=True)
            self.buttons.append((bt, lambda a=a: setattr(sim, "selected", a)))
        # legend
        x, y = r.x + 14, r.bottom - 22
        for lab, kind, col in (("Yours", "dot", S.TEXT), ("Handoff", "dot", S.ACCENT), ("Conflict", "dot", S.ALARM),
                               ("Live ADS-B", "dia", S.LIVE)):
            if kind == "dot":
                pygame.draw.circle(scr, col, (x + 5, y + 7), 4)
            else:
                pygame.draw.polygon(scr, col, [(x + 5, y + 2), (x + 10, y + 7), (x + 5, y + 12), (x, y + 7)], 1)
            x = S.text(scr, lab, (x + 14, y), S.MUTED, 12).right + 14
        if self.layers["rings"]:
            S.text(scr, "Range rings 10 NM", (x, y), S.MUTED, 12)
        if getattr(self, "_radar_img", None) is not None and self.layers["weather"]:
            from .radar import CREDIT
            S.text(scr, CREDIT, (r.right - 12, r.bottom - 20), S.FAINT, 11, anchor="topright")
        # paused
        if self.paused:
            S.chip(scr, (r.centerx - 70, r.y + 14), "PAUSED · F5 to resume", col=S.WARN, h=28, size=13)
        self.draw_lesson()

    def draw_lesson(self):
        les = self.sim.lesson
        if les is None:
            return
        r = self.scope_rect()
        lines = les.panel_lines(self.sim)
        w = min(600, r.w - 40)
        rows = []
        for txt, kind in lines:
            size = 15 if kind == "title" else 13
            for ln in self._wrap_px(txt, w - 28, size, 600 if kind in ("title", "now") else 400):
                rows.append((ln, kind, size))
        h = 18 + sum(22 if k == "title" else 19 for _, k, _ in rows)
        box = pygame.Rect(r.x + 14, r.y + 14, w, h)
        surf = pygame.Surface(box.size, pygame.SRCALPHA)
        pygame.draw.rect(surf, (*S.CARD, 238), surf.get_rect(), border_radius=10)
        self.screen.blit(surf, box.topleft)
        S.rrect(self.screen, box, None, S.ACCENT, 10)
        y = box.y + 10
        for ln, kind, size in rows:
            col = {"title": S.ACCENT, "done": S.FAINT, "now": S.TEXT, "hint": S.WARN, "text": S.TEXT2}.get(kind, S.TEXT2)
            S.text(self.screen, ln, (box.x + 14, y), col, size, 600 if kind in ("title", "now") else 400)
            y += 22 if kind == "title" else 19

    @staticmethod
    def _wrap_px(text, max_w, size=13, weight=400):
        out = []
        for para in str(text).split("\n"):
            line = ""
            for w in para.split(" "):
                cand = f"{line} {w}" if line else w
                if S.width(cand, size, weight) > max_w and line:
                    out.append(line)
                    line = w
                else:
                    line = cand
            out.append(line)
        return out

    # ----------------------------------------------------------------- right panel
    def draw_panel(self):
        scr, sim = self.screen, self.sim
        w, h = scr.get_size()
        pr = self.panel_rect()
        pw, x0, top, bottom = pr.w, pr.x, pr.y, pr.bottom
        pygame.draw.rect(scr, S.BAR, pr)
        if self.portrait():
            pygame.draw.line(scr, S.LINE, (x0, top), (pr.right, top))
        else:
            pygame.draw.line(scr, S.LINE, (x0, top), (x0, bottom))
        # tabs
        x = x0 + 12
        ty = top + 4
        tabs = (("strips", "Strips"), ("messages", "Messages"), ("weather", "Weather"), ("commands", "Commands"))
        pad = max(8, min(20, (pw - 24 - 12 - sum(S.width(lab, 13, 600) for _, lab in tabs)) // len(tabs)))
        for key, label in tabs:
            tw = S.width(label, 13, 600) + pad
            r = pygame.Rect(x, ty, tw, 36)
            on = self.tab == key
            S.text(scr, label, r.center, S.TEXT if on else S.MUTED, 13, 600 if on else 500, anchor="center")
            if on:
                pygame.draw.line(scr, S.ACCENT, (r.x, r.bottom - 1), (r.right, r.bottom - 1), 2)
            self.buttons.append((r, lambda k=key: setattr(self, "tab", k)))
            x += tw + 4
        pygame.draw.line(scr, S.LINE, (x0, ty + 37), (pr.right, ty + 37))
        sel = sim.selected if sim.selected is not None and not sim.selected.live else None
        sel_h = SEL_H if sel else 0
        area = pygame.Rect(x0 + 12, ty + 46, pw - 24, bottom - sel_h - (ty + 46) - 8)
        self.strip_rects = []
        scr.set_clip(area.inflate(4, 0))
        if self.tab == "strips":
            self._draw_strips(area)
        elif self.tab == "messages":
            self._draw_messages(area)
        elif self.tab == "commands":
            self.buttons.extend(self._draw_commands(scr, area, "cmd_scroll", popout_button=True))
        else:
            self._draw_weather_tab(area)
        scr.set_clip(None)
        if sel:
            self._draw_selected(pygame.Rect(x0, bottom - SEL_H, pw, SEL_H), sel)

    def _section(self, x, y, label, col):
        S.text(self.screen, label, (x, y), col, 11, 600)
        return y + 20

    def _draw_strips(self, area):
        scr, sim = self.screen, self.sim
        mine = [a for a in sim.aircraft if not a.live]
        incoming = [a for a in mine if a.state == INCOMING]
        ready = [a for a in mine if a.state == WAITING]
        own = sorted([a for a in mine if a.state == OWNED], key=lambda a: (0 if a.emer else 1, -a.conflict, a.uid))
        handed = [a for a in mine if a.state == HANDED][-3:]
        y = area.y - self.strip_scroll
        x, w = area.x, area.w
        pend = sim.pending() if sim.classic else []
        if pend:
            nxt = pend[0]
            left = max(0, int(nxt["t"] - sim.time))
            y = self._section(x, y, f"NEXT  {nxt['cs']} {nxt['kind']} in {left // 60}:{left % 60:02d}"
                              + (f"   +{len(pend) - 1} more soon" if len(pend) > 1 else ""), S.FAINT)
        if incoming:
            y = self._section(x, y, f"INCOMING · {len(incoming)}", S.ACCENT)
            for a in incoming:
                y = self._card_incoming(a, x, y, w) + 8
        if ready:
            y = self._section(x, y + 2, f"READY FOR RELEASE · {len(ready)}", S.ACCENT)
            for a in ready:
                y = self._card_ready(a, x, y, w) + 8
        y = self._section(x, y + 2, f"YOUR TRAFFIC · {len(own)}", S.MUTED)
        if not own:
            S.text(scr, "Nobody yet. Accept a handoff to start.", (x, y), S.FAINT, 12)
            y += 24
        for a in own:
            y = self._card_own(a, x, y, w) + 8
        if handed:
            y = self._section(x, y + 2, f"HANDED OFF · {len([a for a in mine if a.state == HANDED])}", S.FAINT)
            for a in handed:
                r = pygame.Rect(x, y, w, 34)
                S.rrect(scr, r, S.blend(S.BAR, S.CARD, 0.5), S.blend(S.BAR, S.CARD_LINE, 0.6), 10)
                to = (f"to {a.dest.id} tower" if a.kind == "ARR" and a.dest else
                      f"to Center via {a.exit_gate.id}" if a.exit_gate else "to Center")
                xx = S.text(scr, a.callsign, (r.x + 12, r.centery), S.FAINT, 13, 600, True, "midleft").right
                S.text(scr, f"{a.actype} · {to}", (xx + 8, r.centery), S.FAINT, 12, anchor="midleft")
                self.strip_rects.append((r, a))
                y += 40
        content = y + self.strip_scroll - area.y
        self.strip_scroll = max(0, min(self.strip_scroll, content - area.h + 20)) if content > area.h else 0

    def _card_header(self, a, r, extra_right=None):
        scr = self.screen
        name_col = S.ALARM_TXT if a.conflict == 2 or a.emer else S.TEXT
        xx = S.text(scr, a.callsign, (r.x + 12, r.y + 10), name_col, 14, 600, True).right
        xx = S.text(scr, a.actype, (xx + 8, r.y + 12), S.MUTED, 12).right
        tag = pygame.Rect(xx + 8, r.y + 12, S.width(a.kind, 10, 700) + 10, 17)
        S.rrect(scr, tag, S.TEXT2, None, 4)
        S.text(scr, a.kind, tag.center, S.BG, 10, 700, anchor="center")
        return tag.right

    def _card_incoming(self, a, x, y, w):
        scr, sim = self.screen, self.sim
        r = pygame.Rect(x, y, w, 60)
        S.rrect(scr, r, (14, 29, 38), (31, 85, 102) if a is not sim.selected else S.ACCENT, 10)
        right = self._card_header(a, r)
        frm = a.entry_gate.id if getattr(a, "entry_gate", None) is not None else ""
        what = (f"to {a.dest.id}" if a.kind == "ARR" and a.dest else
                f"exit {a.exit_gate.id}" if a.exit_gate else "")
        S.text(scr, S.fit(f"{what}{' · from ' + frm if frm else ''}", r.right - 90 - right - 8, 12),
               (right + 8, r.y + 12), S.MUTED, 12)
        bt = pygame.Rect(r.right - 80, r.y + 8, 70, 28)
        S.button(scr, bt, "Accept", primary=True)
        self.buttons.append((bt, lambda a=a: self.send(f"{a.callsign} ACC")))
        waited = max(0.0, sim.time - getattr(a, "offer_time", sim.time))
        bar = pygame.Rect(r.x + 12, r.bottom - 14, r.w - 24, 3)
        S.rrect(scr, bar, S.CARD_LINE, None, 2)
        frac = min(1.0, waited / 60.0)
        S.rrect(scr, pygame.Rect(bar.x, bar.y, int(bar.w * frac), 3), S.ALARM if frac >= 1 else S.ACCENT, None, 2)
        self.strip_rects.append((r, a))
        return r.bottom

    def _card_ready(self, a, x, y, w):
        scr, sim = self.screen, self.sim
        r = pygame.Rect(x, y, w, 56)
        S.rrect(scr, r, (14, 29, 38), (31, 85, 102) if a is not sim.selected else S.ACCENT, 10)
        right = self._card_header(a, r)
        S.text(scr, S.fit(f"{a.origin.id} RWY {a.origin.active.id}", r.right - 96 - right, 12),
               (right + 8, r.y + 12), S.MUTED, 12)
        if a.release_at is None:
            bt = pygame.Rect(r.right - 86, r.y + 8, 76, 28)
            S.button(scr, bt, "Release", primary=True)
            self.buttons.append((bt, lambda a=a: self.send(f"{a.callsign} REL")))
            note = "Waiting for your release (ENTER)"
        else:
            note = "Released · rolling"
        S.text(scr, note, (r.x + 12, r.y + 34), S.TEXT2, 12)
        self.strip_rects.append((r, a))
        return r.bottom

    def _card_own(self, a, x, y, w):
        scr, sim = self.screen, self.sim
        r = pygame.Rect(x, y, w, 76)
        if a.conflict == 2 or a.emer:
            fill, border = (26, 17, 18), (110, 38, 32)
        else:
            fill, border = S.CARD, S.CARD_LINE
        if a is sim.selected:
            border = S.ACCENT
        S.rrect(scr, r, fill, border, 10)
        right = self._card_header(a, r)
        if a.emer:
            left = max(0, int(a.emer["deadline"] - sim.time))
            st, col = f"{'MAYDAY' if a.emer['mayday'] else 'EMERGENCY'} {a.emer['kind']} {left // 60}:{left % 60:02d}", S.ALARM_TXT
        elif a.conflict == 2:
            st, col = "CONFLICT", S.ALARM_TXT
        elif a.established:
            st, col = f"ON FINAL {a.runway.id}" + (" · HAND OFF" if not sim.classic else ""), S.GOOD
        elif a.kind == "ARR" and a.dest:
            st, col = a.dest.id, S.TEXT2
        elif a.exit_gate:
            req = int(getattr(a, "exit_req", a.exit_gate.exit_alt) or 0) // 100
            st = f"{a.exit_gate.id} {req:03d}/{getattr(a, 'exit_spd', 0)}" if sim.classic else f"{a.exit_gate.id} {req:03d}+"
            col = S.TEXT2
        else:
            st, col = "", S.TEXT2
        S.text(scr, S.fit(st, r.right - 12 - right - 12, 11, 700), (r.right - 12, r.y + 13), col, 11, 700, anchor="topright")
        arrow = "↑" if a.tgt_alt > a.alt + 100 else "↓" if a.tgt_alt < a.alt - 100 else ""
        alt = f"{int(a.alt):,} {arrow} {int(a.tgt_alt):,}" if arrow else f"{int(a.alt):,} level"
        xx = S.text(scr, alt, (r.x + 12, r.y + 33), S.TEXT2, 12, mono=True).right
        xx = S.text(scr, f"H{int(a.hdg):03d}", (xx + 14, r.y + 33), S.TEXT2, 12, mono=True).right
        S.text(scr, f"{int(a.spd)} kt", (xx + 14, r.y + 33), S.TEXT2, 12, mono=True)
        chips = []
        if a.req:
            chips.append(("REQ " + a.req["text"].replace("REQUEST ", ""), S.WARN))
        if a.mode == "RTE" and a.route:
            chips.append((a.route_name + (" DVIA" if a.via == "D" else " CVIA" if a.via == "C" else ""), S.TEXT2))
        elif a.mode in ("DCT", "HOLD") and a.fix:
            chips.append((f"{'HOLD' if a.mode == 'HOLD' else 'DCT'} {a.fix.id}", S.TEXT2))
        else:
            chips.append((f"Heading {int(a.tgt_hdg):03d}", S.TEXT2))
        if a.runway and not a.established:
            chips.append((f"Cleared {a.runway.id}", S.GOOD))
        if a.expedite:
            chips.append(("Expedite", S.TEXT2))
        cx = r.x + 12
        for lab, col in chips:
            cw = S.width(lab, 11, 500) + 20
            if cx + cw > r.right - 8:
                break
            S.chip(scr, (cx, r.y + 50), lab, col=col, h=20, size=11)
            cx += cw + 6
        self.strip_rects.append((r, a))
        return r.bottom

    def command_sections(self):
        """Commands for the selected aircraft first (with its real values), then the full list."""
        a = self.sim.selected
        out = []
        if a is not None and not a.live:
            now = []
            cs = a.callsign
            if a.state == INCOMING:
                now.append(("ACC", "accept the handoff - it's waiting for you"))
            elif a.state == WAITING:
                now.append(("REL", "release it for take-off" if a.release_at is None else "already released"))
            elif a.state == OWNED:
                sugg = self.suggestions()
                if a.kind == "ARR" and a.dest:
                    rw = a.dest.active
                    if hasattr(rw, "faf_alt"):
                        now.append((f"D{rw.faf_alt // 100}", f"descend to {rw.faf_alt:,} ft - the final approach fix "
                                                              f"({rw.faf_id}) altitude"))
                        now.append((f"DCT {rw.if_id}", f"direct to {rw.if_id}, 5 NM before the final approach fix"))
                        now.append((f"H{int(round(rw.course - 30)) % 360 or 360:03d}",
                                    f"a 30-degree intercept for runway {rw.id}"))
                    now.append(("APP", f"cleared approach runway {rw.id} at {a.dest.id}"))
                else:
                    req = int(getattr(a, "exit_req", 0) or 0)
                    if req:
                        now.append((f"{'C' if req > a.alt else 'D'}{req // 100}", f"to {req:,} ft - what Center wants"))
                    if a.exit_gate is not None:
                        now.append((f"DCT {a.exit_gate.id}", f"direct to the exit, {a.exit_gate.id}"))
                    spd = getattr(a, "exit_spd", 0)
                    if spd:
                        now.append((f"S{spd}", f"speed {spd} - what Center wants"))
                    now.append(("HO", "hand off to Center within 5 NM of the exit"))
                known = {c for c, _ in now}
                for c in sugg:                      # e.g. a pilot's request
                    if c not in known:
                        now.insert(0, (c, "the pilot asked for this" if a.req else "suggested next step"))
                # suggested ones first, marked
                now = [(c, d + "  - next step") for c, d in now if c in sugg] + [(c, d) for c, d in now if c not in sugg]
            seen, uniq = set(), []
            for c, d in now:
                if c not in seen:
                    seen.add(c)
                    uniq.append((c, d))
            if uniq:
                out.append((f"FOR {cs} NOW", [(f"{cs} {c}", c, d) for c, d in uniq], True))
        prefix = f"{a.callsign} " if a is not None and not a.live else ""
        for title, items in COMMAND_GROUPS:
            out.append((title.upper(), [(prefix + ins if not ins.startswith("F") else "", shown, d)
                                        for ins, shown, d in items], False))
        return out

    def _draw_commands(self, surf, area, scroll_attr, popout_button=False):
        """Draw the command reference into surf; returns [(rect, callback)] for its clickable bits."""
        btns = []
        mouse = pygame.mouse.get_pos() if surf is self.screen else getattr(self, "_pop_mouse", (-1, -1))
        y = area.y - getattr(self, scroll_attr)
        if popout_button:
            label = "Close the pop-out" if self.popout is not None else "Pop out  ↗"
            b = pygame.Rect(area.right - S.width(label, 12, 500) - 20, y, S.width(label, 12, 500) + 20, 28)
            S.button(surf, b, label, hover=b.collidepoint(mouse))
            btns.append((b, self.toggle_popout))
            S.text(surf, "Click one to fill in the command line", (area.x, y + 7), S.FAINT, 11)
            y += 38
        for title, items, hot in self.command_sections():
            S.text(surf, title, (area.x, y), S.ACCENT if hot else S.MUTED, 11, 600)
            y += 20
            for ins, shown, desc in items:
                code = shown if not hot else ins.split(" ", 1)[1]
                cw = max(64, S.width(code, 12, 600, True) + 18)
                lines = self._wrap_px(desc, area.w - cw - 14, 12)[:2]
                rh = max(30, 10 + 16 * len(lines))
                r = pygame.Rect(area.x, y, area.w, rh)
                if ins and r.collidepoint(mouse):
                    S.rrect(surf, r, (22, 33, 46), None, 6)
                chip = pygame.Rect(area.x + 4, y + 4, cw, 22)
                S.rrect(surf, chip, (11, 42, 54) if hot else S.CHIP, S.ACCENT if hot else S.CHIP_LINE, 6)
                S.text(surf, code, chip.center, S.ACCENT, 12, 600, True, "center")
                for i, ln in enumerate(lines):
                    S.text(surf, ln, (chip.right + 10, y + 7 + i * 16), S.TEXT2, 12)
                if ins:
                    btns.append((r, lambda c=ins: self._fill_cmd(c)))
                y += rh + 2
            y += 8
        content = y + getattr(self, scroll_attr) - area.y
        if content <= area.h:
            setattr(self, scroll_attr, 0)
        else:
            setattr(self, scroll_attr, max(0, min(getattr(self, scroll_attr), content - area.h + 10)))
        return btns

    def _fill_cmd(self, c):
        self.text = c

    # ----------------------------------------------------------------- Commands pop-out window
    def toggle_popout(self):
        if self.popout is not None:
            self.close_popout()
            return
        try:
            from .display import desktop_size
            dh = desktop_size()[1]
            self.popout = pygame.Window("TRACON 2026 - Commands", (440, max(400, min(760, dh - 120))),
                                        resizable=True)
            try:
                self.popout.always_on_top = True
            except Exception:  # noqa: BLE001 - not every desktop supports it
                pass
            if self.tab == "commands":
                self.tab = "strips"
        except Exception as e:  # noqa: BLE001
            self.popout = None
            self.sim.say(f"Couldn't open a second window here ({str(e)[:60]}) - use the Commands tab", "yellow")

    def close_popout(self):
        if self.popout is not None:
            try:
                self.popout.destroy()
            except Exception:  # noqa: BLE001
                pass
        self.popout = None

    def is_popout_event(self, ev):
        """True if a mouse/window event belongs to the pop-out window (handled here)."""
        if self.popout is None:
            return False
        win = getattr(ev, "window", None)
        if ev.type == pygame.WINDOWCLOSE and win is self.popout:
            self.close_popout()
            return True
        if ev.type not in (pygame.MOUSEBUTTONDOWN, pygame.MOUSEBUTTONUP, pygame.MOUSEMOTION, pygame.MOUSEWHEEL):
            return False
        mine = (win is self.popout) if win is not None else self.popout.focused
        if not mine:
            return False
        if ev.type == pygame.MOUSEMOTION:
            self._pop_mouse = ev.pos
        elif ev.type == pygame.MOUSEWHEEL:
            self.pop_scroll = max(0, self.pop_scroll - ev.y * 40)
        elif ev.type == pygame.MOUSEBUTTONDOWN and ev.button == 1:
            self._pop_mouse = ev.pos
            for r, cb in self.pop_buttons:
                if r.collidepoint(ev.pos):
                    cb()
                    break
        return True

    def draw_popout(self):
        if self.popout is None:
            return
        try:
            surf = self.popout.get_surface()
        except Exception:  # noqa: BLE001
            self.popout = None
            return
        surf.fill(S.BAR)
        w, h = surf.get_size()
        S.logo(surf, (24, 24), 10)
        S.text(surf, "Commands", (44, 14), S.TEXT, 15, 700)
        sel = self.sim.selected
        S.text(surf, f"selected: {sel.callsign}" if sel is not None and not sel.live else "select an aircraft for "
               "its own list", (44, 34), S.MUTED, 11)
        pygame.draw.line(surf, S.LINE, (0, 52), (w, 52))
        area = pygame.Rect(12, 62, w - 24, h - 74)
        surf.set_clip(area.inflate(4, 0))
        self.pop_buttons = self._draw_commands(surf, area, "pop_scroll")
        surf.set_clip(None)
        try:
            self.popout.flip()
        except Exception:  # noqa: BLE001
            self.popout = None

    def _draw_messages(self, area):
        scr, sim = self.screen, self.sim
        y = area.bottom
        for _, msg, c in reversed(sim.log[-80:]):
            col = LOGCOL.get(c, S.TEXT2)
            mono = msg.startswith(("›", "‹"))
            lines = self._wrap_px(msg, area.w - 4, 12)
            y -= 17 * len(lines) + 4
            if y < area.y:
                break
            for i, ln in enumerate(lines):
                S.text(scr, ln, (area.x, y + i * 17), col, 12, 500 if mono else 400)

    def _draw_weather_tab(self, area):
        scr, sim = self.screen, self.sim
        x, y = area.x, area.y
        y = self._section(x, y, "SESSION", S.MUTED)
        for lab, val in (("Rules", sim.rules.title()), ("Weather", sim.weather.title()),
                         ("Pilots", sim.pilots.title()), ("Emergencies", sim.emergencies.title()),
                         ("Equipment", sim.equipment.title()), ("Mode", sim.mode)):
            S.text(scr, lab, (x, y), S.MUTED, 12)
            S.text(scr, val, (x + 120, y), S.TEXT, 12, 600)
            y += 20
        y = self._section(x, y + 10, "WIND", S.MUTED)
        wd, wsp = getattr(sim, "wind", (None, 0))
        S.text(scr, "Calm" if not wsp else f"From {int(wd):03d}° at {int(wsp)} kt" if wd is not None else f"Variable {int(wsp)} kt",
               (x, y), S.TEXT, 13, 600)
        y += 20
        if self.wx_line:
            for ln in self._wrap_px(self.wx_line, area.w, 12):
                S.text(scr, ln, (x, y), S.MUTED, 12)
                y += 17
        y = self._section(x, y + 10, "AIRPORTS" + (" · LIVE METAR" if getattr(sim, "metar", None) else ""), S.MUTED)
        from .weather import describe
        for ap in sim.airspace.airports:
            closed = ap.id in sim.closed
            obs = getattr(sim, "metar", {}).get(ap.id)
            S.text(scr, ap.id, (x, y), S.TEXT2, 12, 600, True)
            S.text(scr, "CLOSED" if closed else f"RWY {ap.active.id}", (x + 58, y), S.ALARM_TXT if closed else S.TEXT, 12, 600)
            if obs:
                cat = obs["category"]
                pill = pygame.Rect(area.right - S.width(cat, 10, 700) - 12, y, S.width(cat, 10, 700) + 12, 16)
                S.rrect(scr, pill, CAT_COL.get(cat, S.MUTED), None, 4)
                S.text(scr, cat, pill.center, S.BG, 10, 700, anchor="center")
                y += 18
                for ln in self._wrap_px(describe(obs).rsplit(" - ", 1)[0], area.w - 10, 11)[:2]:
                    S.text(scr, ln, (x + 10, y), S.MUTED, 11)
                    y += 15
                y += 4
            else:
                y += 20
            if y > area.bottom - 40:
                break
        rd = getattr(sim, "radar", None)
        if rd is not None:
            y = self._section(x, y + 8, "RADAR", S.MUTED)
            S.text(scr, rd.status if self.layers["weather"] else "off (weather layer)", (x, y), S.TEXT2, 12)
            y += 17
            from .radar import CREDIT
            S.text(scr, CREDIT, (x, y), S.FAINT, 11)
            y += 17
        if sim.storms:
            y = self._section(x, y + 10, f"STORM CELLS · {len(sim.storms)}", S.WARN)
            S.text(scr, "Pilots will ask to deviate around them (DEV).", (x, y), S.MUTED, 12)

    def _draw_selected(self, r, a):
        scr = self.screen
        pygame.draw.rect(scr, (15, 21, 29), r)
        pygame.draw.line(scr, S.LINE, r.topleft, r.topright)
        x, y = r.x + 12, r.y + 12
        xx = S.text(scr, a.callsign, (x, y), S.ACCENT, 16, 600, True).right
        words = radio.callsign_words(a.callsign).title()
        frm = a.origin.id if getattr(a, "origin", None) is not None else ""
        to = a.dest.id if a.kind == "ARR" and a.dest else (a.exit_gate.id if a.exit_gate else "")
        S.text(scr, S.fit(f"{words} · {a.actype} · {frm + ' → ' if frm else ''}{to}", r.right - 12 - xx - 10, 12),
               (xx + 10, y + 3), S.MUTED, 12)
        y += 28
        prof = pygame.Rect(x, y, r.w - 24, 74)
        self._draw_profile(prof, a)
        y = prof.bottom + 10
        acts = [("Heading", lambda: self.prefill("H")), ("Altitude", lambda: self.prefill("D" if a.kind == "ARR" else "C")),
                ("Speed", lambda: self.prefill("S"))]
        if a.state == INCOMING:
            acts.insert(0, ("Accept", lambda: self.send(f"{a.callsign} ACC")))
        elif a.state == WAITING:
            acts = [("Release", lambda: self.send(f"{a.callsign} REL"))] if a.release_at is None else []
        else:
            if a.kind == "ARR" or a.emer:
                acts.append(("Approach", lambda: self.send(f"{a.callsign} APP")))
            acts.append(("Hand off", lambda: self.send(f"{a.callsign} HO")))
        bx = x
        for lab, cb in acts:
            bw = S.width(lab, 12, 500) + 18
            if bx + bw > r.right - 8:
                break
            b = pygame.Rect(bx, y, bw, 32)
            S.button(scr, b, lab, primary=lab in ("Accept", "Release"),
                     hover=b.collidepoint(pygame.mouse.get_pos()))
            self.buttons.append((b, cb))
            bx += bw + 6
        if a.state == WAITING and a.release_at is not None:
            S.text(scr, "Released - it will call you airborne shortly", (x, y + 8), S.TEXT2, 12)
        else:
            S.text(scr, S.fit("Heading, Altitude and Speed fill in the command line - finish it, press ENTER",
                              r.w - 24, 11), (x, y + 40), S.FAINT, 11)

    def _draw_profile(self, r, a):
        """Vertical profile: arrivals vs the glide path to the runway, others vs their target altitude."""
        scr = self.screen
        S.rrect(scr, r, (11, 17, 24), S.CARD_LINE, 8)
        rw = a.runway or (a.dest.active if a.kind == "ARR" and a.dest else None)
        if rw is not None and a.state != WAITING:
            along, xtk = a.loc_geometry(rw)
            span = max(12.0, min(40.0, along + 4))
            top_alt = max(3000.0, a.alt + 1000, rw.airport.elev + span * 318)

            def P(d, alt):
                return (r.right - 18 - (d / span) * (r.w - 40), r.bottom - 10 - (alt - rw.airport.elev) / (top_alt - rw.airport.elev) * (r.h - 22))
            S.dashed_line(scr, S.GOOD, P(span, rw.airport.elev + span * 318), P(0, rw.airport.elev), 4, 4, 1)
            pygame.draw.line(scr, S.TEXT, (r.right - 18, r.bottom - 10), (r.right - 6, r.bottom - 10), 3)
            if hasattr(rw, "faf_dist"):
                fx, fy = P(rw.faf_dist, rw.faf_alt)
                pygame.draw.line(scr, S.FIX, (fx, fy - 5), (fx, fy + 5), 1)
                S.text(scr, rw.faf_id, (fx, fy + 6), S.FAINT, 10, anchor="midtop")
            d = max(0.0, min(span, along))
            ax, ay = P(d, a.alt)
            pygame.draw.circle(scr, S.ACCENT, (int(ax), int(ay)), 5)
            gs = rw.airport.elev + max(0.0, along) * 318
            diff = int(a.alt - gs)
            note = "on the glide path" if abs(diff) < 150 else f"{abs(diff):,} ft {'high' if diff > 0 else 'low'}"
            if along > span or along < 0:
                note = f"{along:.0f} NM from the runway"
            S.text(scr, note, (r.right - 10, r.y + 6), S.ACCENT_SOFT, 11, mono=True, anchor="topright")
            S.text(scr, f"Profile to RWY {rw.id} {rw.airport.id}", (r.x + 10, r.bottom - 18), S.MUTED, 11)
        else:
            top = max(a.alt, a.tgt_alt, getattr(a, "exit_req", 0) or 0, 1000) * 1.2

            def Y(alt):
                return r.bottom - 12 - alt / top * (r.h - 24)
            S.dashed_line(scr, S.GOOD, (r.x + 10, Y(a.tgt_alt)), (r.right - 10, Y(a.tgt_alt)), 4, 4, 1)
            S.text(scr, f"assigned {int(a.tgt_alt):,}", (r.right - 10, Y(a.tgt_alt) - 15), S.GOOD, 11, mono=True, anchor="topright")
            req = getattr(a, "exit_req", 0)
            if req and req != a.tgt_alt:
                S.dashed_line(scr, S.WARN, (r.x + 10, Y(req)), (r.right - 10, Y(req)), 2, 4, 1)
                S.text(scr, f"Center wants {req:,}", (r.right - 10, Y(req) + 2), S.WARN, 11, mono=True, anchor="topright")
            pygame.draw.circle(scr, S.ACCENT, (r.x + 40, int(Y(a.alt))), 5)
            S.text(scr, f"{int(a.alt):,} ft", (r.x + 52, int(Y(a.alt)) - 8), S.ACCENT_SOFT, 11, mono=True)
            S.text(scr, "Altitude", (r.x + 10, r.y + 6), S.MUTED, 11)

    # ----------------------------------------------------------------- command bar
    def preview(self):
        """('ok', [phrases]) or ('err', message) for what's typed, without sending it."""
        t = self.text.strip()
        if not t:
            return None
        try:
            ac, acts = commands.parse(self.sim, t, self.sim.selected)
        except commands.CommandError as e:
            return ("err", str(e))
        out = []
        for verb, arg in acts:
            if verb == "HDG":
                h, d = arg
                out.append(f"{'turn left ' if d < 0 else 'turn right ' if d > 0 else ''}heading {h:03d}")
            elif verb == "ALT":
                out.append(f"{'climb' if arg > ac.alt else 'descend'} {arg:,}")
            elif verb == "SPD":
                out.append(f"speed {arg}")
            elif verb == "DCT":
                out.append(f"direct {arg.id}")
            elif verb == "HOLD":
                out.append(f"hold at {arg.id}")
            elif verb == "APP":
                rw, kind = arg
                out.append(f"cleared {kind + ' ' if kind and kind not in ('APP', 'VIS') else ''}approach {rw.id}"
                           + (f" {rw.airport.id}" if ac.dest is None or rw.airport is not ac.dest else ""))
            elif verb == "HO":
                out.append("hand off")
            elif verb == "ACC":
                out.append("release" if ac.state == WAITING else "accept")
            elif verb == "EXP":
                out.append("expedite")
            elif verb == "GA":
                out.append("go around")
            elif verb == "RTE":
                out.append("resume route")
            elif verb == "VIA":
                out.append("descend via" if arg == "D" else "climb via")
            elif verb == "DB":
                out.append(f"move tag {arg}")
        return ("ok", [ac.callsign] + out)

    def suggestions(self):
        sim = self.sim
        a = sim.selected
        if a is None or a.live:
            return []
        if a.state == INCOMING:
            return ["ACC"]
        if a.state == WAITING:
            return ["REL"] if a.release_at is None else []
        if a.state != OWNED:
            return []
        out = []
        if a.req:
            r = a.req
            if r["kind"] == "DCT":
                out.append(f"DCT {r['value']}")
            elif r["kind"] == "ALT":
                out.append(f"{'C' if r['value'] > a.alt else 'D'}{r['value'] // 100}")
            elif r["kind"] == "DEV":
                out.append(f"H{int(r['value']) % 360 or 360:03d}")
        if a.kind == "ARR" and a.dest:
            rw = a.dest.active
            if hasattr(rw, "faf_alt") and abs(a.tgt_alt - rw.faf_alt) > 100:
                out.append(f"D{rw.faf_alt // 100}")
            if hasattr(rw, "if_id") and rw.if_id in sim.airspace.fixes and not (a.fix and a.fix.id == rw.if_id):
                out.append(f"DCT {rw.if_id}")
            if sim._tower_check(a, rw) is None:
                out.append("APP")
            if a.tgt_spd > 210 and a.cruise >= 200:
                out.append("S210")
        else:
            req = getattr(a, "exit_req", 0)
            if req and abs(a.tgt_alt - req) > 100:
                out.append(f"{'C' if req > a.alt else 'D'}{req // 100}")
            g = a.exit_gate
            if g and g.id in sim.airspace.fixes and not (a.mode == "DCT" and a.fix is g):
                out.append(f"DCT {g.id}")
            spd = getattr(a, "exit_spd", 0)
            if spd and abs(a.tgt_spd - spd) > 10 and a.cruise >= 200:
                out.append(f"S{spd}")
            if g and sim.exit_dist(a) < 5:
                out.append("HO")
        return out[:4]

    def draw_cmd(self):
        scr, sim = self.screen, self.sim
        w, h = scr.get_size()
        r = pygame.Rect(0, h - CMD_H, w, CMD_H)
        pygame.draw.rect(scr, S.BAR, r)
        pygame.draw.line(scr, S.LINE, r.topleft, r.topright)
        right_w = min(PANEL_W, self.panel_w()) - 20
        field = pygame.Rect(16, r.y + 8, w - 32 - right_w - 14, 36)
        self.cmd_field = field
        S.rrect(scr, field, S.FIELD, S.FIELD_LINE, 9)
        from . import osk
        if osk.supported():
            kb = pygame.Rect(field.right - 40, field.y + 4, 34, field.h - 8)
            S.rrect(scr, kb, S.ACCENT if self.osk_open else S.CHIP, S.CHIP_LINE, 6)
            S.icon(scr, "keyboard", kb.center, S.ACCENT_DK if self.osk_open else S.TEXT2, 16)
            self.buttons.append((kb, self.toggle_keyboard))
            field = pygame.Rect(field.x, field.y, field.w - 44, field.h)     # text and hints stop before it
        S.text(scr, "›", (field.x + 12, field.centery), S.ACCENT, 16, mono=True, anchor="midleft")
        sel = sim.selected
        cursor = "▏" if int(time.time() * 2) % 2 else " "
        shown = self.text if self.text else ""
        xx = field.x + 30
        if not shown and sel is not None and not sel.live:
            how = "type a command (or hold V and say it)" if self.listener else "type a command"
            S.text(scr, S.fit(f"{sel.callsign} selected - {how}, e.g. H270 D50 S210", field.right - 110 - xx, 14, mono=True),
                   (xx, field.centery),
                   S.FAINT, 14, mono=True, anchor="midleft")
        else:
            rr = S.text(scr, S.fit(shown, field.w - 160, 14, mono=True) + cursor, (xx, field.centery), S.TEXT, 14,
                        mono=True, anchor="midleft")
            if not shown:
                hint = "TAB selects the next aircraft · F1 commands" + (" · hold V to talk" if self.listener else "")
                S.text(scr, S.fit(hint, field.right - 110 - (rr.right + 8), 13), (rr.right + 8, field.centery),
                       S.FAINT, 13, anchor="midleft")
        S.text(scr, "Enter to send", (field.right - 12, field.centery), S.MUTED, 11, anchor="midright")
        y2 = field.bottom + 8
        x = 16
        pv = self.preview()
        vl = self.voice_line()
        if vl:
            kind, msg, cmd = vl
            if kind == "rec":
                pulse = 0.5 + 0.5 * abs(((time.time() * 2) % 2) - 1)
                pygame.draw.circle(scr, (int(200 + 55 * pulse), 60, 60), (x + 6, y2 + 10), 6)
                x += 18
                lv = pygame.Rect(x, y2 + 6, 90, 8)
                pygame.draw.rect(scr, S.FIELD_LINE, lv, border_radius=4)
                pygame.draw.rect(scr, S.ACCENT, (lv.x, lv.y, int(lv.w * self.listener.level), lv.h), border_radius=4)
                x = lv.right + 10
            col = {"rec": S.TEXT, "busy": S.TEXT2, "ok": S.TEXT2, "warn": S.ALARM_TXT}[kind]
            x = S.text(scr, S.fit(msg, field.w - 300, 12), (x, y2 + 2), col, 12).right + 10
            if cmd:
                x = S.text(scr, "Reads as:", (x, y2 + 2), S.TEXT2, 12).right + 8
                S.chip(scr, (x, y2), cmd, col=S.ACCENT, h=20, size=11, mono=True)
        elif pv and pv[0] == "err":
            S.text(scr, "?? " + pv[1], (x, y2 + 2), S.ALARM_TXT, 12)
        else:
            if pv:
                x = S.text(scr, "Reads as:", (x, y2 + 2), S.TEXT2, 12).right + 8
                for ph in pv[1][1:]:
                    if x > field.right - 260:
                        break
                    x = S.chip(scr, (x, y2), ph, h=20, size=11).right + 6
                x += 10
            sug = self.suggestions()
            if sug:
                x = S.text(scr, "Suggestions:", (x, y2 + 2), S.MUTED, 12).right + 8
                for sgg in sug:
                    if x > field.right - 60:
                        break
                    cr = S.chip(scr, (x, y2), sgg, col=S.ACCENT, h=20, size=11, mono=True)
                    self.buttons.append((cr, lambda c=sgg: self._add_cmd(c)))
                    x = cr.right + 6
        # last radio transmission
        last = next((m for _, m, _ in reversed(sim.log) if m.startswith(("›", "‹"))), "")
        rx = w - 16 - right_w
        if last:
            lines = self._wrap_px(last[2:], right_w - 10, 12)[:3]
            ty = r.y + (CMD_H - 17 * len(lines)) // 2
            for i, ln in enumerate(lines):
                S.text(scr, ln, (rx, ty + i * 17), S.ACCENT if i == 0 and last.startswith("›") else S.TEXT2, 12)
        else:
            S.text(scr, "Radio is quiet", (rx, r.centery), S.FAINT, 12, anchor="midleft")

    def _add_cmd(self, c):
        sel = self.sim.selected
        if not self.text.strip() and sel is not None:
            self.text = f"{sel.callsign} {c}"
        else:
            self.text = (self.text.rstrip() + " " + c).strip()

    # ----------------------------------------------------------------- overlays
    def draw_help(self):
        scr = self.screen
        w, h = scr.get_size()
        shade = pygame.Surface((w, h), pygame.SRCALPHA)
        shade.fill((4, 6, 10, 170))
        scr.blit(shade, (0, 0))
        lines = HELP.split("\n")
        bw, bh = min(w - 40, 980), 34 + len(lines) * 19
        box = pygame.Rect((w - bw) // 2, (h - bh) // 2, bw, bh)
        S.rrect(scr, box, S.CARD, S.CARD_LINE, 12)
        for i, ln in enumerate(lines):
            col = S.ACCENT if ln[:1].isalpha() and ln.split(" ")[0].isupper() else S.TEXT2
            S.text(scr, ln, (box.x + 18, box.y + 16 + i * 19), col, 12, mono=True)

    def draw_over(self):
        sim, scr = self.sim, self.screen
        w, h = scr.get_size()
        shade = pygame.Surface((w, h), pygame.SRCALPHA)
        shade.fill((4, 6, 10, 170))
        scr.blit(shade, (0, 0))
        box = pygame.Rect(w // 2 - 340, h // 2 - 190, 680, 380)
        S.rrect(scr, box, S.CARD, S.CARD_LINE, 14)
        st = sim.stats
        cx = box.centerx
        y = box.y + 26
        good = "COMPLETE" in sim.over_reason or "HANDLED" in sim.over_reason
        S.text(scr, sim.over_reason, (cx, y), S.GOOD if good else S.ALARM_TXT, 18, 700, anchor="midtop")
        y += 46
        S.text(scr, f"{sim.score:,}", (cx, y), S.TEXT, 40, 600, True, "midtop")
        y += 56
        rank = sim.rank()
        eff = f"  ·  {sim.efficiency():.0%} of the points available" if sim.classic else ""
        S.text(scr, rank + eff, (cx, y), S.ACCENT, 14, 600, anchor="midtop")
        y += 40
        rows = [("Arrivals landed", st["landed"]), ("Departures out", st["departed"]), ("Overflights", st["overflown"]),
                ("Separation errors", st["sep_errors"]), ("Near misses", st["near_miss"]), ("Go-arounds", st["go_arounds"]),
                ("Handoff errors", st["handoff_errors"]), ("Commands", st["commands"]), ("Midair", st["midair"])]
        for i, (lab, val) in enumerate(rows):
            col_x = box.x + 40 + (i % 3) * 210
            row_y = y + (i // 3) * 26
            S.text(scr, lab, (col_x, row_y), S.MUTED, 13)
            bad = lab in ("Separation errors", "Near misses", "Go-arounds", "Handoff errors", "Midair") and val
            S.text(scr, str(val), (col_x + 150, row_y), S.ALARM_TXT if bad else S.TEXT, 13, 700)
        y += 92
        if sim.no_record:
            S.text(scr, "Score not recorded (crash).", (cx, y), S.ALARM_TXT, 13, anchor="midtop")
        S.text(scr, "N = go again      ESC = menu", (cx, box.bottom - 34), S.TEXT2, 14, 500, anchor="midtop")
