"""Aircraft flight model: heading / altitude / speed targets and nav modes."""
import math
from collections import deque

from .geo import angle_diff, bearing, dist, move, norm360
from .perf import perf

GS_FT_PER_NM = 318.0          # 3 degree glideslope
STD_TURN = 3.0                # deg / s

# control states
INCOMING = "INCOMING"         # handoff offered to you, not yet accepted
OWNED = "OWNED"
HANDED = "HANDED"             # you handed it off
DONE = "DONE"                 # landed / left / removed
WAITING = "WAITING"           # departure on the ground waiting for your release (Classic rules)


class Aircraft:
    _next_id = 1
    WIND = (0.0, 0.0)             # wind aloft as a velocity (east, north) in knots, set by the sim

    def __init__(self, callsign, actype, kind, x, y, hdg, alt, spd):
        self.uid = Aircraft._next_id
        Aircraft._next_id += 1
        self.callsign = callsign
        self.actype = actype
        self.kind = kind              # ARR / DEP / OVR / LIVE
        self.x, self.y = x, y
        self.hdg = norm360(hdg)
        self.alt = float(alt)
        self.spd = float(spd)
        self.vs = 0.0                 # ft/min, for display
        p = perf(actype)
        self.cruise, self.app_spd, self.min_spd, self.climb, self.descent, self.wake = p

        self.tgt_hdg = self.hdg
        self.turn_dir = 0             # -1 left, +1 right, 0 shortest
        self.tgt_alt = self.alt
        self.tgt_spd = self.spd
        self.expedite = False

        self.mode = "HDG"             # HDG / DCT / HOLD / APP
        self.fix = None
        self.hold_phase = None
        self.hold_timer = 0.0
        self.hold_inbound = 0.0
        self.runway = None
        self.established = False
        self._last_xtk = None

        self.dest = None              # Airport (arrivals)
        self.origin = None            # Airport (departures)
        self.exit_gate = None         # Fix
        self.entry_gate = None
        self.state = INCOMING
        self.offer_time = 0.0
        self.age = 0.0
        self.squawk = "1200"
        self.hex = None
        self.live = False             # True = real traffic, display only
        self.last_live = 0.0
        self.history = deque(maxlen=8)
        self.disp_x, self.disp_y = x, y
        self.disp_alt = alt
        self.disp_spd = spd
        self.conflict = 0             # 0 none, 1 predicted, 2 actual
        self.events = []              # messages raised for the sim to read
        self.route = []               # list of RouteFix (SID / STAR / approach / own route)
        self.route_i = 0
        self.route_name = ""
        self.via = None               # 'D' descend via, 'C' climb via
        self.via_top = None
        self.route_min_alt = 0.0      # SIDs: fly runway heading until this altitude
        self.assigned_spd = None
        self.db_off = None            # data-block pixel offset set by dragging (None = auto)
        self.db_key = None            # data-block keypad position set with DB1-9
        self.cmd_count = 0            # commands issued (Classic scoring: -10 each)
        self.first_seen = 0.0         # sim time it became yours / appeared
        self.req = None               # pilot request: dict(kind, value, text, since, last)
        self.emer = None              # emergency: dict(kind, deadline, declared, ack, mayday)
        self.no_climb = False         # engine / fuel trouble: can't climb or speed up
        self.tag_off_until = 0.0      # equipment failure: data block missing until this time
        self.release_at = None        # Classic departures: airborne at this sim time
        self.potential = 0            # base + type points this aircraft is worth
        self.landed = False
        self.missed = False
        self.conflict_with = set()

    # ------------------------------------------------------------------ helpers
    @property
    def controllable(self):
        return self.state == OWNED and not self.live

    def say(self, text):
        self.events.append(text)

    def set_heading(self, hdg, direction=0):
        self.tgt_hdg = norm360(hdg)
        self.turn_dir = direction
        self.mode = "HDG"
        self.fix = None
        self.via = None               # vectors cancel "via" altitudes
        self.cancel_approach()

    # ------------------------------------------------------------- routes
    def set_route(self, fixes, name, start=0):
        self.route = list(fixes)
        self.route_name = name
        self.route_i = max(0, min(start, len(self.route) - 1)) if self.route else 0
        self.mode = "RTE" if self.route else "HDG"
        self.fix = None
        self.turn_dir = 0

    def resume_route(self):
        """Rejoin the route at the next fix ahead (the closest fix not behind us)."""
        if not self.route:
            return False
        best_i, best_d = None, 1e9
        for i in range(self.route_i, len(self.route)):
            f = self.route[i]
            d = dist(self.x, self.y, f.x, f.y)
            ahead = abs(angle_diff(bearing(self.x, self.y, f.x, f.y), self.hdg)) < 100
            if d < best_d and (ahead or i == len(self.route) - 1):
                best_i, best_d = i, d
        if best_i is None:
            return False
        self.route_i = best_i
        self.mode = "RTE"
        self.fix = None
        self.turn_dir = 0
        return True

    def next_fix(self):
        if self.mode == "RTE" and self.route_i < len(self.route):
            return self.route[self.route_i]
        return None

    def _via_target(self):
        """Altitude target from the next constrained fix ("descend/climb via")."""
        for f in self.route[self.route_i:]:
            if not f.alt:
                continue
            code, a1, a2 = f.alt
            if a1 is None or a1 < 500:
                continue
            if self.via == "D":
                if code == "+":
                    return a1 if self.alt > a1 else self.alt
                return a1 if a1 < self.alt else self.alt
            if self.via == "C":
                top = self.via_top or self.tgt_alt
                if code in ("-", "@", "B"):
                    return min(top, a1)
                return top
        if self.via == "C":
            return self.via_top or self.tgt_alt
        return None

    def splice_approach(self, proc):
        """'Cleared approach' while flying to a fix on that approach: fly the rest of it."""
        if proc is None:
            return False
        here = []
        if self.mode == "RTE" and self.route:
            here = [f.id for f in self.route[self.route_i:]]
        elif self.mode in ("DCT", "HOLD") and self.fix is not None:
            here = [self.fix.id]
        if not here:
            return False
        for trans in [None] + proc.transitions():
            fx = proc.build(trans)
            ids = [f.id for f in fx]
            for want in here:
                if want in ids:
                    self.set_route(fx[ids.index(want):], proc.id)
                    self.via = "D"
                    return True
        return False

    def set_direct(self, fix):
        self.fix = fix
        self.mode = "DCT"
        self.turn_dir = 0
        self.cancel_approach()

    def set_hold(self, fix):
        self.fix = fix
        self.mode = "HOLD"
        self.hold_phase = "TO"
        self.turn_dir = 0
        self.cancel_approach()

    def clear_approach(self, runway):
        self.runway = runway
        self.established = False
        self._last_xtk = None
        if self.mode in ("HOLD",):
            self.mode = "HDG"
            self.tgt_hdg = self.hdg
            self.fix = None
        self.app_pending = True
        self.mode_before_app = self.mode

    def cancel_approach(self):
        self.runway = None
        self.established = False

    # ----------------------------------------------------------- approach geo
    def loc_geometry(self, rw):
        """Return (along_track_from_threshold_nm, cross_track_nm)."""
        dx, dy = self.x - rw.thr_x, self.y - rw.thr_y
        c = math.radians(rw.course)
        ux, uy = -math.sin(c), -math.cos(c)          # points out along the final
        rx, ry = math.cos(c), -math.sin(c)            # right of course when flying it
        return dx * ux + dy * uy, dx * rx + dy * ry

    # ------------------------------------------------------------------ update
    def update(self, dt):
        self.age += dt
        if self.live:
            # dead-reckon between feed updates
            self.x, self.y = move(self.x, self.y, self.hdg, self.spd * dt / 3600.0)
            self.alt = max(0.0, self.alt + self.vs * dt / 60.0)
            return

        # -------- navigation -> target heading
        if self.mode == "DCT" and self.fix is not None:
            self.tgt_hdg = bearing(self.x, self.y, self.fix.x, self.fix.y)
            if dist(self.x, self.y, self.fix.x, self.fix.y) < 1.0:
                if self.state != HANDED:
                    self.say(f"{self.callsign} passing {self.fix.id}, maintaining heading {int(self.hdg):03d}")
                self.mode = "HDG"
                self.tgt_hdg = self.hdg
                self.fix = None
        elif self.mode == "HOLD" and self.fix is not None:
            self._hold(dt)
        elif self.mode == "RTE" and self.route:
            if self.alt < self.route_min_alt:
                pass                                    # SID: runway heading until safely airborne
            else:
                f = self.route[self.route_i]
                self.tgt_hdg = bearing(self.x, self.y, f.x, f.y)
                lead = max(0.8, min(2.5, self.spd / 3600.0 * 20))
                if dist(self.x, self.y, f.x, f.y) < lead:
                    self.route_i += 1
                    if self.route_i >= len(self.route):
                        if self.runway is None:
                            self.say(f"{self.callsign} end of {self.route_name}, heading {int(self.hdg):03d}")
                        self.mode = "HDG"
                        self.tgt_hdg = self.hdg
                        self.route_i = len(self.route)
            nf = self.next_fix()
            if nf is not None and nf.spd:
                self.tgt_spd = min(self.assigned_spd or self.tgt_spd, nf.spd)
        if self.via and (self.mode == "RTE" or self.runway is not None):
            vt = self._via_target()
            if vt is not None:
                self.tgt_alt = vt

        rw = self.runway
        gs_alt = None
        if rw is not None:
            along, xtk = self.loc_geometry(rw)
            hd = abs(angle_diff(rw.course, self.hdg))
            if not self.established:
                crossed = self._last_xtk is not None and (self._last_xtk > 0) != (xtk > 0)
                lead = max(0.3, self.spd / 3600.0 * 15)       # turn anticipation
                if (self.mode == "HDG" and 0.5 < along < 30 and hd <= 30 and abs(xtk) >= lead
                        and not crossed and abs(xtk) <= 6):
                    # cleared on a heading that won't meet the final (e.g. parallel to it):
                    # the pilot turns to a 30-degree intercept, like a real localizer capture
                    conv = angle_diff(rw.course, self.tgt_hdg) * (1 if xtk > 0 else -1)
                    if conv < 15:
                        self.tgt_hdg = norm360(rw.course - math.copysign(30.0, xtk))
                        self.turn_dir = 0
                if 0.5 < along < 30 and hd <= 70 and (abs(xtk) < lead or crossed):
                    self.established = True
                    self.mode = "APP"
                    self.say(f"{self.callsign} established, runway {rw.id} {rw.airport.id}")
                self._last_xtk = xtk
            if self.established:
                corr = max(-30.0, min(30.0, xtk * 40.0))
                self.tgt_hdg = norm360(rw.course - corr)
                self.turn_dir = 0
                gs_alt = rw.airport.elev + max(0.0, along) * GS_FT_PER_NM
                if along < 12:
                    self.tgt_spd = min(self.tgt_spd, max(self.app_spd + 20, self.app_spd + along * 6))
                if along < 4:
                    self.tgt_spd = self.app_spd
                # outcomes
                above = self.alt - gs_alt
                if along < 3.0 and above > 600:
                    self._go_around("too high")
                    gs_alt = None
                elif along < 3.0 and abs(xtk) > 0.6:
                    self._go_around("not aligned")
                    gs_alt = None
                elif along < 0.25 and self.alt - rw.airport.elev < 250:
                    self.state = DONE
                    self.say(f"LANDED {self.callsign} {rw.airport.id} RWY {rw.id}")
                    self.landed = True
                    return
                elif along < -0.5:
                    self._go_around("missed")
                    gs_alt = None

        # -------- heading
        d = angle_diff(self.tgt_hdg, self.hdg)
        if self.turn_dir and abs(d) > 1:
            d = (d % 360) if self.turn_dir > 0 else -((-d) % 360)
        step = STD_TURN * dt
        if abs(d) <= step:
            self.hdg = self.tgt_hdg
            self.turn_dir = 0
        else:
            self.hdg = norm360(self.hdg + math.copysign(step, d))

        # -------- altitude
        target = self.tgt_alt
        if gs_alt is not None:
            if self.alt > gs_alt + 50:
                target = gs_alt
            elif self.alt < gs_alt:
                target = min(self.tgt_alt, self.alt)
            else:
                target = gs_alt
        mult = 1.5 if self.expedite else 1.0
        climb = self.climb * (0.7 if self.alt > 10000 else 1.0) * mult
        desc = self.descent * mult * (1.3 if gs_alt is not None else 1.0)
        if self.no_climb and target > self.alt:
            target = self.alt
        diff = target - self.alt
        if abs(diff) < 1:
            self.vs = 0.0
            if self.expedite and abs(self.tgt_alt - self.alt) < 1:
                self.expedite = False
        else:
            rate = climb if diff > 0 else -desc
            ch = rate * dt / 60.0
            if abs(ch) >= abs(diff):
                self.alt = target
                self.vs = 0.0
            else:
                self.alt += ch
                self.vs = rate

        # -------- speed
        spd_t = min(self.tgt_spd, self.cruise + 20)
        if self.alt < 10000:
            spd_t = min(spd_t, 250)
        floor = self.app_spd if self.established else self.min_spd
        spd_t = max(spd_t, floor)
        ds = spd_t - self.spd
        acc = (1.5 if ds > 0 else 1.0) * dt
        self.spd = spd_t if abs(ds) <= acc else self.spd + math.copysign(acc, ds)

        # -------- move: true airspeed along the heading, plus the wind
        gs = self.spd * (1 + self.alt / 1000.0 * 0.015)   # crude TAS gain with altitude
        self.x, self.y = move(self.x, self.y, self.hdg, gs * dt / 3600.0)
        wx, wy = Aircraft.WIND
        if wx or wy:
            k = 0.5 if self.alt < 3000 else 1.0
            self.x += wx * k * dt / 3600.0
            self.y += wy * k * dt / 3600.0

    def _go_around(self, why):
        rw = self.runway
        self.say(f"GO AROUND {self.callsign} ({why})")
        self.missed = True
        self.cancel_approach()
        self.mode = "HDG"
        self.tgt_hdg = rw.course if rw else self.hdg
        self.turn_dir = 0
        self.tgt_alt = (rw.airport.elev if rw else 0) + 3000
        self.tgt_alt = round(self.tgt_alt / 100) * 100
        self.tgt_spd = max(self.min_spd + 30, 200)

    def _hold(self, dt):
        f = self.fix
        if self.hold_phase == "TO":
            self.tgt_hdg = bearing(self.x, self.y, f.x, f.y)
            if dist(self.x, self.y, f.x, f.y) < 0.8:
                self.hold_inbound = self.tgt_hdg
                self.hold_phase = "OUT"
                self.hold_timer = 0.0
                self.tgt_hdg = norm360(self.hold_inbound + 180)
                self.turn_dir = 1
        elif self.hold_phase == "OUT":
            if abs(angle_diff(self.tgt_hdg, self.hdg)) < 2:
                self.hold_timer += dt
            if self.hold_timer >= 60:
                self.hold_phase = "BACK"
                self.tgt_hdg = norm360(self.hold_inbound)
                self.turn_dir = 1
        elif self.hold_phase == "BACK":
            if abs(angle_diff(self.tgt_hdg, self.hdg)) < 5:
                self.hold_phase = "TO"
                self.turn_dir = 0
