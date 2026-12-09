"""TRACON 2026 look: colours, fonts and small drawing helpers shared by every screen.

Fonts: Inter (labels) and JetBrains Mono (data), both SIL Open Font License 1.1,
bundled in tracon/fonts with their licence files.
"""
import math
import os

import pygame

# ---------------------------------------------------------------- palette (from the 2026 mockup)
BG = (10, 14, 20)            # #0a0e14 window
BAR = (13, 18, 26)           # #0d121a top bar, rail, panel
LINE = (26, 36, 48)          # #1a2430 dividers
CARD = (17, 25, 35)          # #111923
CARD_LINE = (30, 42, 56)     # #1e2a38
FIELD = (10, 15, 21)         # #0a0f15 command field
FIELD_LINE = (43, 61, 82)    # #2b3d52
CHIP = (20, 28, 38)          # #141c26
CHIP_LINE = (34, 48, 65)     # #223041
BTN = (22, 33, 48)           # #162130
BTN_LINE = (38, 54, 74)      # #26364a
SEL_BG = (11, 42, 54)        # #0b2a36 selected data block
TEXT = (230, 237, 243)       # #e6edf3
TEXT2 = (201, 212, 224)      # #c9d4e0
MUTED = (138, 153, 171)      # #8a99ab
FAINT = (86, 105, 126)       # #56697e
ACCENT = (61, 214, 245)      # #3dd6f5 cyan
ACCENT_DK = (4, 19, 26)      # text on cyan
ACCENT_SOFT = (191, 234, 246)
GOOD = (61, 220, 132)        # #3ddc84
WARN = (245, 197, 66)        # predicted conflict
ALARM = (255, 90, 78)        # #ff5a4e
ALARM_TXT = (255, 138, 128)  # #ff8a80
ALARM_BG = (42, 15, 14)      # #2a0f0e
ALARM_LINE = (122, 38, 32)   # #7a2620
LIVE = (245, 165, 36)        # #f5a524
LIVE_DIM = (185, 138, 58)
# scope map
SCOPE_IN, SCOPE_OUT = (12, 19, 28), (7, 10, 15)
RING = (22, 33, 44)          # #16212c
BOUNDARY = (42, 59, 78)      # #2a3b4e
COAST = (31, 74, 110)        # #1f4a6e
CLASS_AS = (58, 79, 138)     # #3a4f8a
AIRWAY = (27, 39, 51)        # #1b2733
FIX = (111, 131, 153)        # #6f8399
FIX_TXT = (127, 147, 168)    # #7f93a8
RWY = (230, 237, 243)
CENTRELINE = (50, 172, 197)
FUNNEL = (36, 67, 90)        # #24435a

_FONT_DIR = os.path.join(os.path.dirname(os.path.abspath(__file__)), "fonts")
_FILES = {("sans", 400): "Inter-Regular.ttf", ("sans", 500): "Inter-Medium.ttf",
          ("sans", 600): "Inter-SemiBold.ttf", ("sans", 700): "Inter-Bold.ttf",
          ("mono", 400): "JetBrainsMono-Regular.ttf", ("mono", 600): "JetBrainsMono-SemiBold.ttf"}
_cache = {}


def font(size, weight=400, mono=False):
    """Inter or JetBrains Mono at a pixel size; falls back to a system font if a file is missing."""
    fam = "mono" if mono else "sans"
    if mono:
        weight = 600 if weight >= 600 else 400
    key = (fam, weight, int(size))
    f = _cache.get(key)
    if f is None:
        path = os.path.join(_FONT_DIR, _FILES.get((fam, weight), _FILES[(fam, 400)]))
        try:
            f = pygame.font.Font(path, int(size))
        except (OSError, FileNotFoundError):
            name = pygame.font.match_font("jetbrainsmono,consolas,dejavusansmono,monospace" if mono
                                          else "inter,segoeui,dejavusans,arial")
            f = pygame.font.Font(name, int(size)) if name else pygame.font.Font(None, int(size) + 6)
            f.set_bold(weight >= 600)
        _cache[key] = f
    return f


def text(surf, txt, pos, col, size=13, weight=400, mono=False, anchor="topleft"):
    s = font(size, weight, mono).render(str(txt), True, col)
    r = s.get_rect(**{anchor: pos})
    surf.blit(s, r)
    return r


def width(txt, size=13, weight=400, mono=False):
    return font(size, weight, mono).size(str(txt))[0]


def fit(txt, max_w, size=13, weight=400, mono=False):
    """Shorten text with an ellipsis so it fits max_w pixels."""
    txt = str(txt)
    if width(txt, size, weight, mono) <= max_w:
        return txt
    while txt and width(txt + "…", size, weight, mono) > max_w:
        txt = txt[:-1]
    return txt + "…"


def rrect(surf, rect, fill=None, border=None, radius=8, bw=1):
    if fill is not None:
        pygame.draw.rect(surf, fill, rect, border_radius=radius)
    if border is not None:
        pygame.draw.rect(surf, border, rect, bw, border_radius=radius)


def chip(surf, pos, label, col=TEXT2, h=24, size=12, mono=False, fill=CHIP, border=CHIP_LINE, dot=None):
    """A rounded label. Returns its rect."""
    w = width(label, size, 500, mono) + 20 + (14 if dot else 0)
    r = pygame.Rect(pos[0], pos[1], w, h)
    rrect(surf, r, fill, border, 7)
    x = r.x + 10
    if dot:
        pygame.draw.circle(surf, dot, (x + 4, r.centery), 4)
        x += 14
    text(surf, label, (x, r.centery), col, size, 500, mono, "midleft")
    return r


def button(surf, rect, label, primary=False, danger=False, size=12, hover=False):
    if primary:
        fill, border, col = ACCENT, ACCENT, ACCENT_DK
    elif danger:
        fill, border, col = (58, 21, 18), ALARM_LINE, (255, 210, 205)
    else:
        fill, border, col = (BTN if not hover else (30, 44, 62)), BTN_LINE, (223, 232, 241)
    rrect(surf, rect, fill, border, 8)
    text(surf, label, rect.center, col, size, 700 if primary else 500, anchor="center")


def blend(c1, c2, t):
    return tuple(int(a + (b - a) * t) for a, b in zip(c1, c2))


def dashed_line(surf, col, p0, p1, dash=6, gap=6, w=1):
    dx, dy = p1[0] - p0[0], p1[1] - p0[1]
    L = math.hypot(dx, dy)
    if L < 1:
        return
    ux, uy = dx / L, dy / L
    d = 0.0
    while d < L:
        e = min(L, d + dash)
        pygame.draw.line(surf, col, (p0[0] + ux * d, p0[1] + uy * d), (p0[0] + ux * e, p0[1] + uy * e), w)
        d = e + gap


def dashed_circle(surf, col, c, r, dash=6, gap=6, w=1):
    if r < 3:
        return
    circ = 2 * math.pi * r
    n = max(8, int(circ / (dash + gap)))
    step = 2 * math.pi / n
    on = dash / (dash + gap) * step
    for i in range(n):
        a0 = i * step
        pts = [(c[0] + math.sin(a0 + on * k / 3) * r, c[1] - math.cos(a0 + on * k / 3) * r) for k in range(4)]
        pygame.draw.lines(surf, col, False, pts, w)


def logo(surf, c, r=11):
    pygame.draw.circle(surf, ACCENT, c, r, 2)
    pygame.draw.circle(surf, blend(BAR, ACCENT, 0.6), c, int(r / 2), 1)
    pygame.draw.line(surf, ACCENT, c, (c[0] + int(r * 0.73), c[1] - int(r * 0.64)), 2)
    pygame.draw.circle(surf, TEXT, (c[0] + int(r * 0.36), c[1] + int(r * 0.27)), 2)


def icon(surf, name, c, col, s=20):
    """Simple stroke icons for the layer rail (no emoji, no image files)."""
    x, y = c
    k = s / 20.0

    def P(px, py):
        return (x + (px - 10) * k, y + (py - 10) * k)
    if name == "rings":
        pygame.draw.circle(surf, col, c, int(8 * k), 2)
        pygame.draw.circle(surf, col, c, int(4 * k), 2)
    elif name == "fixes":
        pygame.draw.polygon(surf, col, [P(10, 3), P(17, 16), P(3, 16)], 2)
    elif name == "airways":
        pygame.draw.lines(surf, col, False, [P(2, 16), P(8, 9), P(13, 12), P(18, 4)], 2)
    elif name == "airspace":
        dashed_circle(surf, col, c, 7.5 * k, 3, 2, 2)
    elif name == "chart":
        pygame.draw.lines(surf, col, True, [P(2, 5), P(7, 3), P(13, 5), P(18, 3), P(18, 15), P(13, 17), P(7, 15), P(2, 17)], 2)
        pygame.draw.line(surf, col, P(7, 3), P(7, 15), 1)
        pygame.draw.line(surf, col, P(13, 5), P(13, 17), 1)
    elif name == "live":
        pygame.draw.polygon(surf, col, [P(10, 3), P(17, 10), P(10, 17), P(3, 10)], 2)
    elif name == "real":
        pts = [P(10, 3), P(17, 10), P(10, 17), P(3, 10)]
        for a, b in zip(pts, pts[1:] + pts[:1]):
            dashed_line(surf, col, a, b, 3, 2, 2)
        pygame.draw.circle(surf, col, c, max(2, int(2 * k)))
    elif name == "weather":
        pygame.draw.circle(surf, col, P(7, 11), int(4 * k), 2)
        pygame.draw.circle(surf, col, P(12, 8), int(5 * k), 2)
        pygame.draw.line(surf, col, P(4, 15), P(16, 15), 2)
    elif name == "plus":
        pygame.draw.line(surf, col, P(10, 4), P(10, 16), 2)
        pygame.draw.line(surf, col, P(4, 10), P(16, 10), 2)
    elif name == "minus":
        pygame.draw.line(surf, col, P(4, 10), P(16, 10), 2)
    elif name == "fit":
        for sx, sy in ((-1, -1), (1, -1), (1, 1), (-1, 1)):
            cx, cy = x + sx * 7 * k, y + sy * 7 * k
            pygame.draw.line(surf, col, (cx, cy), (cx - sx * 4 * k, cy), 2)
            pygame.draw.line(surf, col, (cx, cy), (cx, cy - sy * 4 * k), 2)
        pygame.draw.circle(surf, col, c, max(2, int(2 * k)))
    elif name == "help":
        pygame.draw.circle(surf, col, c, int(8 * k), 2)
        text(surf, "?", c, col, int(12 * k), 700, anchor="center")
    elif name == "pause":
        pygame.draw.rect(surf, col, (x - 4 * k, y - 5 * k, 3 * k, 10 * k))
        pygame.draw.rect(surf, col, (x + 1 * k, y - 5 * k, 3 * k, 10 * k))
    elif name == "play":
        pygame.draw.polygon(surf, col, [P(6, 4), P(15, 10), P(6, 16)])
    elif name == "alert":
        pygame.draw.polygon(surf, col, [P(10, 2), P(18, 17), P(2, 17)], 2)
        pygame.draw.line(surf, col, P(10, 8), P(10, 12), 2)
        pygame.draw.circle(surf, col, P(10, 14.5), max(1, int(1.2 * k)))
    elif name == "keyboard":
        pygame.draw.rect(surf, col, pygame.Rect(P(2, 5), (16 * k, 10 * k)), 2, border_radius=max(1, int(2 * k)))
        for row, n in ((8, 4), (11, 4)):
            for i in range(n):
                pygame.draw.rect(surf, col, pygame.Rect(P(5 + i * 3.2, row - 0.6), (max(1, 1.6 * k), max(1, 1.4 * k))))
        pygame.draw.line(surf, col, P(7, 13.2), P(13, 13.2), max(1, int(1.4 * k)))
    elif name == "mic":
        pygame.draw.rect(surf, col, pygame.Rect(P(7, 2), (6 * k, 11 * k)), 2, border_radius=int(3 * k))
        pygame.draw.arc(surf, col, pygame.Rect(P(4, 5), (12 * k, 11 * k)), math.pi, 2 * math.pi, 2)
        pygame.draw.line(surf, col, P(10, 16), P(10, 18), 2)


_grad = {}


def radial_bg(size):
    """Scope background: soft radial gradient (cached per size)."""
    g = _grad.get(size)
    if g is None:
        w, h = size
        g = pygame.Surface(size)
        g.fill(SCOPE_OUT)
        R = math.hypot(w, h) / 2 * 0.75
        steps = 40
        for i in range(steps, 0, -1):
            t = i / steps
            pygame.draw.circle(g, blend(SCOPE_IN, SCOPE_OUT, t), (w // 2, h // 2), int(R * t))
        _grad.clear()
        _grad[size] = g
    return g
