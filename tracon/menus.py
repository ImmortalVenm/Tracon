"""Start screen and Settings (v1.4): drop-down lists instead of cycling, everything clickable.

start_screen(cfg, hooks) -> "play" | ("lesson", n) | "demo" | None (quit)
settings_screen(cfg, hooks)
hooks: dict with save(cfg), faa_update(cfg, progress=...), chart_update(cfg, progress=...)
"""
import json

import pygame

from . import __version__, options, paths
from . import style as S

ROW_H = 46


# ------------------------------------------------------------------ rows and the drop-down list
class Row:
    """One setting. kind: 'choice' (drop-down), 'text' (typed), 'action' (button), 'info' (read-only)."""

    def __init__(self, key, label, kind="choice", choices=None, desc="", get=None, set=None, action=None,
                 mask=False, numeric=False, value_text=None):
        self.key, self.label, self.kind = key, label, kind
        self.choices = choices or []
        self.desc = desc
        self._get, self._set = get, set
        self.action = action
        self.mask, self.numeric = mask, numeric
        self.value_text = value_text

    def get(self, cfg):
        return self._get(cfg) if self._get else cfg.get(self.key)

    def set(self, cfg, v):
        if self._set:
            self._set(cfg, v)
        else:
            cfg[self.key] = v

    def shown(self, cfg):
        if self.value_text:
            return self.value_text(cfg)
        v = self.get(cfg)
        if self.kind == "text":
            s = str(v if v is not None else "")
            return ("•" * min(16, len(s))) if (self.mask and s) else (s or "(not set)")
        if self.kind == "choice":
            return options.label(self.choices, v)
        return "" if v is None else str(v)

    def note(self, cfg):
        if self.kind == "choice":
            v = self.get(cfg)
            for cv, _, d in self.choices:
                if cv == v and d:
                    return d
        return self.desc


class Form:
    """A list of rows drawn in a card, with one open drop-down or one text field being edited at a time."""

    def __init__(self, cfg, rows):
        self.cfg = cfg
        self.rows = rows
        self.focus = 0
        self.open = None          # index of the row whose drop-down is open
        self.hi = 0               # highlighted option in the open list
        self.list_scroll = 0
        self.edit = None          # index of the text row being edited
        self.buf = ""
        self.rects = []           # (rect, row index)
        self.list_rects = []      # (rect, option index)
        self.list_box = None

    # -- events: returns True if the event was used
    def handle(self, ev):
        if self.edit is not None:
            row = self.rows[self.edit]
            if ev.type == pygame.TEXTINPUT:
                if not row.numeric or ev.text.isdigit():
                    self.buf += ev.text
                return True
            if ev.type == pygame.KEYDOWN:
                if ev.key in (pygame.K_RETURN, pygame.K_KP_ENTER):
                    val = self.buf.strip()
                    if val or row.mask:            # empty = keep the old value (a token can be cleared with a space)
                        if row.numeric:
                            val = int(val) if val.isdigit() else row.get(self.cfg)
                        row.set(self.cfg, val)
                    self.edit = None
                elif ev.key == pygame.K_ESCAPE:
                    self.edit = None
                elif ev.key == pygame.K_BACKSPACE:
                    self.buf = self.buf[:-1]
                return True
            if ev.type == pygame.MOUSEBUTTONDOWN and ev.button == 1:
                self.edit = None            # click elsewhere: cancel, then let the click through
            else:
                return ev.type in (pygame.KEYUP, pygame.TEXTINPUT)
        if self.open is not None:
            row = self.rows[self.open]
            n = len(row.choices)
            if ev.type == pygame.KEYDOWN:
                if ev.key == pygame.K_UP:
                    self.hi = (self.hi - 1) % n
                elif ev.key == pygame.K_DOWN:
                    self.hi = (self.hi + 1) % n
                elif ev.key in (pygame.K_RETURN, pygame.K_KP_ENTER, pygame.K_SPACE):
                    row.set(self.cfg, row.choices[self.hi][0])
                    self.open = None
                elif ev.key == pygame.K_ESCAPE:
                    self.open = None
                return True
            if ev.type == pygame.MOUSEWHEEL:
                self.list_scroll = max(0, self.list_scroll - ev.y)
                return True
            if ev.type == pygame.MOUSEMOTION:
                for r, i in self.list_rects:
                    if r.collidepoint(ev.pos):
                        self.hi = i
                return True
            if ev.type == pygame.MOUSEBUTTONDOWN and ev.button == 1:
                for r, i in self.list_rects:
                    if r.collidepoint(ev.pos):
                        row.set(self.cfg, row.choices[i][0])
                        self.open = None
                        return True
                self.open = None            # click outside closes the list
                return True
            return ev.type in (pygame.KEYUP, pygame.TEXTINPUT)
        if ev.type == pygame.MOUSEBUTTONDOWN and ev.button == 1:
            for r, i in self.rects:
                if r.collidepoint(ev.pos):
                    self.focus = i
                    self.activate(i)
                    return True
        if ev.type == pygame.KEYDOWN and self.rows:
            if ev.key == pygame.K_UP:
                self.focus = (self.focus - 1) % len(self.rows)
                return True
            if ev.key == pygame.K_DOWN:
                self.focus = (self.focus + 1) % len(self.rows)
                return True
            if ev.key in (pygame.K_LEFT, pygame.K_RIGHT) and self.rows[self.focus].kind == "choice":
                row = self.rows[self.focus]
                vals = [c[0] for c in row.choices]
                cur = row.get(self.cfg)
                i = vals.index(cur) if cur in vals else 0
                row.set(self.cfg, vals[(i + (1 if ev.key == pygame.K_RIGHT else -1)) % len(vals)])
                return True
            if ev.key in (pygame.K_RETURN, pygame.K_KP_ENTER, pygame.K_SPACE) and self.focus is not None:
                self.activate(self.focus)
                return True
        return False

    def activate(self, i):
        row = self.rows[i]
        if row.kind == "choice":
            self.open = i
            vals = [c[0] for c in row.choices]
            cur = row.get(self.cfg)
            self.hi = vals.index(cur) if cur in vals else 0
            self.list_scroll = 0
        elif row.kind == "text":
            self.edit = i
            self.buf = ""                          # start empty; the old value shows faintly until you type
        elif row.kind == "action" and row.action:
            row.action(self.cfg)

    # -- drawing
    def draw(self, scr, x, y, w, max_h=None):
        """Draw the rows in a card at (x, y). Returns the card's bottom."""
        self.rects = []
        rows_h = len(self.rows) * ROW_H + 12
        visible_rows = self.rows
        box = pygame.Rect(x, y, w, rows_h)
        S.rrect(scr, box, S.CARD, S.CARD_LINE, 12)
        mouse = pygame.mouse.get_pos()
        yy = y + 6
        val_w = min(300, int(w * 0.48))
        for i, row in enumerate(visible_rows):
            rr = pygame.Rect(x + 6, yy, w - 12, ROW_H - 2)
            hover = rr.collidepoint(mouse) and self.open is None
            if i == self.focus or hover:
                S.rrect(scr, rr, (22, 33, 46), S.ACCENT if i == self.focus and self.open is None else None, 8)
            S.text(scr, row.label, (rr.x + 12, rr.y + 5), S.TEXT, 13, 600)
            S.text(scr, S.fit(row.note(self.cfg), rr.w - val_w - 40, 11), (rr.x + 12, rr.y + 24), S.MUTED, 11)
            vb = pygame.Rect(rr.right - val_w - 6, rr.y + 7, val_w, ROW_H - 16)
            if row.kind == "action":
                S.button(scr, vb, row.shown(self.cfg) or "Go", hover=vb.collidepoint(mouse))
            elif row.kind == "info":
                S.text(scr, S.fit(row.shown(self.cfg), val_w - 10, 12), (vb.right - 8, vb.centery), S.TEXT2, 12,
                       anchor="midright")
            else:
                editing = self.edit == i
                S.rrect(scr, vb, S.FIELD if editing else S.CHIP, S.ACCENT if editing or self.open == i else S.CHIP_LINE, 8)
                txt = (self.buf + "|") if editing else row.shown(self.cfg)
                r_txt = S.text(scr, S.fit(txt, val_w - 34, 13, 500), (vb.x + 10, vb.centery),
                               S.TEXT if editing else S.ACCENT, 13, 500, anchor="midleft")
                if editing and not self.buf:
                    hint = "type a new value, ENTER to save, ESC to cancel" if row.mask else \
                        f"was {row.shown(self.cfg)} - type, ENTER saves, ESC cancels"
                    S.text(scr, S.fit(hint, val_w - 40, 11), (r_txt.right + 6, vb.centery), S.FAINT, 11, anchor="midleft")
                if row.kind == "choice":
                    cx, cy = vb.right - 14, vb.centery
                    pygame.draw.polygon(scr, S.MUTED, [(cx - 5, cy - 2), (cx + 5, cy - 2), (cx, cy + 4)])
                elif not editing:
                    S.text(scr, "edit", (vb.right - 10, vb.centery), S.FAINT, 11, anchor="midright")
            self.rects.append((rr, i))
            yy += ROW_H
        return box.bottom

    def draw_list(self, scr):
        """The open drop-down, drawn last so it sits on top of everything."""
        self.list_rects = []
        self.list_box = None
        if self.open is None:
            return
        row = self.rows[self.open]
        rr = next((r for r, i in self.rects if i == self.open), None)
        if rr is None:
            return
        sw, sh = scr.get_size()
        item_h = 40
        val_w = max(340, min(520, rr.w // 2 + 120))
        n = len(row.choices)
        max_items = max(3, min(n, (sh - 40) // item_h))
        self.list_scroll = max(0, min(self.list_scroll, n - max_items))
        if self.hi < self.list_scroll:
            self.list_scroll = self.hi
        elif self.hi >= self.list_scroll + max_items:
            self.list_scroll = self.hi - max_items + 1
        h = max_items * item_h + 8
        x = min(rr.right - val_w, sw - val_w - 10)
        y = rr.bottom + 2
        if y + h > sh - 10:
            y = max(10, rr.y - h - 2)
        box = pygame.Rect(x, y, val_w, h)
        shadow = box.move(0, 6)
        S.rrect(scr, shadow, (3, 5, 8), None, 12)
        S.rrect(scr, box, (16, 24, 34), S.ACCENT, 12)
        cur = row.get(self.cfg)
        for k in range(max_items):
            i = self.list_scroll + k
            if i >= n:
                break
            v, lab, desc = row.choices[i]
            ir = pygame.Rect(box.x + 4, box.y + 4 + k * item_h, box.w - 8, item_h - 2)
            if i == self.hi:
                S.rrect(scr, ir, (24, 44, 60), None, 8)
            if v == cur:
                pygame.draw.circle(scr, S.ACCENT, (ir.x + 14, ir.centery), 4)
            S.text(scr, S.fit(lab, ir.w - 40, 13, 600), (ir.x + 28, ir.y + 4 if desc else ir.centery - 8), S.TEXT, 13, 600)
            if desc:
                S.text(scr, S.fit(desc, ir.w - 40, 11), (ir.x + 28, ir.y + 21), S.MUTED, 11)
            self.list_rects.append((ir, i))
        if n > max_items:
            S.text(scr, f"{self.list_scroll + 1}-{min(n, self.list_scroll + max_items)} of {n} · scroll",
                   (box.right - 10, box.bottom + 4), S.FAINT, 11, anchor="topright")
        self.list_box = box


# ------------------------------------------------------------------ helpers
def _airspace_name(cfg):
    try:
        with open(paths.resolve_airspace(cfg["airspace"]), "r", encoding="utf-8") as fh:
            return json.load(fh).get("name", "")
    except (OSError, json.JSONDecodeError, KeyError):
        return "?"


def _airspace_center(cfg):
    try:
        with open(paths.resolve_airspace(cfg["airspace"]), "r", encoding="utf-8") as fh:
            return tuple(json.load(fh)["center"])
    except (OSError, json.JSONDecodeError, KeyError):
        return None


def _header(scr, title, sub, x0):
    S.logo(scr, (x0 + 22, 56), 20)
    S.text(scr, title, (x0 + 56, 36), S.TEXT, 32, 700)
    S.text(scr, sub, (x0 + 58, 78), S.MUTED, 13)


def _progress_job(job, cfg, failed_help):
    """Run a download with a scrolling progress log (FAA data, chart)."""
    scr = pygame.display.get_surface()
    lines = []

    def prog(msg):
        lines.append(str(msg))
        scr.fill(S.BG)
        S.text(scr, "Working...", (40, 30), S.ACCENT, 18, 700)
        for j, ln in enumerate(lines[-24:]):
            S.text(scr, ln[:150], (40, 70 + j * 24), S.ALARM_TXT if ln.startswith("FAILED") else S.TEXT2, 14, mono=True)
        pygame.display.flip()
        pygame.event.pump()
    try:
        job(cfg, progress=prog)
        prog("Done - press any key")
    except Exception as e:  # noqa: BLE001
        prog(f"FAILED: {e}")
        for ln in failed_help:
            prog(ln)
        prog("Press any key")
    while True:
        e2 = pygame.event.wait()
        if e2.type in (pygame.KEYDOWN, pygame.MOUSEBUTTONDOWN, pygame.QUIT):
            return


def _chart_choices(cfg):
    from .charts import SECTIONALS, chart_for
    c = _airspace_center(cfg)
    auto = chart_for(c) if c else None
    return [("", f"Automatic ({auto or 'none covers this airport'})", "the FAA sectional that covers your airport")] + \
        [(n, n, "") for n in sorted(SECTIONALS)]


# ------------------------------------------------------------------ start screen
def start_screen(cfg, hooks):
    from . import screens
    scr = pygame.display.get_surface()
    clock = pygame.time.Clock()

    def pick_airport(c):
        screens.airport_picker(c)
        hooks["save"](c)
    rows = [
        Row("airspace", "Airport", "action", action=pick_airport,
            value_text=lambda c: _airspace_name(c)[:30] + "  ›",
            desc="Choose a sector, or type any US airport"),
        Row("traffic", "Traffic", choices=options.TRAFFIC),
        Row("level", "Difficulty", choices=options.difficulty()),
        Row("weather_mode", "Weather", choices=options.WEATHER),
        Row("rules", "Rules", choices=options.RULES),
    ]
    form = Form(cfg, rows)
    form.focus = None
    result = None
    buttons = []
    while result is None:
        for ev in pygame.event.get():
            if ev.type == pygame.QUIT:
                return None
            if ev.type == pygame.KEYDOWN and ev.key == pygame.K_ESCAPE and form.open is None and form.edit is None:
                if form.focus is not None:
                    form.focus = None
                    continue
                return None
            was_open = form.open is not None or form.edit is not None
            if form.handle(ev):
                hooks["save"](cfg)
                continue
            if was_open:
                continue
            if ev.type == pygame.MOUSEBUTTONDOWN and ev.button == 1:
                for r, act in buttons:
                    if r.collidepoint(ev.pos):
                        result = act()
                        break
            elif ev.type == pygame.KEYDOWN:
                k = ev.key
                if k in (pygame.K_RETURN, pygame.K_KP_ENTER):
                    result = "play"
                elif k == pygame.K_a:
                    pick_airport(cfg)
                elif k == pygame.K_l:
                    result = _lessons(cfg)
                elif k == pygame.K_p:
                    result = "demo"
                elif k == pygame.K_g:
                    result = _guide(cfg, hooks)
                elif k == pygame.K_s:
                    settings_screen(cfg, hooks)
                elif k == pygame.K_TAB:
                    form.focus = 0 if form.focus is None else (form.focus + 1) % len(rows)
            if result == "back":
                result = None
        scr.fill(S.BG)
        w, h = scr.get_size()
        cw = min(1120, w - 60)
        x0 = (w - cw) // 2
        _header(scr, "TRACON 2026", f"v{__version__}  ·  approach control radar simulator  ·  inspired by TRACON "
                                    "(Wesson International, 1988)", x0)
        left_w = int(cw * 0.6)
        y = 120
        S.text(scr, "PLAY", (x0, y), S.MUTED, 11, 600)
        bottom = form.draw(scr, x0, y + 20, left_w)
        buttons = []
        mouse = pygame.mouse.get_pos()
        b = pygame.Rect(x0, bottom + 16, left_w, 56)
        S.button(scr, b, "Start  ·  ENTER", primary=True, size=17, hover=b.collidepoint(mouse))
        buttons.append((b, lambda: "play"))
        tr = cfg.get("traffic", "live")
        hint = {"live": "Needs internet. Real traffic near your airport may be light - simulated aircraft fill in.",
                "live-watch": "Needs internet. Watch only: the score doesn't count.",
                "sdr": f"Your dump1090 at {cfg.get('sdr_host')} (Settings > Traffic & live data).",
                "sdr-watch": f"Your dump1090 at {cfg.get('sdr_host')} (Settings > Traffic & live data).",
                "sim": "Works offline.",
                "fr24": "Token " + ("set" if cfg.get("fr24_token") else "MISSING - add it in Settings")}.get(tr, "")
        if cfg.get("weather_mode", "real").startswith("real"):
            hint += "  Real weather needs internet too."
        S.text(scr, S.fit(hint, left_w, 12), (x0, b.bottom + 10), S.MUTED, 12)
        rx = x0 + left_w + 24
        rw = cw - left_w - 24
        y = 120
        S.text(scr, "LEARN", (rx, y), S.MUTED, 11, 600)
        y += 20
        card = pygame.Rect(rx, y, rw, 3 * 56 + 12)
        S.rrect(scr, card, S.CARD, S.CARD_LINE, 12)
        yy = y + 8
        for label, sub, key, act in (("Lessons", "six short lessons, step by step", "L", lambda: _lessons(cfg)),
                                     ("Watch the demo", "the computer works a shift", "P", lambda: "demo"),
                                     ("How-to guide", "how the game works, in 7 pages", "G", lambda: _guide(cfg, hooks))):
            r = pygame.Rect(rx + 6, yy, rw - 12, 52)
            if r.collidepoint(mouse):
                S.rrect(scr, r, (22, 33, 46), None, 8)
            badge = pygame.Rect(r.x + 10, r.y + 14, 26, 24)
            S.rrect(scr, badge, S.CHIP, S.CHIP_LINE, 6)
            S.text(scr, key, badge.center, S.ACCENT, 12, 600, True, "center")
            S.text(scr, label, (r.x + 48, r.y + 7), S.TEXT, 14, 600)
            S.text(scr, sub, (r.x + 48, r.y + 28), S.MUTED, 12)
            buttons.append((r, act))
            yy += 56
        y = card.bottom + 22
        S.text(scr, "SETTINGS", (rx, y), S.MUTED, 11, 600)
        y += 20
        r = pygame.Rect(rx, y, rw, 64)
        S.rrect(scr, r, (22, 33, 46) if r.collidepoint(mouse) else S.CARD, S.CARD_LINE, 12)
        badge = pygame.Rect(r.x + 16, r.y + 20, 26, 24)
        S.rrect(scr, badge, S.CHIP, S.CHIP_LINE, 6)
        S.text(scr, "S", badge.center, S.ACCENT, 12, 600, True, "center")
        S.text(scr, "Settings", (r.x + 54, r.y + 12), S.TEXT, 14, 600)
        S.text(scr, S.fit("live data, SDR, gameplay, display, sound, maps", rw - 70, 12), (r.x + 54, r.y + 34), S.MUTED, 12)
        buttons.append((r, lambda: (settings_screen(cfg, hooks), "back")[1]))
        y = r.bottom + 14
        q = pygame.Rect(rx, y, 120, 40)
        S.button(scr, q, "Quit  ·  ESC", hover=q.collidepoint(mouse))
        buttons.append((q, lambda: "quit"))
        S.text(scr, "TAB / arrows move · ENTER opens a list · click anything", (x0, h - 30), S.FAINT, 12)
        form.draw_list(scr)
        pygame.display.flip()
        clock.tick(30)
        if result == "quit":
            return None
    hooks["save"](cfg)
    return result


def _lessons(cfg):
    from . import screens
    choice = screens.lessons_menu()
    if choice == "demo":
        return "demo"
    return ("lesson", choice) if choice is not None else "back"


def _guide(cfg, hooks):
    from . import howto
    return "back" if howto.run(cfg, hooks["save"]) else "quit"


# ------------------------------------------------------------------ settings
def _wind_get(i):
    return lambda c: int((c.get("fallback_wind") or [300, 10])[i] or 0)


def _wind_set(i):
    def f(c, v):
        w = list(c.get("fallback_wind") or [300, 10])
        w[i] = v
        c["fallback_wind"] = w
    return f


def settings_tabs(cfg, hooks):
    def faa(c):
        _progress_job(hooks["faa_update"], c, [
            "You can download CIFP_YYMMDD.zip yourself from the FAA CIFP page and run:",
            "   python main.py --faa-update --cifp <path to the zip>"])

    def chart(c):
        _progress_job(hooks["chart_update"], c, [
            "You can download the GEO-TIFF zip from the FAA VFR charts page and run:",
            "   python main.py --chart-file <path to the zip>"])
    def voice_dl(c):
        if "voice_model" in hooks:
            _progress_job(hooks["voice_model"], c, [
                "Voice commands use the free Vosk model vosk-model-small-en-us-0.15 (alphacephei.com).",
                "If the download keeps failing, unzip it into ~/.tracon2026/voice/ yourself."])
    return [
        ("Traffic & live data", [
            Row("traffic", "Traffic", choices=options.TRAFFIC),
            Row("sdr_link", "SDR connection", choices=options.SDR_LINK),
            Row("sdr_host", "SDR computer address", "text", desc="the PC running dump1090, e.g. 192.168.1.50"),
            Row("sbs_port", "SBS port", "text", numeric=True, desc="usually 30003"),
            Row("http_port", "dump1090 web port", "text", numeric=True, desc="usually 8080"),
            Row("fr24_token", "Flightradar24 API token", "text", mask=True, desc="optional, paid; stored in config.json"),
            Row("fill_with_sim", "Fill quiet gaps with simulated aircraft", choices=options.ONOFF),
            Row("show_real_marker", "Show where live aircraft really are", choices=options.ONOFF,
                desc="a faint marker once you've taken one over (also a button on the left rail)"),
        ]),
        ("Gameplay", [
            Row("rules", "Rules", choices=options.RULES),
            Row("level", "Difficulty", choices=options.difficulty()),
            Row("traffic_count", "Aircraft per session (Classic)", choices=options.COUNT),
            Row("traffic_minutes", "Arriving over", choices=options.MINUTES),
            Row("shift_minutes", "Shift length (live traffic / Relaxed)", choices=options.SHIFT),
            Row("pilots", "Pilots", choices=options.PILOTS),
            Row("emergencies", "Emergencies", choices=options.EMERGENCIES),
            Row("equipment", "Radar equipment", choices=options.EQUIPMENT),
            Row("show_howto", "Show the how-to guide at start", choices=options.ONOFF),
        ]),
        ("Weather", [
            Row("weather_mode", "Weather", choices=options.WEATHER),
            Row("radar_overlay", "Real rain radar on the scope", choices=options.ONOFF,
                desc="US only; with real weather. " + "Radar: NWS NEXRAD via Iowa Environmental Mesonet"),
            Row("wind_dir", "Simulated wind from", choices=options.WIND_DIR, get=_wind_get(0), set=_wind_set(0),
                desc="used with simulated weather, or when offline"),
            Row("wind_spd", "Simulated wind speed", choices=options.WIND_SPD, get=_wind_get(1), set=_wind_set(1)),
        ]),
        ("Display", [
            Row("window", "Window size", choices=options.WINDOW,
                get=lambda c: c.get("window") if c.get("window") == "fit" else tuple(c.get("window", "fit")),
                set=lambda c, v: c.__setitem__("window", v if v == "fit" else list(v)),
                desc="applies next time TRACON starts; it never opens bigger than your screen"),
            Row("fullscreen", "Start full screen", choices=options.ONOFF, desc="F11 switches in the game"),
            Row("dpi", "Windows display scaling", choices=options.DPI,
                desc="applies next time TRACON starts; pick 'enlarge' if text looks too small"),
            Row("map_detail", "Map detail at start", choices=options.DETAIL),
            Row("chart_backdrop", "Chart backdrop at start", choices=options.ONOFF),
        ]),
        ("Sound & voice", [
            Row("sound", "Sound effects", choices=options.ONOFF),
            Row("voice", "Spoken pilot readbacks", choices=options.ONOFF,
                desc="text-to-speech; on Ubuntu install espeak-ng"),
            Row("voice_commands", "Voice commands (hold V to talk)", choices=options.ONOFF,
                desc="offline speech recognition; a quick tap of V still types V"),
            Row("voice_send", "After you speak", choices=options.VOICE_SEND),
            Row("voice_dl", "Voice model (40 MB, once)", "action", action=voice_dl, value_text=lambda c: "Download",
                desc="also happens by itself the first time you hold V"),
        ]),
        ("Maps & FAA data", [
            Row("chart_override", "Chart backdrop (FAA sectional)", choices=_chart_choices(cfg)),
            Row("chart_edge", "Chart beyond your airspace", choices=options.CHART_EDGE,
                desc="'join' rebuilds the chart the next time you play (needs internet)"),
            Row("chart_dl", "Download the chart now", "action", action=chart, value_text=lambda c: "Download",
                desc="also happens by itself the first time you switch the chart layer on"),
            Row("faa_dl", "Real fixes and procedures (FAA CIFP)", "action", action=faa,
                value_text=lambda c: "Download",
                desc="builds an FAA version of this airport: fixes, SIDs, STARs, approaches. Monthly."),
        ]),
        ("About", [
            Row("v", "Version", "info", value_text=lambda c: f"TRACON 2026 v{__version__}"),
            Row("src", "Project", "info", value_text=lambda c: "github.com/ImmortalVenm/Tracon"),
            Row("d1", "Weather", "info", value_text=lambda c: "aviationweather.gov (NOAA)"),
            Row("d2", "Radar", "info", value_text=lambda c: "NWS NEXRAD via Iowa Environmental Mesonet"),
            Row("d3", "Live aircraft", "info", value_text=lambda c: "adsb.lol, airplanes.live, your SDR"),
            Row("d4", "Airports and charts", "info", value_text=lambda c: "OurAirports, FAA (CIFP, sectionals)"),
            Row("d5", "Fonts", "info", value_text=lambda c: "Inter, JetBrains Mono (SIL OFL)"),
            Row("d6", "Inspired by", "info", value_text=lambda c: "TRACON, Wesson International 1988"),
        ]),
    ]


def settings_screen(cfg, hooks):
    scr = pygame.display.get_surface()
    clock = pygame.time.Clock()
    tabs = settings_tabs(cfg, hooks)
    forms = [Form(cfg, rows) for _, rows in tabs]
    tab = 0
    tab_rects = []
    back_rect = None
    while True:
        form = forms[tab]
        for ev in pygame.event.get():
            if ev.type == pygame.QUIT:
                hooks["save"](cfg)
                return
            was_open = form.open is not None or form.edit is not None
            if form.handle(ev):
                hooks["save"](cfg)
                continue
            if was_open:
                continue
            if ev.type == pygame.KEYDOWN:
                if ev.key in (pygame.K_ESCAPE, pygame.K_BACKSPACE):
                    hooks["save"](cfg)
                    return
                if ev.key == pygame.K_TAB:
                    tab = (tab + (-1 if ev.mod & pygame.KMOD_SHIFT else 1)) % len(tabs)
            if ev.type == pygame.MOUSEBUTTONDOWN and ev.button == 1:
                for r, i in tab_rects:
                    if r.collidepoint(ev.pos):
                        tab = i
                if back_rect and back_rect.collidepoint(ev.pos):
                    hooks["save"](cfg)
                    return
        scr.fill(S.BG)
        w, h = scr.get_size()
        cw = min(1120, w - 60)
        x0 = (w - cw) // 2
        _header(scr, "Settings", "changes are saved as you make them  ·  TAB next section  ·  ESC back", x0)
        mouse = pygame.mouse.get_pos()
        back_rect = pygame.Rect(x0 + cw - 120, 40, 120, 40)
        S.button(scr, back_rect, "Back  ·  ESC", hover=back_rect.collidepoint(mouse))
        # tabs down the left
        tab_rects = []
        tx, ty = x0, 120
        tw = 230
        for i, (name, _) in enumerate(tabs):
            r = pygame.Rect(tx, ty + i * 46, tw, 40)
            on = i == tab
            if on:
                S.rrect(scr, r, (20, 34, 49), (36, 67, 90), 10)
            elif r.collidepoint(mouse):
                S.rrect(scr, r, (18, 26, 36), None, 10)
            S.text(scr, name, (r.x + 14, r.centery), S.ACCENT if on else S.TEXT2, 14, 600 if on else 500, anchor="midleft")
            tab_rects.append((r, i))
        fx = x0 + tw + 24
        S.text(scr, tabs[tab][0].upper(), (fx, 112), S.MUTED, 11, 600)
        form.draw(scr, fx, 132, cw - tw - 24)
        form.draw_list(scr)
        pygame.display.flip()
        clock.tick(30)
