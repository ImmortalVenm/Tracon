"""The simulation world: traffic, control logic, separation, scoring.

Two rule sets:
  CLASSIC  - follows the TRACON II manual (Wesson International, 1990): tower and
             Center handoff envelopes, departures wait for release, unaccepted
             arrivals hold, the original scoring table (base points, -10 per
             command, -20 per minute of delay, 1,000 per sweep in conflict, ...).
  RELAXED  - the gentler v1.1 rules.
Setup options (both rule sets): weather, wind, pilots, emergencies, equipment.
"""
import math
import random
import time

from . import commands, radio
from .aircraft import Aircraft, INCOMING, OWNED, HANDED, DONE, WAITING
from .geo import angle_diff, bearing, dist, move
from .perf import random_flight

SEP_NM, SEP_FT = 3.0, 1000
FINAL_SEP_NM = 2.5
NEAR_MISS_NM, CRASH_NM, CRASH_FT = 1.0, 0.5, 500
SWEEP = 4.8                                   # seconds per radar sweep
OFFER_TIMEOUT = 60.0

LEVELS = {  # relaxed: spawn interval (s), max aircraft.   classic: aircraft count over 30 minutes
    1: (150, 5, 8), 2: (110, 7, 12), 3: (80, 10, 18), 4: (60, 13, 26), 5: (42, 16, 36),
}
RANKS_RELAXED = [(-10 ** 9, "TRAINEE"), (300, "DEVELOPMENTAL"), (800, "CERTIFIED CONTROLLER"),
                 (1500, "FULL PERFORMANCE LEVEL"), (2500, "SUPERVISOR"), (4000, "TRACON MANAGER")]
# Classic: rank by efficiency = score / points available from the traffic you were given
RANKS_CLASSIC = [(-10 ** 9, "TRAINEE"), (0.25, "DEVELOPMENTAL"), (0.45, "CERTIFIED CONTROLLER"),
                 (0.65, "FULL PERFORMANCE LEVEL"), (0.80, "SUPERVISOR"), (0.92, "SEASONED VETERAN")]

# Original TRACON II scoring table (classic) and the gentler v1.1 values (relaxed)
SCORE = {
    "classic": dict(arr=800, dep=600, ovr=500, per_cmd=10, per_delay_min=20, wrong_speed=100,
                    wrong_alt=250, center_ho=500, missed=250, lost=1500, conflict_sweep=1000,
                    near_miss=5000, pause=10000, weather_sweep=5, request=30, emergency=500,
                    emer_crash=1500),
    "relaxed": dict(arr=100, dep=100, ovr=50, per_cmd=0, per_delay_min=0, wrong_speed=0,
                    wrong_alt=50, center_ho=100, missed=25, lost=150, conflict_sweep=5,
                    near_miss=200, pause=0, weather_sweep=0, request=5, emergency=50,
                    emer_crash=150),
}
WEATHER = {  # tower missed-approach chance, Center "too busy" chance
    "clear": (0.0, 0.0), "minimums": (0.10, 0.0), "turbulent": (0.08, 0.05), "stormy": (0.20, 0.20)}
PILOTS = {   # chance a command is missed, read back wrong, chance per minute of drifting
    "perfect": (0.0, 0.0, 0.0), "average": (0.03, 0.01, 0.03), "lousy": (0.08, 0.05, 0.10)}
EMERGENCIES = {"none": (0.0, 0.0), "maybe": (0.05, 0.15), "nightmare": (0.18, 0.5)}  # per aircraft, airport closure per 10 min

GREEN, YELLOW, RED, CYAN, WHITE, AMBER, GREY = "green", "yellow", "red", "cyan", "white", "amber", "grey"


def type_bonus(a):
    """+100 per step up the type list, military highest (TRACON II manual)."""
    if a.callsign.startswith(("RCH", "REACH", "HERKY")) or a.actype in ("C17", "C130"):
        return 300
    return {"L": 0, "M": 100, "H": 200}.get(a.wake, 100)


class Storm:
    def __init__(self, x, y, r, vx, vy):
        self.x, self.y, self.r, self.vx, self.vy = x, y, r, vx, vy


class Sim:
    def __init__(self, airspace, cfg, audio=None, feed=None, seed=None):
        self.airspace = airspace
        self.cfg = cfg
        self.audio = audio
        self.feed = feed
        self.rng = random.Random(seed)
        self.mode = cfg.get("mode", "classic")            # classic / live-seed / live-watch
        self.rules = cfg.get("rules", "classic")
        self.classic = self.rules == "classic"
        self.S = SCORE["classic" if self.classic else "relaxed"]
        self.level = int(cfg.get("level", 2))
        self.weather = cfg.get("weather", "clear")
        self.pilots = cfg.get("pilots", "perfect")
        self.emergencies = cfg.get("emergencies", "none")
        self.equipment = cfg.get("equipment", "perfect")
        self.shift = float(cfg.get("shift_minutes", 30)) * 60.0
        self.time = 0.0
        self.score = 0
        self.potential = 0
        self.stats = dict(landed=0, departed=0, overflown=0, sep_errors=0, go_arounds=0,
                          handoff_errors=0, exits_bad=0, midair=0, accepted_late=0, near_miss=0,
                          commands=0, delay_min=0, emergencies=0, requests=0)
        self.aircraft = []
        self.log = []
        self.selected = None
        self.next_spawn = 5.0
        self.pairs_in_conflict = {}
        self.near_missed = set()
        self.seen_hex = set()
        self.metar = {}                  # station -> decoded METAR (real weather)
        self.radar = None
        self.seeded = {}                 # hex -> sim aircraft made from a real one (live traffic you control)
        self.live_sync_t = 0.0
        self.over = False
        self.over_reason = ""
        self.no_record = False
        self.lesson = None                 # set by tracon.lessons
        self.free_pause = False            # lessons / demo
        self.auto_traffic = True
        self.show_live_overlay = bool(cfg.get("live_overlay", True))
        self.closed = {}                   # airport id -> reopen time
        self.storms = []
        self._weather_t = 0.0
        self.set_wind(None, 0)
        self.schedule = []
        if self.mode == "classic" and self.classic:
            n = int(cfg.get("traffic_count") or LEVELS.get(self.level, LEVELS[2])[2])
            m = float(cfg.get("traffic_minutes") or 30)
            self._build_schedule(n, m)
        if self.weather == "stormy":
            for _ in range(4):
                self._new_storm(anywhere=True)
        self.say(f"{airspace.name} - {self.mode.upper()} - {self.rules.upper()} RULES - LEVEL {self.level}", CYAN)
        if self.mode == "live-watch":
            self.say("LIVE WATCH: real traffic, display only. Separation alerts shown for interest.", AMBER)

    # ------------------------------------------------------------------ logging
    def say(self, text, color=GREEN):
        self.log.append((self.time, text, color))
        if len(self.log) > 400:
            self.log = self.log[-400:]

    def add_score(self, pts, why):
        if self.mode == "live-watch" or pts == 0:
            return
        self.score += pts
        self.say(f"{'+' if pts > 0 else ''}{pts:,}  {why}", GREEN if pts > 0 else RED)

    def set_wind(self, direction, speed):
        """Wind FROM `direction` at `speed` kt (surface). Aloft: 1.5x, capped at 45 kt."""
        self.wind = (direction, speed)
        if direction is None or not speed:
            Aircraft.WIND = (0.0, 0.0)
            return
        s = min(45.0, speed * 1.5)
        to = math.radians(direction + 180)
        Aircraft.WIND = (s * math.sin(to), s * math.cos(to))

    # ------------------------------------------------------------------ traffic schedule (classic)
    def _build_schedule(self, n, minutes):
        self.total_traffic = getattr(self, "total_traffic", 0) + n
        times = sorted(self.rng.uniform(8, max(60.0, minutes * 60.0)) for _ in range(n))
        for t in times:
            r = self.rng.random()
            kind = "ARR" if r < 0.5 else "DEP" if r < 0.85 else "OVR"
            cs, ty = self._callsign()
            self.schedule.append({"t": t, "kind": kind, "cs": cs, "type": ty})

    def pending(self, horizon=300.0):
        """Aircraft due within 5 minutes (the original's pending flight strips)."""
        return [e for e in self.schedule if e["t"] - self.time <= horizon]

    def _run_schedule(self):
        while self.schedule and self.schedule[0]["t"] <= self.time:
            e = self.schedule[0]
            fn = {"ARR": self.spawn_arrival, "DEP": self.spawn_departure, "OVR": self.spawn_overflight}[e["kind"]]
            if fn(cs=e["cs"], ty=e["type"]):
                self.schedule.pop(0)
            else:
                e["t"] = self.time + 15.0               # spot busy: try again shortly
                self.schedule.sort(key=lambda x: x["t"])
                break

    # ------------------------------------------------------------------ spawning
    def active_count(self):
        return sum(1 for a in self.aircraft if a.state != DONE and not a.live)

    def _clear_spot(self, x, y, alt, nm=8, ft=2000):
        for a in self.aircraft:
            if a.state not in (DONE, WAITING) and dist(a.x, a.y, x, y) < nm and abs(a.alt - alt) < ft:
                return False
        return True

    def _callsign(self):
        taken = {a.callsign for a in self.aircraft} | {e["cs"] for e in getattr(self, "schedule", [])}
        while True:
            cs, t = random_flight(self.rng, military_ok=True)
            if cs not in taken:
                return cs, t

    def _pick_airport(self, departing=False):
        aps = [a for a in self.airspace.airports if not (departing and a.id in self.closed)] or self.airspace.airports
        return self.rng.choices(aps, weights=[a.weight for a in aps])[0]

    def _star_entry(self, fixes):
        """Where a STAR route enters the circle: (x, y, index_of_next_fix)."""
        R = self.airspace.radius - 1.0
        if math.hypot(fixes[0].x, fixes[0].y) <= R:
            f = fixes[0]
            if math.hypot(f.x, f.y) > R * 0.5:
                return f.x, f.y, 1 if len(fixes) > 1 else 0
            x, y = move(0, 0, bearing(0, 0, f.x, f.y), R)
            return x, y, 0
        for i in range(len(fixes) - 1):
            a, b = fixes[i], fixes[i + 1]
            if math.hypot(b.x, b.y) <= R:
                lo, hi = 0.0, 1.0
                for _ in range(30):
                    m = (lo + hi) / 2
                    if math.hypot(a.x + (b.x - a.x) * m, a.y + (b.y - a.y) * m) > R:
                        lo = m
                    else:
                        hi = m
                return a.x + (b.x - a.x) * hi, a.y + (b.y - a.y) * hi, i + 1
        return None

    def _register(self, a, base):
        a.spawn_time = self.time
        a.first_seen = self.time
        a.potential = base + type_bonus(a)
        self.potential += a.potential
        if self.rng.random() < EMERGENCIES.get(self.emergencies, (0, 0))[0]:
            a.emer_at = self.time + self.rng.uniform(60, 420)

    def spawn_arrival(self, cs=None, ty=None):
        sp = self.airspace
        dest = self._pick_airport()
        if dest.stars and self.rng.random() < 0.8 and self._spawn_star_arrival(dest, cs, ty):
            return True
        gate = self.rng.choice(sp.gates)
        alt = gate.in_alt
        x, y = gate.spawn_x, gate.spawn_y
        if not self._clear_spot(x, y, alt):
            return False
        if cs is None:
            cs, ty = self._callsign()
        a = Aircraft(cs, ty, "ARR", x, y, bearing(x, y, dest.x, dest.y), alt, 250)
        if a.cruise < 200:                       # light aircraft come in lower and slower
            a.alt = a.tgt_alt = min(alt, 7000 + 1000 * self.rng.randint(0, 2))
        a.spd = a.tgt_spd = min(250, a.cruise)
        a.dest, a.entry_gate = dest, gate
        a.squawk = f"{self.rng.randint(2, 6)}{self.rng.randint(0, 7)}{self.rng.randint(0, 7)}{self.rng.randint(0, 7)}"
        a.expected = dist(x, y, dest.x, dest.y) / max(120, a.spd) * 3600 + 300
        if self.classic and self.mode == "classic":
            a.set_hold(gate)                     # holds at the inbound fix until you accept
        else:
            a.set_direct(sp.fixes[dest.id])
        self._register(a, self.S["arr"])
        self._offer(a, f"{cs} {ty} from CENTER at {gate.id}, {int(a.alt) // 100:03d}, landing {dest.id}")
        return True

    def _spawn_star_arrival(self, dest, cs=None, ty=None):
        sp = self.airspace
        proc = self.rng.choice(dest.stars)
        trans = self.rng.choice(proc.transitions() or [None])
        fixes = proc.build(trans, dest.active.id)
        if len(fixes) < 2:
            return False
        ent = self._star_entry(fixes)
        if ent is None:
            return False
        x, y, i = ent
        cons = [f.alt[1] for f in fixes[i:i + 3] if f.alt and f.alt[1] and f.alt[1] > 1000]
        alt = max([11000] + cons) if cons else 11000 + 1000 * self.rng.randint(0, 3)
        alt = min(sp.ceiling - 1000, int(round(alt / 1000.0)) * 1000)
        if not self._clear_spot(x, y, alt):
            return False
        if cs is None:
            cs, ty = self._callsign()
        nxt = fixes[min(i, len(fixes) - 1)]
        a = Aircraft(cs, ty, "ARR", x, y, bearing(x, y, nxt.x, nxt.y), alt, 250)
        if a.cruise < 200:
            return False
        a.dest = dest
        name = proc.id + (f".{trans}" if trans else "")
        a.set_route(fixes, name, start=i)
        a.spd = a.tgt_spd = min(250, a.cruise)
        a.expected = dist(x, y, dest.x, dest.y) * 1.3 / 250 * 3600 + 300
        self._register(a, self.S["arr"])
        self._offer(a, f"{cs} {ty} from CENTER on the {name} arrival, {alt // 100:03d}, landing {dest.id}")
        return True

    def _exit_fix_for(self, fixes):
        """Exit target for a SID: its last fix, or the gate in that direction."""
        sp = self.airspace
        last = fixes[-1]
        b = bearing(0, 0, last.x, last.y)
        g = min(sp.gates, key=lambda g: abs(angle_diff(g.bearing, b)))
        if math.hypot(last.x, last.y) > sp.radius * 0.7:
            from .airspace import Fix
            return Fix(last.id, "EXIT", last.x, last.y, g.in_alt, g.exit_alt, b)
        return g

    def spawn_departure(self, cs=None, ty=None):
        sp = self.airspace
        org = self._pick_airport(departing=True)
        rw = org.active
        x, y = move(rw.end_x, rw.end_y, rw.course, 0.6)
        alt = org.elev + 800
        if not self.classic and not self._clear_spot(x, y, alt, nm=5, ft=3000):
            return False
        if cs is None:
            cs, ty = self._callsign()
        a = Aircraft(cs, ty, "DEP", x, y, rw.course, alt, 170)
        a.origin = org
        far = [g for g in sp.gates if dist(g.x, g.y, org.x, org.y) > 30]   # room to climb
        a.exit_gate = self.rng.choice(far or sp.gates)
        a.tgt_alt = int(math.ceil((org.elev + 3000) / 1000.0) * 1000)
        a.tgt_spd = min(230, a.cruise)
        a.spd = min(a.spd, a.cruise)
        via = ""
        if org.sids and a.cruise >= 200:
            proc = self.rng.choice(org.sids)
            trans = self.rng.choice(proc.transitions() or [None])
            fixes = proc.build(trans, rw.id)
            if fixes:
                name = proc.id + (f".{trans}" if trans else "")
                a.set_route(fixes, name)
                a.route_min_alt = org.elev + 1200
                a.exit_gate = self._exit_fix_for(fixes)
                a.via, a.via_top = "C", a.tgt_alt
                via = f" on the {name} departure"
        a.exit_req = a.exit_gate.exit_alt if a.cruise >= 200 else min(a.exit_gate.exit_alt, 8000)
        a.exit_spd = min(a.cruise, 250 if a.exit_req < 10000 else 280)
        a.expected = dist(x, y, a.exit_gate.x, a.exit_gate.y) / 250 * 3600 + 240
        self._register(a, self.S["dep"])
        if self.classic and self.mode == "classic":
            a.state = WAITING                     # on the ground until you release it
            a.offer_time = self.time
            self.aircraft.append(a)
            self.say(f"TOWER: {cs} {ty} ready RWY {rw.id} at {org.id}{via}, exit {a.exit_gate.id} "
                     f"{a.exit_req // 100:03d}/{a.exit_spd} - request release (ENTER)", CYAN)
            if self.audio:
                self.audio.play("handoff")
            return True
        self._offer(a, f"{cs} {ty} departing {org.id} RWY {rw.id}{via}, exit {a.exit_gate.id} at "
                       f"{a.exit_req // 100:03d}+")
        return True

    def spawn_overflight(self, cs=None, ty=None):
        sp = self.airspace
        g1 = self.rng.choice(sp.gates)
        far = [g for g in sp.gates if abs(angle_diff(g.bearing, g1.bearing)) > 100]
        g2 = self.rng.choice(far or sp.gates)
        alt = self.rng.choice([11000, 12000, 13000, 14000, 15000, 16000])
        if not self._clear_spot(g1.spawn_x, g1.spawn_y, alt):
            return False
        if cs is None:
            cs, ty = self._callsign()
        x, y = g1.spawn_x, g1.spawn_y
        a = Aircraft(cs, ty, "OVR", x, y, bearing(x, y, g2.x, g2.y), alt, 280)
        if a.cruise < 200:
            alt = a.alt = a.tgt_alt = self.rng.choice([6500, 7500, 8500, 9500])
        a.spd = a.tgt_spd = min(280, a.cruise)
        a.entry_gate, a.exit_gate = g1, g2
        a.orig_alt, a.exit_spd = alt, int(a.spd)
        a.exit_req = alt if self.classic else min(alt, g2.exit_alt)
        a.expected = dist(x, y, g2.x, g2.y) / max(150, a.spd) * 3600 + 150
        if self.classic and self.mode == "classic" and dist(x, y, g1.x, g1.y) > 2:
            a.set_hold(g1)
        else:
            a.set_direct(g2)
        self._register(a, self.S["ovr"])
        self._offer(a, f"{cs} {ty} overflight {g1.id} to {g2.id} at {alt // 100:03d}")
        return True

    def _offer(self, a, text):
        a.state = INCOMING
        a.offer_time = self.time
        self.aircraft.append(a)
        self.say(f"HANDOFF {text}", CYAN)
        if self.audio:
            self.audio.play("handoff")

    def _auto_spawn(self, dt):
        if self.mode == "live-watch" or not self.auto_traffic:
            return
        if self.mode == "classic" and self.classic:
            self._run_schedule()
            return
        live_mode = self.mode == "live-seed"
        if live_mode and not self.cfg.get("fill_with_sim", True):
            return
        interval, cap, _ = LEVELS.get(self.level, LEVELS[2])
        if live_mode:
            cap = max(2, cap // 2)        # live traffic is the main course; sim fills gaps
        self.next_spawn -= dt
        if self.next_spawn > 0 or self.active_count() >= cap:
            return
        r = self.rng.random()
        ok = (self.spawn_arrival() if r < 0.55 else
              self.spawn_departure() if r < 0.88 else self.spawn_overflight())
        self.next_spawn = (interval * self.rng.uniform(0.7, 1.3)) if ok else 5.0

    # ------------------------------------------------------------------ live data
    def _sync_live(self):
        if self.feed is None:
            return
        snap = self.feed.snapshot(max_age=60)
        sp = self.airspace
        live = {a.hex: a for a in self.aircraft if a.live}
        now = time.time()
        for t in snap:
            if t["lat"] is None or t["lon"] is None:
                continue
            x, y = sp.proj.to_xy(t["lat"], t["lon"])
            sa = self.seeded.get(t["hex"])
            if sa is not None and sa.state != DONE:
                gs_r = t["gs"] or sa.spd
                trk_r = t["track"] if t["track"] is not None else sa.hdg
                alt_r = t["alt"] or sa.alt
                if t["t"] != getattr(sa, "real_t_feed", None):
                    sa.real_t_feed = t["t"]
                    sa.real = (x, y, alt_r, trk_r, gs_r, now)
                    if sa.follow_real:              # still the real flight: show it where it really is
                        sa.x, sa.y, sa.alt, sa.hdg, sa.spd = x, y, alt_r, trk_r, gs_r
                        sa.tgt_alt, sa.tgt_hdg, sa.tgt_spd = alt_r, trk_r, gs_r
                        sa.vs = t["vr"] or 0.0
                continue
            if math.hypot(x, y) > sp.radius + 15:
                continue
            alt = t["alt"] or 0.0
            gs = t["gs"] or 0.0
            trk = t["track"] if t["track"] is not None else 0.0
            cs = (t["callsign"] or t["hex"].upper())[:8]
            if t["ground"] or alt < 200:
                continue
            want_watch = self.mode == "live-watch" or (self.show_live_overlay and self.mode != "live-seed")
            above = alt > sp.ceiling + 500          # high traffic belongs to Center: display only
            if self.mode == "live-seed":
                want_watch = above
            if (self.mode == "live-seed" and not above and t["hex"] not in self.seen_hex
                    and math.hypot(x, y) < sp.radius - 2):
                cap = LEVELS.get(self.level, LEVELS[2])[1]
                if self.active_count() < cap + 4:
                    self.seen_hex.add(t["hex"])
                    self._seed(t, x, y, alt, gs, trk, cs)
                continue
            if want_watch and t["hex"] not in self.seen_hex:
                a = live.pop(t["hex"], None)
                if a is None:
                    a = Aircraft(cs, t["type"] or "", "LIVE", x, y, trk, alt, gs)
                    a.live, a.hex, a.state = True, t["hex"], OWNED
                    self.aircraft.append(a)
                if t["t"] != a.last_live:
                    a.x, a.y, a.alt, a.spd, a.hdg = x, y, alt, gs, trk
                    a.vs = t["vr"] or 0.0
                    a.callsign = cs
                    a.actype = t["type"] or a.actype
                    a.last_live = t["t"]
        for a in live.values():     # vanished from feed
            a.state = DONE
        for hx, sa in list(self.seeded.items()):
            if sa.state == DONE:
                del self.seeded[hx]
                continue
            seen = getattr(sa, "real", None)
            if sa.follow_real and seen and now - seen[5] > 45:
                # the real flight landed or dropped off the feed while it was still flying itself
                near = min(sp.airports, key=lambda ap: dist(sa.x, sa.y, ap.x, ap.y))
                low = dist(sa.x, sa.y, near.x, near.y) < 8 and sa.alt < near.elev + 2500
                sa.state = DONE
                self.say(f"{sa.callsign} {'landed at ' + near.id if low else 'left radar coverage'} "
                         f"(real flight, no instructions from you) - no score", GREY)

    def _seed(self, t, x, y, alt, gs, trk, cs):
        """Turn a real aircraft into a controllable sim aircraft (live-seed mode)."""
        sp = self.airspace
        vr = t["vr"] or 0.0
        near = min(sp.airports, key=lambda ap: dist(x, y, ap.x, ap.y))
        dn = dist(x, y, near.x, near.y)
        actype = t["type"] or "B738"
        if any(a.callsign == cs for a in self.aircraft if a.state != DONE):
            cs = cs + "X"
        a = Aircraft(cs, actype, "ARR", x, y, trk, int(round(alt / 100) * 100), max(gs, 120))
        a.hex = t["hex"]
        a.tgt_spd = min(280, max(gs, 140))
        exit_gate = min(sp.gates, key=lambda g: abs(angle_diff(g.bearing, trk)))
        if dn < 15 and alt < near.elev + 6000 and vr > 300:
            a.kind, a.origin, a.exit_gate = "DEP", near, exit_gate
            a.tgt_alt = max(a.alt, round((near.elev + 5000) / 1000) * 1000)
            what = f"departing {near.id}, via {exit_gate.id}"
            base = self.S["dep"]
        elif (dn < 15 and alt < near.elev + 6000) or (vr < -500 and alt < 12000):
            ahead = [ap for ap in sp.airports
                     if abs(angle_diff(bearing(x, y, ap.x, ap.y), trk)) < 60] or [near]
            dest = near if dn < 15 else min(ahead, key=lambda ap: dist(x, y, ap.x, ap.y))
            a.kind, a.dest = "ARR", dest
            what = f"landing {dest.id}"
            base = self.S["arr"]
        else:
            a.kind, a.exit_gate = "OVR", exit_gate
            a.orig_alt = a.alt
            what = f"overflight via {exit_gate.id}"
            base = self.S["ovr"]
        a.exit_req = int(getattr(a, "orig_alt", None) or (exit_gate.exit_alt if a.kind == "DEP" else 0))
        a.exit_spd = int(min(280, max(gs, 200)))
        a.tgt_alt = min(a.tgt_alt, sp.ceiling)
        a.expected = 900
        a.follow_real = True
        a.real = (x, y, alt, trk, gs, time.time())
        self.seeded[t["hex"]] = a
        self._register(a, base)
        self._offer(a, f"{cs} {actype} (LIVE) {int(a.alt) // 100:03d} {what}")

    # ------------------------------------------------------------------ commands
    def command(self, text):
        try:
            ac, acts = commands.parse(self, text, self.selected)
        except commands.CommandError as e:
            self.say(f"?? {e}", RED)
            if self.audio:
                self.audio.play("error")
            return False
        self.selected = ac
        if not acts:
            return True
        if ac.state == DONE:
            self.say(f"{ac.callsign} no longer on frequency", RED)
            return False
        db = [x for x in acts if x[0] == "DB"]
        if db:                                   # display-only: works on any aircraft state
            n = db[-1][1]
            ac.db_off = None
            ac.db_key = None if n == 5 else n
            acts = [x for x in acts if x[0] != "DB"]
            if not acts:
                return True
        said = []                                # (verb, phrase) for the radio
        if any(v == "ACC" for v, _ in acts):
            if ac.state == WAITING:
                return self._release(ac)
            if ac.state == INCOMING:
                self._accept(ac)
                said.append(("ACC", "radar contact"))
            acts = [x for x in acts if x[0] != "ACC"]
        if ac.state == WAITING:
            self.say(f"{ac.callsign} is waiting on the ground - release it first (ENTER)", RED)
            return False
        if ac.state == INCOMING:
            self.say(f"{ac.callsign} not yours yet - accept the handoff first (ENTER)", RED)
            return False
        if ac.state == HANDED:
            self.say(f"{ac.callsign} already handed off", RED)
            return False
        if ac.emer and not ac.emer["ack"]:
            ac.emer["ack"] = True
        if getattr(ac, "follow_real", False) and any(v != "HO" for v, _ in acts):
            ac.follow_real = False             # from now on it's yours, not the real flight

        # pilot proficiency: a missed transmission, or a wrong readback
        miss_p, wrong_p, _ = PILOTS.get(self.pilots, PILOTS["perfect"])
        if ac.wake == "L":
            miss_p, wrong_p = miss_p * 2, wrong_p * 2
        control = [x for x in acts if x[0] not in ("HO",)]
        missed = bool(control) and self.rng.random() < miss_p
        wrong = (not missed) and bool(control) and self.rng.random() < wrong_p

        for verb, arg in acts:
            if verb != "HO":
                ac.cmd_count += 1
                self.stats["commands"] += 1
            if missed and verb != "HO":
                continue
            if wrong and verb == "HDG":
                h, d = arg
                arg = (int((h + self.rng.choice([-1, 1]) * self.rng.choice([10, 20, 30]) - 1) % 360) + 1, d)
                wrong = False
            elif wrong and verb == "ALT":
                arg = max(1000, min(self.airspace.ceiling, arg + self.rng.choice([-1000, 1000])))
                wrong = False
            out = self._do(ac, verb, arg)
            if out is False:
                return False
            if out:
                said.append((verb, out))
        if said or missed:
            ctl = radio.controller_line(ac.callsign, [(v, t) for v, t in said] if not missed else
                                        [(v, self._phrase(v, a)) for v, a in acts])
            self.say("› " + ctl, WHITE)
            if missed:
                self.say(f"   ({ac.callsign}: no reply - say it again)", GREY)
            elif said:
                rb = radio.readback(ac.callsign, said)
                self.say("‹ " + rb, GREEN)
                if self.audio:
                    self.audio.speak(rb)
        self._check_request(ac)
        return True

    @staticmethod
    def _phrase(verb, arg):
        if verb == "HDG":
            h, d = arg
            return ("turn left" if d < 0 else "turn right" if d > 0 else "fly") + f" heading {h:03d}"
        if verb == "ALT":
            return f"maintain {arg:,}"
        if verb == "SPD":
            return f"speed {arg}"
        if verb in ("DCT", "HOLD"):
            return f"{verb.lower()} {arg.id}"
        return verb.lower()

    def _do(self, ac, verb, arg):
        """Execute one instruction. Returns the phrase, None (nothing said) or False (abort)."""
        if verb == "HDG":
            h, d = arg
            ac.set_heading(h, d)
            return ("turn left" if d < 0 else "turn right" if d > 0 else "fly") + f" heading {h:03d}"
        if verb == "ALT":
            if ac.no_climb and arg > ac.alt + 50:
                self.say(f"{ac.callsign}: unable to climb, {ac.emer['kind'].lower() if ac.emer else 'emergency'}", YELLOW)
                return None
            word = "climb" if arg > ac.alt + 50 else "descend" if arg < ac.alt - 50 else "maintain"
            ac.tgt_alt = arg
            ac.expedite = False
            if ac.via == "C":
                ac.via_top = arg
                return f"climb via the SID, except maintain {radio.alt_words(arg)}"
            ac.via = None
            return f"{word} and maintain {radio.alt_words(arg)}"
        if verb == "RTE":
            if ac.resume_route():
                return f"resume {ac.route_name}, direct {ac.route[ac.route_i].id}"
            if ac.kind == "DEP" and ac.exit_gate is not None:
                ac.set_direct(ac.exit_gate)
                return f"resume own navigation, direct {ac.exit_gate.id}"
            if ac.kind == "OVR" and ac.exit_gate is not None:
                ac.set_direct(ac.exit_gate)
                ac.tgt_spd = getattr(ac, "exit_spd", ac.tgt_spd)
                return f"resume normal speed and navigation, direct {ac.exit_gate.id}"
            self.say(f"{ac.callsign}: no route to resume", YELLOW)
            return None
        if verb == "VIA":
            if not ac.route:
                self.say(f"{ac.callsign}: unable, no published route", YELLOW)
                return None
            if ac.mode != "RTE":
                ac.resume_route()
            ac.via = arg
            if arg == "C":
                ac.via_top = max(ac.tgt_alt, ac.via_top or 0)
            return ("descend" if arg == "D" else "climb") + f" via the {ac.route_name}"
        if verb == "SPD":
            lo = ac.app_spd if ac.established else ac.min_spd
            if arg < lo:
                self.say(f"{ac.callsign}: unable {arg}, minimum {lo}", YELLOW)
                return None
            if ac.no_climb and arg > ac.spd + 5:
                self.say(f"{ac.callsign}: unable to speed up", YELLOW)
                return None
            word = "reduce speed to" if arg < ac.spd - 5 else "increase speed to" if arg > ac.spd + 5 else "maintain"
            ac.tgt_spd = arg
            ac.assigned_spd = arg
            return f"{word} {arg}"
        if verb == "DCT":
            ac.set_direct(arg)
            return f"proceed direct {arg.id}"
        if verb == "HOLD":
            ac.set_hold(arg)
            return f"hold at {arg.id}, right turns"
        if verb == "APP":
            if ac.kind != "ARR" and not ac.emer:
                self.say(f"{ac.callsign}: unable, we're {'an overflight' if ac.kind == 'OVR' else 'a departure'}", YELLOW)
                return None
            rw, kind = arg
            if self.classic:
                return self._tower_handoff(ac, rw, kind)
            return self._clear_approach(ac, rw, kind)
        if verb == "EXP":
            ac.expedite = True
            return "expedite"
        if verb == "GA":
            if ac.runway or ac.established:
                ac._go_around("controller")
                self.stats["go_arounds"] += 1
                self.add_score(-self.S["missed"], f"{ac.callsign} go-around")
            return "go around"
        if verb == "HO":
            return self._handoff(ac) or False
        return None

    def _clear_approach(self, ac, rw, kind):
        ap = rw.airport
        proc = None
        if kind and kind != "VIS":
            proc = next((p for p in ap.approaches if p.id == kind), None) or ap.best_approach(rw, kind)
            if proc is None and ap.approaches:
                self.say(f"{ac.callsign}: unable, no such approach to runway {rw.id} at {ap.id}", YELLOW)
                return None
        elif kind is None:
            proc = ap.best_approach(rw)
        ac.dest = ap
        spliced = ac.splice_approach(proc)
        ac.clear_approach(rw)
        what = proc.name if proc else ("visual approach runway " + rw.id if kind == "VIS"
                                       else f"approach runway {rw.id}")
        return f"cleared {what}" + (" (via the procedure)" if spliced else "")

    # ---------------------------------------------------------------- handoffs
    def _accept(self, ac):
        ac.state = OWNED
        if ac.mode == "HOLD" and ac.fix is not None and ac.fix.kind == "GATE":
            if ac.kind == "ARR" and ac.dest is not None and not ac.route:
                ac.set_direct(self.airspace.fixes[ac.dest.id])
            elif ac.kind == "OVR" and ac.exit_gate is not None:
                ac.set_direct(ac.exit_gate)
        late = self.time - ac.offer_time - OFFER_TIMEOUT
        if late > 0 and not self.classic:
            self.stats["accepted_late"] += 1

    def _release(self, ac):
        org = ac.origin
        if org is not None and org.id in self.closed:
            self.say(f"TOWER: {org.id} is closed - can't release {ac.callsign} yet", YELLOW)
            return False
        if ac.release_at is not None:
            self.say(f"TOWER: {ac.callsign} already released, rolling shortly", GREY)
            return True
        ac.release_at = self.time + self.rng.uniform(35, 65)
        self.say(f"› TOWER, {radio.callsign_words(ac.callsign)} RELEASED", WHITE)
        self.say(f"‹ {radio.callsign_words(ac.callsign)} RELEASED, OFF IN ABOUT A MINUTE", GREEN)
        return True

    def _tower_check(self, ac, rw):
        """TRACON II: within 200 ft of the FAF altitude and within 30 degrees of the final
        approach heading. Plus common sense: on the approach side, near the FAF."""
        along, xtk = ac.loc_geometry(rw)
        hd = abs(angle_diff(rw.course, ac.hdg))
        alt_err = ac.alt - rw.faf_alt
        tol = 500 if ac.emer else 200
        if rw.airport.id in self.closed:
            return f"{rw.airport.id} is closed"
        if along < rw.faf_dist - 1.0:
            return "inside the final approach fix"
        if along > rw.faf_dist + 12 or abs(xtk) > 4:
            return f"not near the final approach (fix {rw.faf_id})"
        if hd > 30:
            return f"intercept angle {int(hd)} deg (30 max)"
        if abs(alt_err) > tol:
            return f"{'too high' if alt_err > 0 else 'too low'} ({int(ac.alt):,} ft, FAF {rw.faf_alt:,})"
        return None

    def _tower_handoff(self, ac, rw, kind):
        why = self._tower_check(ac, rw)
        if why is None and self.rng.random() < WEATHER.get(self.weather, (0, 0))[0]:
            # tower accepts, but the weather makes it go around later
            ac.weather_miss = True
        if why is not None:
            self.stats["go_arounds"] += 1
            self.add_score(-self.S["missed"], f"{ac.callsign} missed approach - {why}")
            ac.set_heading(rw.course)
            self.say(f"TOWER: {ac.callsign} unable, {why} - missed approach, back to you", RED)
            if self.audio:
                self.audio.play("alert")
            return f"cleared approach runway {rw.id}, contact tower"
        ac.dest = rw.airport
        ac.clear_approach(rw)
        ac.state = HANDED
        ac.handed_t = self.time
        return f"cleared approach runway {rw.id}, contact {rw.airport.id} tower"

    def _handoff(self, ac):
        if ac.kind == "ARR" or (ac.emer and ac.dest is not None):
            rw = ac.runway or (ac.dest.active if ac.dest else None)
            if rw is None:
                return None
            if self.classic:
                return self._tower_handoff(ac, rw, None)
            if not ac.established:
                self.say(f"TOWER: {ac.callsign} not established - unable", YELLOW)
                return None
            ac.state = HANDED
            return f"contact {ac.dest.id} tower"
        gate = ac.exit_gate
        if self.classic and gate is not None:
            d = self.exit_dist(ac)
            if d > 5.0:
                where = gate.id if self.gate_inside(gate) else f"the edge of your airspace toward {gate.id}"
                self.say(f"CENTER: {ac.callsign}, can't see you yet - hand off within 5 NM of {where} "
                         f"({d:.0f} NM now)", YELLOW)
                return None
            if self.rng.random() < WEATHER.get(self.weather, (0, 0))[1]:
                self.say(f"CENTER: unable {ac.callsign}, too busy - try again in a moment", YELLOW)
                return None
        ac.state = HANDED
        ac.handed_t = self.time
        if self.classic and gate is not None:
            self._score_exit_handoff(ac)
        return "contact center"

    def gate_inside(self, gate):
        return math.hypot(gate.x, gate.y) <= self.airspace.radius

    def exit_dist(self, ac):
        """How far an aircraft is from where Center wants it handed off (NM). Usually its exit fix;
        when the fix is beyond the radar circle (real FAA routes), the edge of the circle toward it."""
        g = ac.exit_gate
        if g is None:
            return 0.0
        if self.gate_inside(g):
            return dist(ac.x, ac.y, g.x, g.y)
        R = self.airspace.radius
        r = math.hypot(ac.x, ac.y)
        toward = abs(angle_diff(bearing(ac.x, ac.y, g.x, g.y), ac.hdg)) <= 60
        if toward:
            return max(0.0, (R - 3.0) - r)
        k = (R - 3.0) / max(1e-6, math.hypot(g.x, g.y))
        return dist(ac.x, ac.y, g.x * k, g.y * k)

    def _score_exit_handoff(self, ac):
        req_alt = getattr(ac, "exit_req", 0)
        req_spd = getattr(ac, "exit_spd", 0)
        if req_alt and abs(ac.alt - req_alt) > 300:
            self.stats["handoff_errors"] += 1
            self.add_score(-self.S["wrong_alt"], f"{ac.callsign} wrong altitude at handoff "
                                                 f"({int(ac.alt) // 100:03d}, wanted {req_alt // 100:03d})")
        if req_spd and abs(ac.spd - req_spd) > 20:
            self.add_score(-self.S["wrong_speed"], f"{ac.callsign} wrong speed at handoff "
                                                   f"({int(ac.spd)}, wanted {req_spd})")
        self._award(ac, "DEP" if ac.kind == "DEP" else "OVR")

    def _award(self, ac, kind):
        """Base + type bonus - commands - delay (TRACON II scoring)."""
        base = {"ARR": self.S["arr"], "DEP": self.S["dep"], "OVR": self.S["ovr"]}[kind]
        tb = type_bonus(ac) if self.classic else 0
        cmds = ac.cmd_count * self.S["per_cmd"]
        delay_min = max(0.0, (self.time - getattr(ac, "spawn_time", self.time)) - getattr(ac, "expected", 1e9)) / 60.0
        dly = int(delay_min * self.S["per_delay_min"])
        bonus = self.S["emergency"] if ac.emer else 0
        total = base + tb - cmds - dly + bonus
        self.stats["delay_min"] += int(delay_min)
        what = {"ARR": f"landed {ac.dest.id if ac.dest else ''}", "DEP": "departure handed off",
                "OVR": "overflight handed off"}[kind]
        detail = []
        if self.classic:
            detail.append(f"{base}")
            if tb:
                detail.append(f"+{tb} type")
            if cmds:
                detail.append(f"-{cmds} for {ac.cmd_count} cmds")
            if dly:
                detail.append(f"-{dly} delay {delay_min:.0f} min")
            if bonus:
                detail.append(f"+{bonus} emergency")
        self.add_score(total, f"{ac.callsign} {what}" + (f"  ({' '.join(detail)})" if detail else ""))
        if kind == "DEP":
            self.stats["departed"] += 1
        elif kind == "OVR":
            self.stats["overflown"] += 1

    # ------------------------------------------------------------------ main loop
    def update(self, dt):
        if self.over:
            return
        self.time += dt
        if self.feed is not None and (self.time - self.live_sync_t > 1.0):
            self.live_sync_t = self.time
            self._sync_live()
            if not self.feed.last_ok and self.time > 25 and not getattr(self, "_feed_warned", False):
                self._feed_warned = True
                fill = self.mode == "live-seed" and self.cfg.get("fill_with_sim", True)
                self.say(f"Can't reach live traffic ({self.feed.name}: {str(self.feed.status)[:60]}). "
                         + ("Simulated aircraft will fill in." if fill else "Check your internet / SDR settings."),
                         YELLOW)
        self._auto_spawn(dt)
        self._weather_events(dt)

        sp = self.airspace
        for a in self.aircraft:
            if a.state == DONE:
                continue
            if a.state == WAITING:
                self._waiting(a)
                continue
            prev = a.state
            a.update(dt)
            for ev in a.events:
                ga = ev.startswith("GO AROUND")
                self.say(ev, RED if ga else GREEN)
                if ga and "controller" not in ev:
                    self.stats["go_arounds"] += 1
                    if prev == HANDED:              # tower sends it back to you
                        a.state = OWNED
                        self.say(f"TOWER: {a.callsign} missed approach, back to you", YELLOW)
                    if "weather" not in ev:          # weather go-arounds aren't your fault
                        self.add_score(-self.S["missed"], f"{a.callsign} missed approach")
                    if self.audio:
                        self.audio.play("alert")
            a.events.clear()
            if a.live:
                if math.hypot(a.x, a.y) > sp.radius + 20:
                    a.state = DONE
                continue
            if a.state == HANDED and getattr(a, "weather_miss", False) and a.established:
                along, _ = a.loc_geometry(a.runway)
                if along < 1.5:
                    a.weather_miss = False
                    self.say(f"TOWER: {a.callsign} went around - weather below minimums", YELLOW)
                    a._go_around("weather")
                    a.state = OWNED
                    continue
            if a.state == DONE and a.landed:
                self._landed(a, prev)
                continue
            if a.state == INCOMING and self.time - a.offer_time > OFFER_TIMEOUT and not self.classic:
                a.state = OWNED
                self.stats["accepted_late"] += 1
                self.add_score(-25, f"{a.callsign} handoff not accepted in time")
            r = math.hypot(a.x, a.y)
            if r <= sp.radius:
                a.inside_once = True
            elif a.state != INCOMING and getattr(a, "inside_once", False):
                # radar sees past the sector line: arrivals get a 10 NM margin for vectoring
                if a.kind != "ARR" or a.state == HANDED or r > sp.radius + 10:
                    self._exited(a)
            if a.state == OWNED:
                self._emergency(a)
                self._requests(a)
                self._drift(a, dt)
            self._equipment(a)

        self._separation(dt)
        self.aircraft = [a for a in self.aircraft if a.state != DONE]
        if self.selected is not None and self.selected.state == DONE:
            self.selected = None
        for apt, t in list(self.closed.items()):
            if self.time >= t:
                del self.closed[apt]
                self.say(f"TOWER: {apt} runway open again", CYAN)

        if self.lesson is not None:
            self.lesson.tick(self)
        elif self.mode != "live-watch":
            if self.mode == "classic" and self.classic:
                if not self.schedule and not any(not a.live for a in self.aircraft) and self.time > 30:
                    self.end("ALL TRAFFIC HANDLED")
            elif self.shift > 0 and self.time >= self.shift:
                self.end("SHIFT COMPLETE")
            if not self.over and not self.classic and self.score <= -1000:
                self.end("RELIEVED OF DUTY")
            if not self.over and self.classic and self.score < -max(10000, self.potential):
                self.end("RELIEVED OF DUTY")

    def _waiting(self, a):
        if a.release_at is not None and self.time >= a.release_at:
            org = a.origin
            rw = org.active
            a.x, a.y = move(rw.end_x, rw.end_y, rw.course, 0.6)
            a.hdg = a.tgt_hdg = rw.course
            a.alt = org.elev + 800
            a.state = OWNED
            a.first_seen = self.time
            a.age = 0.0
            self.say(f"‹ {radio.callsign_words(a.callsign)} AIRBORNE RWY {rw.id}, "
                     f"PASSING {int(a.alt):,} FOR {a.tgt_alt:,}", GREEN)
            return
        waited = self.time - a.offer_time
        if a.release_at is None and waited > 180 and not getattr(a, "complained", False):
            a.complained = True
            self.say(f"‹ {radio.callsign_words(a.callsign)}: WE'VE BEEN WAITING {int(waited // 60)} MINUTES "
                     f"FOR RELEASE", YELLOW)

    def _landed(self, a, prev):
        self.stats["landed"] += 1
        if self.classic:
            self._award(a, "ARR")
        else:
            self.add_score(self.S["arr"] + (self.S["emergency"] if a.emer else 0),
                           f"{a.callsign} landed {a.dest.id if a.dest else ''}")
            if prev == OWNED:
                self.stats["handoff_errors"] += 1
                self.add_score(-25, f"{a.callsign} not handed to tower")
        if self.audio:
            self.audio.play("land")

    def _exited(self, a):
        handed = a.state == HANDED
        a.state = DONE
        if getattr(a, "follow_real", False) and not handed:
            self.say(f"{a.callsign} continued on its real route (you hadn't given it instructions) - no score",
                     GREY)
            return
        if a.kind == "ARR" and not handed:
            self.stats["exits_bad"] += 1
            self.add_score(-self.S["lost"], f"{a.callsign} ARRIVAL LEFT YOUR AIRSPACE")
            return
        if self.classic:
            if not handed:
                self.stats["exits_bad"] += 1
                self.stats["handoff_errors"] += 1
                self.add_score(-self.S["center_ho"], f"{a.callsign} left without a handoff to Center")
            return
        gate = a.exit_gate
        req = getattr(a, "exit_req", gate.exit_alt if gate else 0)
        problems = []
        if not handed:
            problems.append(("no handoff", -100))
        if gate and abs(angle_diff(bearing(0, 0, gate.x, gate.y), bearing(0, 0, a.x, a.y))) > 15:
            problems.append((f"wrong exit (wanted {gate.id})", -50))
        if a.alt < req - 100:
            problems.append((f"low exit ({int(a.alt) // 100:03d} < {req // 100:03d})", -50))
        if problems:
            self.stats["exits_bad"] += 1
            if not handed:
                self.stats["handoff_errors"] += 1
            for why, pts in problems:
                self.add_score(pts, f"{a.callsign} {why}")
        elif a.kind == "DEP":
            self.stats["departed"] += 1
            self.add_score(self.S["dep"], f"{a.callsign} departure exit {gate.id}")
        else:
            self.stats["overflown"] += 1
            self.add_score(self.S["ovr"], f"{a.callsign} overflight exit {gate.id}")

    # ------------------------------------------------------------------ events
    def _drift(self, a, dt):
        p = PILOTS.get(self.pilots, PILOTS["perfect"])[2] * (2 if a.wake == "L" else 1)
        if p and self.rng.random() < p * dt / 60.0 and not a.established:
            if self.rng.random() < 0.5 and abs(a.alt - a.tgt_alt) < 50:
                a.tgt_alt += self.rng.choice([-200, 200])
                self.say(f"{a.callsign} drifting off altitude", GREY)
            elif a.mode == "HDG":
                a.tgt_hdg = (a.tgt_hdg + self.rng.choice([-10, 10])) % 360
        if self.weather == "turbulent" and self.rng.random() < 0.02 * dt:
            a.alt += self.rng.choice([-150, -100, 100, 150])
            a.spd += self.rng.choice([-8, 8])

    def _emergency(self, a):
        at = getattr(a, "emer_at", None)
        if a.emer is None and at is not None and self.time >= at:
            kind = self.rng.choice(["FUEL", "ENGINE", "FIRE"])
            deadline = {"FUEL": 600, "ENGINE": 720, "FIRE": 480}[kind]
            a.emer = dict(kind=kind, deadline=self.time + deadline, declared=self.time, ack=False, mayday=False)
            a.no_climb = kind in ("FUEL", "ENGINE")
            if kind == "ENGINE":
                a.tgt_spd = min(a.tgt_spd, a.spd)
            near = min(self.airspace.airports, key=lambda ap: dist(a.x, a.y, ap.x, ap.y))
            what = {"FUEL": "minimum fuel", "ENGINE": "engine failure", "FIRE": "smoke in the cabin"}[kind]
            self.stats["emergencies"] += 1
            self.say(f"‹ {radio.callsign_words(a.callsign)}: DECLARING AN EMERGENCY, {what.upper()}, "
                     f"REQUEST NEAREST AIRPORT ({near.id} {dist(a.x, a.y, near.x, near.y):.0f} NM)", RED)
            if self.audio:
                self.audio.play("alert")
            return
        e = a.emer
        if e is None:
            return
        if not e["ack"] and not e["mayday"] and self.time - e["declared"] > 60:
            e["mayday"] = True
            e["deadline"] -= 120
            self.say(f"‹ MAYDAY MAYDAY MAYDAY, {radio.callsign_words(a.callsign)}", RED)
            if self.audio:
                self.audio.play("alert")
        if e["kind"] == "ENGINE" and a.alt > 3000 and not a.runway:
            a.tgt_alt = min(a.tgt_alt, a.alt - 1)        # drifting down
        if self.time >= e["deadline"]:
            a.state = DONE
            self.add_score(-self.S["emer_crash"], f"*** {a.callsign} CRASHED ({e['kind'].lower()} emergency) ***")
            if self.audio:
                self.audio.play("alert")

    def _requests(self, a):
        if a.emer:
            return
        r = a.req
        if r is None:
            if self.time - getattr(a, "last_req", -999) < 240 or self.rng.random() > 0.0008:
                return
            a.last_req = self.time
            if (a.kind == "DEP" and a.exit_gate is not None and a.exit_gate.id in self.airspace.fixes
                    and not (a.mode == "DCT" and a.fix is a.exit_gate)):
                a.req = dict(kind="DCT", value=a.exit_gate.id, text=f"REQUEST DIRECT {a.exit_gate.id}")
            elif a.kind == "OVR":
                v = int(a.alt + self.rng.choice([-2000, 2000]))
                if 6000 <= v <= self.airspace.ceiling:
                    a.req = dict(kind="ALT", value=v, text=f"REQUEST {radio.alt_words(v)} FOR THE RIDE")
            elif a.kind == "ARR" and a.dest is not None and a.alt > a.dest.elev + 7000 and a.tgt_alt >= a.alt - 50:
                a.req = dict(kind="LOWER", value=0, text="REQUEST LOWER")
            if a.req:
                a.req.update(since=self.time, last=self.time)
                self.stats["requests"] += 1
                self.say(f"‹ {radio.callsign_words(a.callsign)}, {a.req['text']}", YELLOW)
            return
        if self.time - r["last"] > 90:
            r["last"] = self.time
            self.say(f"‹ {radio.callsign_words(a.callsign)}, AGAIN, {r['text']}", YELLOW)

    def _check_request(self, a):
        r = a.req
        if not r:
            return
        ok = ((r["kind"] == "DCT" and a.mode == "DCT" and a.fix is not None and a.fix.id == r["value"]) or
              (r["kind"] == "ALT" and a.tgt_alt == r["value"]) or
              (r["kind"] == "LOWER" and a.tgt_alt < a.alt - 500) or
              (r["kind"] == "DEV" and abs(angle_diff(a.tgt_hdg, r["value"])) >= 15))
        if ok:
            a.req = None
            self.add_score(self.S["request"], f"{a.callsign} request granted")

    def _equipment(self, a):
        if self.equipment == "unreliable" and self.rng.random() < 0.0015:
            a.tag_off_until = self.time + self.rng.uniform(15, 40)

    def tag_visible(self, a):
        if a.live:
            return True
        if self.equipment == "off":
            return False
        return self.time >= a.tag_off_until

    def _new_storm(self, anywhere=False):
        R = self.airspace.radius
        wx, wy = Aircraft.WIND
        if anywhere:
            x, y = move(0, 0, self.rng.uniform(0, 360), self.rng.uniform(8, R * 0.8))
        else:
            up = math.degrees(math.atan2(-wx, -wy)) if (wx or wy) else self.rng.uniform(0, 360)
            x, y = move(0, 0, up + self.rng.uniform(-40, 40), R * 0.95)
        self.storms.append(Storm(x, y, self.rng.uniform(3, 6.5), wx * 0.4, wy * 0.4))

    def _weather_events(self, dt):
        if self.weather == "stormy":
            for s in self.storms:
                s.x += s.vx * dt / 3600.0
                s.y += s.vy * dt / 3600.0
            self.storms = [s for s in self.storms if math.hypot(s.x, s.y) < self.airspace.radius + 10]
            while len(self.storms) < 4:
                self._new_storm()
        self._weather_t += dt
        if self._weather_t < SWEEP:
            return
        self._weather_t = 0.0
        for a in self.aircraft:
            if a.state not in (OWNED,) or a.live:
                continue
            for s in self.storms:
                d = dist(a.x, a.y, s.x, s.y)
                if d < s.r:
                    self.score -= self.S["weather_sweep"]
                    if a.req is None and self.time - getattr(a, "last_dev", -999) > 150:
                        a.last_dev = self.time
                        side = 1 if angle_diff(bearing(a.x, a.y, s.x, s.y), a.hdg) < 0 else -1
                        v = (a.hdg + side * 30) % 360
                        a.req = dict(kind="DEV", value=v, since=self.time, last=self.time,
                                     text=f"IN THE WEATHER, REQUEST DEVIATION {'RIGHT' if side > 0 else 'LEFT'}")
                        self.say(f"‹ {radio.callsign_words(a.callsign)}, {a.req['text']}", YELLOW)
                    break
        # airport closures (emergencies setting)
        p = EMERGENCIES.get(self.emergencies, (0, 0))[1]
        if p and self.rng.random() < p * SWEEP / 600.0:
            ap = self.rng.choice(self.airspace.airports)
            if ap.id not in self.closed:
                self.closed[ap.id] = self.time + self.rng.uniform(300, 600)
                self.say(f"TOWER: {ap.id} RUNWAY CLOSED (disabled aircraft) - hold or divert arrivals", RED)

    # ------------------------------------------------------------------ separation
    def _low_exempt(self, a):
        """Aircraft close to an airport and low are in tower airspace."""
        for ap in self.airspace.airports:
            if dist(a.x, a.y, ap.x, ap.y) < 5 and a.alt - ap.elev < 1500:
                return True
        return False

    def _separation(self, dt):
        acs = [a for a in self.aircraft if a.state not in (DONE, WAITING)]
        for a in acs:
            a.conflict = 0
        current = {}
        look = 45.0
        for i, a in enumerate(acs):
            if self._low_exempt(a):
                continue
            for b in acs[i + 1:]:
                if a.live != b.live:
                    continue           # never score real traffic against sim traffic
                if not a.live and a.state != OWNED and b.state != OWNED:
                    continue           # neither is yours (still Center's / tower's)
                if getattr(a, "follow_real", False) and getattr(b, "follow_real", False):
                    continue           # both still flown by their real pilots / real ATC
                if self._low_exempt(b):
                    continue
                h = dist(a.x, a.y, b.x, b.y)
                v = abs(a.alt - b.alt)
                lim = SEP_NM
                if a.established and b.established and a.runway is b.runway:
                    lim = FINAL_SEP_NM
                if h < lim and v < SEP_FT - 10:
                    a.conflict = b.conflict = 2
                    current[(a.uid, b.uid)] = (a, b, h, v)
                    continue
                ax, ay = move(a.x, a.y, a.hdg, a.spd * look / 3600)
                bx, by = move(b.x, b.y, b.hdg, b.spd * look / 3600)
                aa, ba = self._pred_alt(a, look), self._pred_alt(b, look)
                if h < 15 and dist(ax, ay, bx, by) < lim and abs(aa - ba) < SEP_FT:
                    a.conflict = max(a.conflict, 1)
                    b.conflict = max(b.conflict, 1)
        for key, (a, b, h, v) in current.items():
            if a.live:
                if key not in self.pairs_in_conflict:
                    self.say(f"LIVE traffic {a.callsign} / {b.callsign} within 3 NM / 1000 FT", AMBER)
                continue
            if h < CRASH_NM and v < CRASH_FT:
                self._midair(a, b)
                continue
            if h < NEAR_MISS_NM and key not in self.near_missed:
                self.near_missed.add(key)
                self.stats["near_miss"] += 1
                self.add_score(-self.S["near_miss"], f"*** NEAR MISS {a.callsign} / {b.callsign} ***")
                if self.audio:
                    self.audio.play("alert")
            t = self.pairs_in_conflict.get(key)
            if t is None:
                self.stats["sep_errors"] += 1
                self.add_score(-self.S["conflict_sweep"], f"SEPARATION LOST {a.callsign} / {b.callsign}")
                if self.audio:
                    self.audio.play("conflict")
                current[key] = SWEEP
            else:
                t -= dt
                if t <= 0:
                    self.score -= self.S["conflict_sweep"]
                    t += SWEEP
                current[key] = t
        self.pairs_in_conflict = {k: (v if isinstance(v, float) else SWEEP) for k, v in current.items()}

    @staticmethod
    def _pred_alt(a, secs):
        p = a.alt + a.vs * secs / 60.0
        if not a.live:
            p = min(p, a.tgt_alt) if a.vs > 0 else max(p, a.tgt_alt) if a.vs < 0 else p
        return p

    def _midair(self, a, b):
        a.state = b.state = DONE
        self.stats["midair"] += 1
        self.add_score(-self.S["lost"] * 2, f"*** MIDAIR COLLISION {a.callsign} / {b.callsign} ***")
        if self.audio:
            self.audio.play("alert")
        if self.classic and self.lesson is None:
            self.no_record = True
            self.end("CRASH - SHIFT TERMINATED")

    def pause_penalty(self):
        if self.S["pause"] and not self.free_pause and self.mode != "live-watch":
            self.add_score(-self.S["pause"], "paused the simulation (Classic rules)")

    # ------------------------------------------------------------------ end
    def efficiency(self):
        return self.score / self.potential if self.potential > 0 else 0.0

    def rank(self):
        if self.classic:
            done = self.stats["landed"] + self.stats["departed"] + self.stats["overflown"]
            if done < 3:
                return "TRAINEE"
            val, table = self.efficiency(), RANKS_CLASSIC
        else:
            val, table = self.score, RANKS_RELAXED
        r = table[0][1]
        for th, name in table:
            if val >= th:
                r = name
        return r

    def end(self, reason):
        if self.over:
            return
        self.over = True
        self.over_reason = reason
        eff = f"  EFFICIENCY {self.efficiency():.0%}" if self.classic else ""
        self.say(f"=== {reason} === SCORE {self.score:,}{eff}  RATING {self.rank()}", CYAN)
