"""The how-to guide shown when the program opens (can be switched off).

Open it any time with G in the main menu. Inside: <- / -> pages, D = don't show
at start, ESC / ENTER on the last page = close.
"""
import pygame

from . import style as S

GREEN, DIM, BG, WHITE, CYAN, YELLOW, RED, AMBER = (S.TEXT2, S.MUTED, S.BG, S.TEXT, S.ACCENT, S.WARN, S.ALARM,
                                                   S.LIVE)

PAGES = [
    ("WELCOME TO TRACON 2026", [
        "You are the approach controller for a TRACON: the radar room that feeds",
        "airliners from Center down to the airports, and climbs departures back out.",
        "",
        "Aircraft enter your circle from Center, or wait at the airports inside it.",
        "Your job:",
        "   * line every arrival up and hand it to the TOWER at the right place",
        "   * release departures, climb them out and hand them to CENTER",
        "   * keep every pair of aircraft at least 3 NM apart OR 1,000 FT apart",
        "",
        "These are the CLASSIC RULES from the 1990 TRACON II manual. RELAXED rules",
        "(menu key R) are gentler. New? Press L in the menu for six short LESSONS,",
        "or P to watch the computer play a shift.   Use  ->  to turn the page.",
    ]),
    ("READING THE SCOPE", [
        "Each aircraft is a dot with a line showing where it will be in 1 minute,",
        "a fading trail behind it, and a DATA BLOCK beside it:",
        "@BLOCK",
        "   line 1  callsign            (selected = boxed in blue, with its route shown)",
        "   line 2  altitude now, climbing ↑ / descending ↓ / level =, assigned altitude,",
        "           ground speed in tens of knots   (110↓050 25 = 11,000 ft going down",
        "           to 5,000, 250 kt)",
        "   line 3  destination or exit fix, aircraft type   (LOC = on the final approach)",
        "",
        "@COLORS",
    ]),
    ("TAKING CONTROL", [
        "1. A BLUE aircraft with rings is a handoff being offered to you. Until you accept",
        "   it, it circles at its entry fix - and the delay costs points.",
        "2. Click Accept on its strip (right panel), or select it (TAB) and press ENTER.",
        "",
        "Now type instructions at the bottom of the screen and press ENTER.",
        "The callsign is optional when the aircraft is selected:",
        "",
        "   H270        fly heading 270          L090 / R090  turn left / right",
        "   D50  C120   descend to 5,000 / climb to 12,000  (hundreds of feet)",
        "   S210        speed 210 knots          DCT GVO      fly direct to a fix",
        "   APP         cleared approach, contact tower       HO   hand off",
        "",
        "Several at once:   SKW123 ACC H250 D60 S210   (each command costs 10 points:",
        "plan, don't fiddle).  CTRL+click the map points the selected aircraft there.",
    ]),
    ("LANDING AN ARRIVAL", [
        "Each active runway has a FUNNEL and a + : the final approach fix (FAF),",
        "for example  SMX30F 019 = fix SMX30F, cross it at 1,900 ft.",
        "The I fix (SMX30I) is 5 miles further out - a good place to aim for.",
        "",
        "1. DCT SMX30I  and descend to the FAF altitude:  D19",
        "2. Near the I fix, turn it toward the final: 30 degrees or less off the",
        "   runway heading.",
        "3. Outside the FAF, within 200 ft of its altitude, type  APP .",
        "   The tower takes it and lands it.   +800, more for bigger types.",
        "",
        "Wrong altitude or angle = MISSED APPROACH: -250 and it comes back to you.",
    ]),
    ("DEPARTURES AND OVERFLIGHTS", [
        "Departures wait at the runway. The strip says READY - press ENTER (or REL)",
        "to release it; it calls you airborne about a minute later.",
        "",
        "The strip shows the EXIT, altitude and speed Center wants, e.g. GATE 120/280:",
        "1. Climb it:  C120     2. Send it to the exit:  DCT COAST     3. S280",
        "4. Within 5 NM of the exit, at that altitude and speed, type  HO .",
        "",
        "Overflights cross the circle. Hand them off at their original altitude.",
        "",
        "Wrong altitude -250, wrong speed -100, bad or no handoff -500.",
        "Scores: arrival 800, departure 600, overflight 500 (an arrival lost -1,500).",
    ]),
    ("WHEN IT GETS BUSY", [
        "* DRAG A DATA BLOCK with the mouse to move it out of the way.",
        "  Or type  DB7  ...  DB3  (keypad directions 7 8 9 / 4 5 6 / 1 2 3),",
        "  DB5 = back to automatic.   F10 = put every block back to automatic.",
        "* YELLOW = conflict coming in the next 45 seconds.  RED = separation lost.",
        "* Mouse wheel zooms, right-drag pans, HOME resets the view.",
        "* F5 pauses.  F6 / F7 slow down / speed up time (x1 - x8).",
        "* The buttons on the left switch map layers: rings, fixes, airways, airspace,",
        "  chart, live traffic, real position, weather.  F1 or ? shows the command card.",
        "* The COMMANDS tab (right panel) lists what fits the selected aircraft - click",
        "  one to fill it in.  'Pop out' puts it in its own window.",
        "* While you type, the bar shows how the pilot will read it, plus suggestions.",
        "",
        "Real traffic you only watch appears as amber diamonds and is never scored.",
        "With Traffic = 'Live aircraft - you control them', real aircraft become",
        "your traffic: they fly their real path until you give them an instruction.",
    ]),
    ("YOU'RE READY", [
        "Separation lost = -1,000 every radar sweep.  Near miss (under 1 NM and",
        "1,000 ft) -5,000.  A midair ends the shift and the score isn't recorded.",
        "Pausing (F5 twice) costs 10,000 in Classic rules - the original did too.",
        "",
        "Your rating is your EFFICIENCY: score / the best score possible.",
        "   TRAINEE > DEVELOPMENTAL > CERTIFIED CONTROLLER > FULL PERFORMANCE LEVEL",
        "   > SUPERVISOR > SEASONED VETERAN (92%+)",
        "",
        "Start with the LESSONS (L), then difficulty 1 at your home airport.",
        "SETTINGS (S) has pilots, emergencies, equipment trouble, your SDR and more.",
        "",
        "Press  D  now to stop this guide opening every time (G on the start screen",
        "opens it; Settings > Gameplay turns it back on).   ENTER for the menu.   Good luck!",
    ]),
]


def _font(size, bold=False):
    return S.font(size, 600 if bold else 400, mono=True)


def _example_block(scr, x, y, f):
    c = (x + 8, y + 44)
    for i in range(1, 4):
        pygame.draw.circle(scr, S.blend(S.BG, S.TEXT, 0.5 - i * 0.12), (c[0] + 9 * i, c[1] + 8 * i), 2)
    pygame.draw.line(scr, S.TEXT, c, (c[0] - 14, c[1] - 26), 1)
    pygame.draw.circle(scr, S.TEXT, c, 5)
    pygame.draw.circle(scr, S.ACCENT, c, 13, 2)
    box = pygame.Rect(x + 40, y + 2, 132, 56)
    S.rrect(scr, box, S.SEL_BG, S.ACCENT, 6)
    pygame.draw.line(scr, S.ACCENT, (c[0] + 10, c[1] - 6), (box.x, box.y + 30), 1)
    for i, t in enumerate(["SKW3301", "110↓050 25", "SMX E175"]):
        S.text(scr, t, (box.x + 8, box.y + 5 + i * 16), S.TEXT if i == 0 else S.ACCENT_SOFT, 14, 600 if i == 0 else 400, True)


def _colors(scr, x, y, f):
    rows = [("ring", S.ACCENT, "BLUE + RINGS", "handoff offered to you - accept it"),
            ("dot", S.TEXT, "WHITE DOT", "yours"),
            ("hollow", S.FIX, "GREY CIRCLE", "handed off - no longer yours"),
            ("dot", S.WARN, "YELLOW", "conflict predicted"),
            ("dot", S.ALARM, "RED", "separation lost!"),
            ("dia", S.LIVE, "AMBER DIAMOND", "real live traffic (display only)")]
    for i, (kind, c, a, b) in enumerate(rows):
        cy = y + i * 26 + 9
        if kind == "dia":
            pygame.draw.polygon(scr, c, [(x + 6, cy - 6), (x + 12, cy), (x + 6, cy + 6), (x, cy)], 2)
        elif kind == "hollow":
            pygame.draw.circle(scr, c, (x + 6, cy), 5, 1)
        else:
            pygame.draw.circle(scr, c, (x + 6, cy), 5)
            if kind == "ring":
                pygame.draw.circle(scr, c, (x + 6, cy), 10, 1)
        S.text(scr, a, (x + 28, cy), c, 14, 600, anchor="midleft")
        S.text(scr, b, (x + 210, cy), S.TEXT2, 14, anchor="midleft")


def run(cfg, save_config=None):
    """Blocking guide loop. Returns False if the window was closed."""
    scr = pygame.display.get_surface()
    clock = pygame.time.Clock()
    title_f, body_f, small_f = S.font(28, 700), _font(16), S.font(13)
    page = 0
    show_at_start = bool(cfg.get("show_howto", True))
    box = pygame.Rect(0, 0, 0, 0)
    while True:
        for ev in pygame.event.get():
            if ev.type == pygame.QUIT:
                return False
            if ev.type == pygame.KEYDOWN:
                if ev.key in (pygame.K_RIGHT, pygame.K_PAGEDOWN, pygame.K_SPACE):
                    page = min(len(PAGES) - 1, page + 1)
                elif ev.key in (pygame.K_LEFT, pygame.K_PAGEUP, pygame.K_BACKSPACE):
                    page = max(0, page - 1)
                elif ev.key in (pygame.K_RETURN, pygame.K_KP_ENTER):
                    if page == len(PAGES) - 1:
                        return _close(cfg, show_at_start, save_config)
                    page += 1
                elif ev.key == pygame.K_ESCAPE:
                    return _close(cfg, show_at_start, save_config)
                elif ev.key == pygame.K_d:
                    show_at_start = not show_at_start
            if ev.type == pygame.MOUSEBUTTONDOWN and ev.button == 1:
                if box.collidepoint(ev.pos):
                    show_at_start = not show_at_start
                elif ev.pos[0] > scr.get_width() // 2:
                    if page == len(PAGES) - 1:
                        return _close(cfg, show_at_start, save_config)
                    page += 1
                else:
                    page = max(0, page - 1)

        w, h = scr.get_size()
        scr.fill(BG)
        x0 = max(40, w // 2 - 480)
        title, lines = PAGES[page]
        S.logo(scr, (x0 + 12, 38), 11)
        scr.blit(small_f.render(f"TRACON 2026  ·  HOW TO PLAY  ·  page {page + 1} of {len(PAGES)}", True, DIM), (x0 + 32, 30))
        dots_x = min(w - 40, x0 + 960) - len(PAGES) * 16
        for i in range(len(PAGES)):
            pygame.draw.circle(scr, S.ACCENT if i == page else S.CARD_LINE, (dots_x + i * 16, 38), 4)
        scr.blit(title_f.render(title.title(), True, S.TEXT), (x0, 60))
        pygame.draw.line(scr, S.LINE, (x0, 104), (min(w - 40, x0 + 960), 104), 1)
        y = 124
        for ln in lines:
            if ln == "@BLOCK":
                _example_block(scr, x0 + 40, y, body_f)
                y += 64
            elif ln == "@COLORS":
                _colors(scr, x0 + 20, y, body_f)
                y += 150
            else:
                scr.blit(body_f.render(ln, True, GREEN), (x0, y))
                y += 26
        # footer
        fy = h - 70
        pygame.draw.line(scr, S.LINE, (x0, fy - 12), (min(w - 40, x0 + 960), fy - 12), 1)
        box = pygame.Rect(x0, fy, 22, 22)
        S.rrect(scr, box, S.ACCENT if show_at_start else S.CHIP, S.ACCENT if show_at_start else S.CHIP_LINE, 5)
        if show_at_start:
            pygame.draw.line(scr, S.ACCENT_DK, (box.x + 5, box.y + 11), (box.x + 9, box.y + 16), 3)
            pygame.draw.line(scr, S.ACCENT_DK, (box.x + 9, box.y + 16), (box.x + 17, box.y + 6), 3)
        scr.blit(small_f.render("Show this guide when TRACON starts   (D)", True, GREEN), (x0 + 32, fy + 2))
        nav = "<- / ->  pages     ESC  skip     " + ("ENTER  start" if page == len(PAGES) - 1 else "ENTER  next")
        scr.blit(small_f.render(nav, True, DIM), (x0, fy + 32))
        pygame.display.flip()
        clock.tick(30)


def _close(cfg, show_at_start, save_config):
    if cfg.get("show_howto", True) != show_at_start:
        cfg["show_howto"] = show_at_start
        if save_config:
            save_config(cfg)
    return True
