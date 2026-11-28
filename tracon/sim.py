"""The simulation world: traffic generation, control logic, separation, scoring."""
import math
import random

from . import commands
from .aircraft import Aircraft, INCOMING, OWNED, HANDED, DONE
from .geo import angle_diff, bearing, dist, move
from .perf import random_flight

SEP_NM = 3.0
SEP_FT = 1000
FINAL_SEP_NM = 2.5
OFFER_TIMEOUT = 60.0

LEVELS = {  # spawn interval (s), max aircraft
    1: (150, 5), 2: (110, 7), 3: (80, 10), 4: (60, 13), 5: (42, 16),
}
RANKS = [(-10 ** 9, "TRAINEE"), (300, "DEVELOPMENTAL"), (800, "CERTIFIED CONTROLLER"),
         (1500, "FULL PERFORMANCE LEVEL"), (2500, "SUPERVISOR"), (4000, "TRACON MANAGER")]

GREEN, YELLOW, RED, CYAN, WHITE, AMBER = "green", "yellow", "red", "cyan", "white", "amber"


class Sim:
    def __init__(self, airspace, cfg, audio=None, feed=None, seed=None):
        self.airspace = airspace
        self.cfg = cfg
        self.audio = audio
        self.feed = feed
        self.rng = random.Random(seed)
        self.mode = cfg.get("mode", "classic")            # classic / live-seed / live-watch
        self.level = int(cfg.get("level", 2))
        self.shift = float(cfg.get("shift_minutes", 30)) * 60.0
        self.time = 0.0
        self.score = 0
        self.stats = dict(landed=0, departed=0, overflown=0, sep_errors=0, go_arounds=0,
                          handoff_errors=0, exits_bad=0, midair=0, accepted_late=0)
        self.aircraft = []
        self.log = []
        self.selected = None
        self.next_spawn = 5.0
        self.pairs_in_conflict = set()
        self.seen_hex = set()
        self.live_sync_t = 0.0
        self.over = False
        self.over_reason = ""
        self.show_live_overlay = bool(cfg.get("live_overlay", True))
        self.say(f"{airspace.name} - {self.mode.upper()} - LEVEL {self.level}", CYAN)
        if self.mode == "live-watch":
            self.say("LIVE WATCH: real traffic, display only. Separation alerts shown for interest.", AMBER)

    # ------------------------------------------------------------------ logging
    def say(self, text, color=GREEN):
        self.log.append((self.time, text, color))
        if len(self.log) > 300:
            self.log = self.log[-300:]

    def add_score(self, pts, why):
        if self.mode == "live-watch":
            return
        self.score += pts
        col = GREEN if pts > 0 else RED
        self.say(f"{'+' if pts > 0 else ''}{pts}  {why}", col)

    # ------------------------------------------------------------------ spawning
    def active_count(self):
        return sum(1 for a in self.aircraft if a.state != DONE and not a.live)

    def _clear_spot(self, x, y, alt, nm=8, ft=2000):
        for a in self.aircraft:
            if a.state != DONE and dist(a.x, a.y, x, y) < nm and abs(a.alt - alt) < ft:
                return False
        return True

    def _callsign(self):
        while True:
            cs, t = random_flight(self.rng, military_ok=True)
            if not any(a.callsign == cs for a in self.aircraft):
                return cs, t

    def _pick_airport(self):
        aps = self.airspace.airports
        return self.rng.choices(aps, weights=[a.weight for a in aps])[0]

    def _star_entry(self, fixes):
        """Where a STAR route enters the circle: (x, y, index_of_next_fix)."""
        R = self.airspace.radius - 1.0
        if math.hypot(fixes[0].x, fixes[0].y) <= R:
            f = fixes[0]
            if math.hypot(f.x, f.y) > R * 0.5:
                return f.x, f.y, 1 if len(fixes) > 1 else 0
            b = bearing(0, 0, f.x, f.y)
            x, y = move(0, 0, b, R)
            return x, y, 0
        for i in range(len(fixes) - 1):
            a, b = fixes[i], fixes[i + 1]
            if math.hypot(b.x, b.y) <= R:
                lo, hi = 0.0, 1.0                    # bisection for the circle crossing
                for _ in range(30):
                    m = (lo + hi) / 2
                    if math.hypot(a.x + (b.x - a.x) * m, a.y + (b.y - a.y) * m) > R:
                        lo = m
                    else:
                        hi = m
                return a.x + (b.x - a.x) * hi, a.y + (b.y - a.y) * hi, i + 1
        return None

    def spawn_arrival(self):
        sp = self.airspace
        dest = self._pick_airport()
        if dest.stars and self.rng.random() < 0.8:
            if self._spawn_star_arrival(dest):
                return True
        gate = self.rng.choice(sp.gates)
        alt = gate.in_alt
        x, y = gate.x, gate.y
        if not self._clear_spot(x, y, alt):
            return False
        cs, t = self._callsign()
        hdg = bearing(x, y, dest.x, dest.y)
        a = Aircraft(cs, t, "ARR", x, y, hdg, alt, 250)
        if a.cruise < 200:                       # light aircraft come in lower and slower
            a.alt = a.tgt_alt = min(alt, 7000 + 1000 * self.rng.randint(0, 2))
        a.spd = a.tgt_spd = min(250, a.cruise)
        a.dest, a.entry_gate = dest, gate
        a.set_direct(sp.fixes[dest.id])
        a.squawk = f"{self.rng.randint(2, 6)}{self.rng.randint(0, 7)}{self.rng.randint(0, 7)}{self.rng.randint(0, 7)}"
        self._offer(a, f"{cs} {t} from CENTER at {gate.id}, {int(a.alt) // 100:03d}, landing {dest.id}")
        return True

    def _spawn_star_arrival(self, dest):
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
        cs, t = self._callsign()
        nxt = fixes[min(i, len(fixes) - 1)]
        a = Aircraft(cs, t, "ARR", x, y, bearing(x, y, nxt.x, nxt.y), alt, 250)
        if a.cruise < 200:
            return False
        a.dest = dest
        name = proc.id + (f".{trans}" if trans else "")
        a.set_route(fixes, name, start=i)
        a.spd = a.tgt_spd = min(250, a.cruise)
        self._offer(a, f"{cs} {t} from CENTER on the {name} arrival, {alt // 100:03d}, landing {dest.id}")
        return True

    def _exit_fix_for(self, fixes):
        """Exit target for a SID: its last fix, or the gate in that direction."""
        sp = self.airspace
        last = fixes[-1]
        if math.hypot(last.x, last.y) > sp.radius * 0.7:
            b = bearing(0, 0, last.x, last.y)
            g = min(sp.gates, key=lambda g: abs(angle_diff(g.bearing, b)))
            from .airspace import Fix
            return Fix(last.id, "EXIT", last.x, last.y, g.in_alt, g.exit_alt, b)
        b = bearing(0, 0, last.x, last.y)
        return min(sp.gates, key=lambda g: abs(angle_diff(g.bearing, b)))

    def spawn_departure(self):
        sp = self.airspace
        org = self._pick_airport()
        rw = org.active
        x, y = move(rw.end_x, rw.end_y, rw.course, 0.6)
        alt = org.elev + 800
        if not self._clear_spot(x, y, alt, nm=5, ft=3000):
            return False
        cs, t = self._callsign()
        a = Aircraft(cs, t, "DEP", x, y, rw.course, alt, 170)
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
        self._offer(a, f"{cs} {t} departing {org.id} RWY {rw.id}{via}, exit {a.exit_gate.id} at "
                       f"{a.exit_req // 100:03d}+")
        return True

    def spawn_overflight(self):
        sp = self.airspace
        g1 = self.rng.choice(sp.gates)
        far = [g for g in sp.gates if abs(angle_diff(g.bearing, g1.bearing)) > 100]
        g2 = self.rng.choice(far or sp.gates)
        alt = self.rng.choice([11000, 12000, 13000, 14000, 15000, 16000])
        if not self._clear_spot(g1.x, g1.y, alt):
            return False
        cs, t = self._callsign()
        a = Aircraft(cs, t, "OVR", g1.x, g1.y, bearing(g1.x, g1.y, g2.x, g2.y), alt, 280)
        if a.cruise < 200:
            alt = a.alt = a.tgt_alt = self.rng.choice([6500, 7500, 8500, 9500])
        a.spd = a.tgt_spd = min(280, a.cruise)
        a.entry_gate, a.exit_gate = g1, g2
        a.set_direct(g2)
        a.exit_req = min(alt, g2.exit_alt)
        self._offer(a, f"{cs} {t} overflight {g1.id} to {g2.id} at {alt // 100:03d}")
        return True

    def _offer(self, a, text):
        a.state = INCOMING
        a.offer_time = self.time
        self.aircraft.append(a)
        self.say(f"HANDOFF {text}", CYAN)
        if self.audio:
            self.audio.play("handoff")

    def _auto_spawn(self, dt):
        if self.mode == "live-watch":
            return
        live_mode = self.mode == "live-seed"
        if live_mode and not self.cfg.get("fill_with_sim", True):
            return
        interval, cap = LEVELS.get(self.level, LEVELS[2])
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
        for t in snap:
            if t["lat"] is None or t["lon"] is None:
                continue
            x, y = sp.proj.to_xy(t["lat"], t["lon"])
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
                _, cap = LEVELS.get(self.level, LEVELS[2])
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

    def _seed(self, t, x, y, alt, gs, trk, cs):
        """Turn a real aircraft into a controllable sim aircraft (live-seed mode)."""
        sp = self.airspace
        vr = t["vr"] or 0.0
        near = min(sp.airports, key=lambda ap: dist(x, y, ap.x, ap.y))
        dn = dist(x, y, near.x, near.y)
        actype = t["type"] or "B738"
        if any(a.callsign == cs for a in self.aircraft if a.state != DONE):
            cs = cs + "X"
        a = Aircraft(cs, actype, "ARR", x, y, trk, round(alt / 100) * 100, max(gs, 120))
        a.hex = t["hex"]
        a.tgt_spd = min(280, max(gs, 140))
        exit_gate = min(sp.gates, key=lambda g: abs(angle_diff(g.bearing, trk)))
        if dn < 15 and alt < near.elev + 6000 and vr > 300:
            a.kind, a.origin, a.exit_gate = "DEP", near, exit_gate
            a.tgt_alt = max(a.alt, round((near.elev + 5000) / 1000) * 1000)
            what = f"departing {near.id}, via {exit_gate.id}"
        elif (dn < 15 and alt < near.elev + 6000) or (vr < -500 and alt < 12000):
            ahead = [ap for ap in sp.airports
                     if abs(angle_diff(bearing(x, y, ap.x, ap.y), trk)) < 60] or [near]
            dest = near if dn < 15 else min(ahead, key=lambda ap: dist(x, y, ap.x, ap.y))
            a.kind, a.dest = "ARR", dest
            what = f"landing {dest.id}"
        else:
            a.kind, a.exit_gate = "OVR", exit_gate
            a.exit_req = min(a.alt, exit_gate.exit_alt)
            what = f"overflight via {exit_gate.id}"
        a.tgt_alt = min(a.tgt_alt, sp.ceiling)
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
        rb = []
        db = [x for x in acts if x[0] == "DB"]
        if db:                                   # display-only: works on any aircraft state
            n = db[-1][1]
            ac.db_off = None
            ac.db_key = None if n == 5 else n
            acts = [x for x in acts if x[0] != "DB"]
            if not acts:
                return True
        if any(v == "ACC" for v, _ in acts):
            if ac.state == INCOMING:
                ac.state = OWNED
                rb.append("radar contact")
            acts = [x for x in acts if x[0] != "ACC"]
        if ac.state == INCOMING:
            self.say(f"{ac.callsign} not yours yet - accept the handoff first (ACC)", RED)
            return False
        if ac.state == HANDED:
            self.say(f"{ac.callsign} already handed off", RED)
            return False
        for verb, arg in acts:
            if verb == "HDG":
                h, d = arg
                ac.set_heading(h, d)
                rb.append(("turn left" if d < 0 else "turn right" if d > 0 else "fly") + f" heading {h:03d}")
            elif verb == "ALT":
                word = "climb" if arg > ac.alt + 50 else "descend" if arg < ac.alt - 50 else "maintain"
                ac.tgt_alt = arg
                ac.expedite = False
                if ac.via == "C":
                    ac.via_top = arg
                    rb.append(f"climb via the SID, except maintain {arg:,}")
                else:
                    ac.via = None
                    rb.append(f"{word} and maintain {arg:,}")
            elif verb == "RTE":
                if ac.resume_route():
                    rb.append(f"resume {ac.route_name}, direct {ac.route[ac.route_i].id}")
                else:
                    self.say(f"{ac.callsign}: no route to resume", YELLOW)
            elif verb == "VIA":
                if not ac.route:
                    self.say(f"{ac.callsign}: unable, no published route", YELLOW)
                    continue
                if ac.mode != "RTE":
                    ac.resume_route()
                ac.via = arg
                if arg == "C":
                    ac.via_top = max(ac.tgt_alt, ac.via_top or 0)
                rb.append(("descend" if arg == "D" else "climb") + f" via the {ac.route_name}")
            elif verb == "SPD":
                lo = ac.app_spd if ac.established else ac.min_spd
                if arg < lo:
                    self.say(f"{ac.callsign}: unable {arg}, minimum {lo}", YELLOW)
                    continue
                ac.tgt_spd = arg
                ac.assigned_spd = arg
                rb.append(f"speed {arg}")
            elif verb == "DCT":
                ac.set_direct(arg)
                rb.append(f"direct {arg.id}")
            elif verb == "HOLD":
                ac.set_hold(arg)
                rb.append(f"hold at {arg.id}, right turns")
            elif verb == "APP":
                if ac.kind == "OVR":
                    self.say(f"{ac.callsign}: unable, overflight", YELLOW)
                    continue
                if ac.kind == "DEP":
                    self.say(f"{ac.callsign}: we're a departure - unable approach", YELLOW)
                    continue
                rw, kind = arg
                ap = rw.airport
                proc = None
                if kind and kind != "VIS":
                    proc = next((p for p in ap.approaches if p.id == kind), None) or ap.best_approach(rw, kind)
                    if proc is None and ap.approaches:
                        self.say(f"{ac.callsign}: unable, no such approach to runway {rw.id} at {ap.id}", YELLOW)
                        continue
                elif kind is None:
                    proc = ap.best_approach(rw)
                ac.dest = ap
                spliced = ac.splice_approach(proc)
                ac.clear_approach(rw)
                what = proc.name if proc else ("visual approach runway " + rw.id if kind == "VIS"
                                               else f"approach runway {rw.id}")
                rb.append(f"cleared {what} {ap.id}" + (" (via the procedure)" if spliced else ""))
            elif verb == "EXP":
                ac.expedite = True
                rb.append("expediting")
            elif verb == "GA":
                if ac.runway or ac.established:
                    ac._go_around("controller")
                    self.stats["go_arounds"] += 1
                    self.add_score(-25, f"{ac.callsign} go-around")
                rb.append("going around")
            elif verb == "HO":
                ok = self._handoff(ac)
                if ok:
                    rb.append(ok)
                else:
                    return False
        if rb:
            msg = f"{ac.callsign}: " + ", ".join(rb)
            self.say(msg, WHITE)
            if self.audio:
                self.audio.speak(msg.replace(":", ","))
        return True

    def _handoff(self, ac):
        if ac.kind == "ARR":
            if not ac.established:
                self.say(f"TOWER: {ac.callsign} not established - unable", YELLOW)
                return None
            ac.state = HANDED
            return f"contact {ac.dest.id} tower"
        ac.state = HANDED
        return "contact center"

    # ------------------------------------------------------------------ main loop
    def update(self, dt):
        if self.over:
            return
        self.time += dt
        if self.feed is not None and (self.time - self.live_sync_t > 1.0):
            self.live_sync_t = self.time
            self._sync_live()
        self._auto_spawn(dt)

        sp = self.airspace
        for a in self.aircraft:
            if a.state == DONE:
                continue
            prev = a.state
            a.update(dt)
            for ev in a.events:
                col = RED if ev.startswith("GO AROUND") else GREEN
                self.say(ev, col)
                if ev.startswith("GO AROUND") and "controller" not in ev:
                    self.stats["go_arounds"] += 1
                    self.add_score(-25, f"{a.callsign} missed approach")
                    if self.audio:
                        self.audio.play("alert")
            a.events.clear()
            if a.live:
                if math.hypot(a.x, a.y) > sp.radius + 20:
                    a.state = DONE
                continue
            if a.state == DONE and a.landed:
                self._landed(a, prev)
                continue
            if a.state == INCOMING and self.time - a.offer_time > OFFER_TIMEOUT:
                a.state = OWNED
                self.stats["accepted_late"] += 1
                self.add_score(-25, f"{a.callsign} handoff not accepted in time")
            if not sp.inside(a.x, a.y) and a.age > 20:
                self._exited(a)

        self._separation(dt)
        self.aircraft = [a for a in self.aircraft if a.state != DONE]
        if self.selected is not None and self.selected.state == DONE:
            self.selected = None

        if self.mode != "live-watch":
            if self.shift > 0 and self.time >= self.shift:
                self.end("SHIFT COMPLETE")
            elif self.score <= -1000:
                self.end("RELIEVED OF DUTY")

    def _landed(self, a, prev):
        self.stats["landed"] += 1
        self.add_score(100, f"{a.callsign} landed {a.dest.id if a.dest else ''}")
        if prev == OWNED:
            self.stats["handoff_errors"] += 1
            self.add_score(-25, f"{a.callsign} not handed to tower")
        if self.audio:
            self.audio.play("land")

    def _exited(self, a):
        a.state_before = a.state
        handed = a.state == HANDED
        a.state = DONE
        if a.kind == "ARR":
            self.stats["exits_bad"] += 1
            self.add_score(-150, f"{a.callsign} ARRIVAL LEFT AIRSPACE")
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
        else:
            if a.kind == "DEP":
                self.stats["departed"] += 1
                self.add_score(100, f"{a.callsign} departure exit {gate.id}")
            else:
                self.stats["overflown"] += 1
                self.add_score(50, f"{a.callsign} overflight exit {gate.id}")

    # ------------------------------------------------------------------ separation
    def _low_exempt(self, a):
        """Aircraft close to an airport and low are in tower airspace."""
        for ap in self.airspace.airports:
            if dist(a.x, a.y, ap.x, ap.y) < 5 and a.alt - ap.elev < 1500:
                return True
        return False

    def _separation(self, dt):
        acs = [a for a in self.aircraft if a.state != DONE]
        for a in acs:
            a.conflict = 0
        current = set()
        look = 45.0
        for i, a in enumerate(acs):
            if self._low_exempt(a):
                continue
            for b in acs[i + 1:]:
                if a.live != b.live:
                    continue           # never score real traffic against sim traffic
                if self._low_exempt(b):
                    continue
                h = dist(a.x, a.y, b.x, b.y)
                v = abs(a.alt - b.alt)
                lim = SEP_NM
                if (a.established and b.established and a.runway is b.runway):
                    lim = FINAL_SEP_NM
                if h < lim and v < SEP_FT - 10:
                    a.conflict = b.conflict = 2
                    key = (a.uid, b.uid)
                    current.add(key)
                    if not a.live and h < 0.15 and v < 200:
                        self._midair(a, b)
                    continue
                # predicted conflict
                ax, ay = move(a.x, a.y, a.hdg, a.spd * look / 3600)
                bx, by = move(b.x, b.y, b.hdg, b.spd * look / 3600)
                aa, ba = self._pred_alt(a, look), self._pred_alt(b, look)
                if (h < 15 and dist(ax, ay, bx, by) < lim and abs(aa - ba) < SEP_FT):
                    a.conflict = max(a.conflict, 1)
                    b.conflict = max(b.conflict, 1)
        new = current - self.pairs_in_conflict
        for key in new:
            a = next((x for x in acs if x.uid == key[0]), None)
            b = next((x for x in acs if x.uid == key[1]), None)
            if a is None or b is None:
                continue
            if a.live:
                self.say(f"LIVE traffic {a.callsign} / {b.callsign} within 3 NM / 1000 FT", AMBER)
                continue
            self.stats["sep_errors"] += 1
            self.add_score(-50, f"SEPARATION LOST {a.callsign} / {b.callsign}")
            if self.audio:
                self.audio.play("conflict")
        if self.mode != "live-watch":
            is_live = {x.uid: x.live for x in acs}
            sim_pairs = [k for k in current if not is_live.get(k[0], True)]
            if sim_pairs:
                self._conflict_accum = getattr(self, "_conflict_accum", 0.0) + dt * 1 * len(sim_pairs)
                if self._conflict_accum >= 10:
                    self.score -= int(self._conflict_accum)
                    self._conflict_accum -= int(self._conflict_accum)
        self.pairs_in_conflict = current

    @staticmethod
    def _pred_alt(a, secs):
        p = a.alt + a.vs * secs / 60.0
        if not a.live:
            p = min(p, a.tgt_alt) if a.vs > 0 else max(p, a.tgt_alt) if a.vs < 0 else p
        return p

    def _midair(self, a, b):
        a.state = b.state = DONE
        self.stats["midair"] += 1
        self.add_score(-1000, f"*** MIDAIR COLLISION {a.callsign} / {b.callsign} ***")
        if self.audio:
            self.audio.play("alert")

    # ------------------------------------------------------------------ end
    def rank(self):
        r = RANKS[0][1]
        for th, name in RANKS:
            if self.score >= th:
                r = name
        return r

    def end(self, reason):
        self.over = True
        self.over_reason = reason
        self.say(f"=== {reason} === SCORE {self.score}  RATING {self.rank()}", CYAN)
