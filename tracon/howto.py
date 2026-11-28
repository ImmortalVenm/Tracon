"""The how-to guide shown when the program opens (can be switched off).

Open it any time with G in the main menu. Inside: <- / -> pages, D = don't show
at start, ESC / ENTER on the last page = close.
"""
import pygame

GREEN, DIM, BG, WHITE, CYAN, YELLOW, RED, AMBER = ((90, 255, 120), (0, 150, 60), (0, 8, 0), (230, 255, 230),
                                                   (0, 220, 255), (255, 255, 0), (255, 70, 50), (255, 176, 0))

PAGES = [
    ("WELCOME TO TRACON 2026", [
        "You are the approach controller for the Central Coast TRACON.",
        "",
        "Aircraft enter your circle from Center, or take off from the airports inside it.",
        "Your job:",
        "   * land every arrival safely",
        "   * climb every departure out through its exit, handed to Center",
        "   * keep every pair of aircraft at least 3 NM apart OR 1,000 FT apart",
        "",
        "Every landing and clean exit scores points. Lost separation, missed",
        "handoffs and aircraft leaving the wrong way cost points.",
        "",
        "This guide takes about two minutes.  Use  ->  to turn the page.",
    ]),
    ("READING THE SCOPE", [
        "Each aircraft is a square with a DATA BLOCK beside it:",
        "",
        "@BLOCK",
        "",
        "   line 1  callsign                (* = selected)",
        "   line 2  altitude now, climbing ^ / descending v / level =, assigned altitude,",
        "           ground speed in tens of knots            (110v050 25 = 11,000 ft going",
        "           down to 5,000, 250 kt)",
        "   line 3  destination or exit gate, aircraft type  (LOC = on the final approach)",
        "",
        "@COLORS",
    ]),
    ("TAKING CONTROL", [
        "1. A BLINKING aircraft is a handoff being offered to you.",
        "2. Select it: click it, or press TAB.",
        "3. Press ENTER (or right-click it) to accept. Accept within 60 seconds!",
        "",
        "Now type instructions at the bottom of the screen and press ENTER.",
        "The callsign is optional when the aircraft is selected:",
        "",
        "   H270        fly heading 270          L090 / R090  turn left / right",
        "   D50  C120   descend to 5,000 / climb to 12,000  (hundreds of feet)",
        "   S210        speed 210 knots          DCT GVO      fly direct to a fix",
        "   APP         cleared approach          HO           hand off",
        "",
        "Several at once:   SKW123 ACC H250 D60 S210",
        "Shortcut: CTRL+click the map to point the selected aircraft at that spot.",
    ]),
    ("LANDING AN ARRIVAL", [
        "1. Accept it and descend it:  about 300 ft per mile from the runway",
        "   plus the airport height. At 10 miles out, about 3,000 ft.",
        "2. Turn it so it crosses the dashed line off the runway end at 30 degrees",
        "   or less, 8 to 15 miles out.",
        "3. Type  APP . It turns onto the final approach by itself; LOC appears.",
        "4. Type  HO  to hand it to the tower, then watch it land.  +100",
        "",
        "Too high (600 ft above the glide path) or not lined up inside 3 miles",
        "= GO AROUND, and you lose points.",
        "",
        "With real FAA data (menu key U), arrivals fly published routes:",
        "type DVIA to descend via the route, then DCT <fix> APP near the end of it.",
    ]),
    ("DEPARTURES AND OVERFLIGHTS", [
        "The strip shows each one's EXIT and the altitude it must leave at,",
        "for example  COAST 120+   (leave near COAST at 12,000 ft or higher).",
        "",
        "1. Accept the handoff from the tower.",
        "2. Climb it:  C120",
        "3. Send it to the exit:  DCT COAST   (or vector it with headings)",
        "4. Type  HO  to hand it to Center before it leaves the circle.",
        "",
        "Leaving without a handoff, too low, or through the wrong side costs points.",
        "Overflights are already at altitude - just keep them apart and hand them off.",
    ]),
    ("WHEN IT GETS BUSY", [
        "* DRAG A DATA BLOCK with the mouse to move it out of the way.",
        "  Or type  DB7  ...  DB3  (keypad directions 7 8 9 / 4 5 6 / 1 2 3),",
        "  DB5 = back to automatic.   F10 = put every block back to automatic.",
        "* YELLOW = conflict coming in the next 45 seconds.  RED = separation lost.",
        "* Mouse wheel zooms, right-drag pans, HOME resets the view.",
        "* F5 pauses.  F6 / F7 slow down / speed up time (x1 - x8).",
        "* F4 shows more map detail, F2 switches classic / modern scope.",
        "* F1 shows the command card at any time.",
        "",
        "Live traffic from your SDR or the internet appears as amber diamonds.",
        "It is never scored - unless you choose LIVE-SEED mode, where real",
        "aircraft become your traffic.",
    ]),
    ("YOU'RE READY", [
        "Ratings:  TRAINEE > DEVELOPMENTAL > CERTIFIED CONTROLLER >",
        "          FULL PERFORMANCE LEVEL > SUPERVISOR > TRACON MANAGER",
        "",
        "Fall to -1,000 points and you are RELIEVED OF DUTY.",
        "",
        "Start on LEVEL 1 or 2 with a 15-minute shift.",
        "",
        "Press  D  now if you don't want this guide every time the program opens.",
        "You can always open it again with  G  in the main menu, and switch the",
        "start-up guide back on with  O .",
        "",
        "Press ENTER to go to the menu.   Good luck, controller.",
    ]),
]


def _font(size, bold=False):
    name = pygame.font.match_font("consolas,dejavusansmono,liberationmono,couriernew,monospace")
    f = pygame.font.Font(name, size) if name else pygame.font.Font(None, size + 6)
    f.set_bold(bold)
    return f


def _example_block(scr, x, y, f):
    pygame.draw.rect(scr, (120, 255, 140), (x, y + 30, 9, 9))
    pygame.draw.line(scr, (120, 255, 140), (x + 4, y + 34), (x + 30, y + 18), 1)
    for i, t in enumerate(["SKW3301*", "110v050 25", "SMX E175"]):
        scr.blit(f.render(t, True, (120, 255, 140)), (x + 34, y + i * 18))


def _colors(scr, x, y, f):
    rows = [(WHITE, "BLINKING", "handoff offered to you - accept it"),
            ((120, 255, 140), "BRIGHT", "yours"),
            (DIM, "DIM / HOLLOW", "handed off - no longer yours"),
            (YELLOW, "YELLOW", "conflict predicted"),
            (RED, "RED", "separation lost!"),
            (AMBER, "AMBER DIAMOND", "real live traffic (display only)")]
    for i, (c, a, b) in enumerate(rows):
        scr.blit(f.render(f"{a:<14}", True, c), (x, y + i * 24))
        scr.blit(f.render(b, True, GREEN), (x + 200, y + i * 24))


def run(cfg, save_config=None):
    """Blocking guide loop. Returns False if the window was closed."""
    scr = pygame.display.get_surface()
    clock = pygame.time.Clock()
    title_f, body_f, small_f = _font(30, True), _font(18), _font(15)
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
        scr.blit(small_f.render(f"TRACON 2026  -  HOW TO PLAY    page {page + 1} / {len(PAGES)}", True, DIM), (x0, 30))
        scr.blit(title_f.render(title, True, GREEN), (x0, 62))
        pygame.draw.line(scr, DIM, (x0, 104), (min(w - 40, x0 + 960), 104), 1)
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
                y += 27
        # footer
        fy = h - 70
        pygame.draw.line(scr, DIM, (x0, fy - 12), (min(w - 40, x0 + 960), fy - 12), 1)
        box = pygame.Rect(x0, fy, 22, 22)
        pygame.draw.rect(scr, GREEN, box, 2)
        if show_at_start:
            pygame.draw.line(scr, GREEN, (box.x + 4, box.y + 11), (box.x + 9, box.y + 17), 3)
            pygame.draw.line(scr, GREEN, (box.x + 9, box.y + 17), (box.x + 18, box.y + 4), 3)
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
