"""AI controller: plays TRACON by typing commands, exactly like a person would.

Used for the self-playing DEMO (watch and learn) and for automated testing.
Its technique is the textbook one taught in the lessons:
  arrivals   - direct to the runway's intermediate fix (e.g. SMX30I), descend to the
               final approach fix altitude, turn onto a 20-30 deg intercept, then APP
  departures - release, climb to the exit altitude, direct the exit fix, hand off
  overflights- keep them at their altitude, hand off near the exit fix
"""
import math

from .aircraft import INCOMING, OWNED, WAITING
from .geo import angle_diff, dist, move


class AIController:
    def __init__(self, sim, think_every=2.0):
        self.sim = sim
        self.every = think_every
        self.t = 0.0
        self.last_release = {}

    def say(self, text):
        return self.sim.command(text)

    def tick(self, dt):
        self.t += dt
        if self.t < self.every:
            return
        self.t = 0.0
        sim = self.sim
        for a in list(sim.aircraft):
            if a.live:
                continue
            ai = a.__dict__.setdefault("ai", {"t": -999.0, "phase": "new", "alt_t": -999.0})
            if a.state == WAITING:
                if a.release_at is None and sim.time - self.last_release.get(a.origin.id, -999) > 75 \
                        and a.origin.id not in sim.closed:
                    self.last_release[a.origin.id] = sim.time
                    self.say(f"{a.callsign} REL")
                continue
            if a.state == INCOMING:
                if sim.time - a.offer_time > 6:
                    self.say(f"{a.callsign} ACC")
                continue
            if a.state != OWNED:
                continue
            if self._separate(a, ai):
                continue
            if sim.time - ai["t"] < 8:
                continue
            if a.req and not (a.req["kind"] == "DCT" and a.req["value"] not in sim.airspace.fixes):
                self._grant(a)
                ai["t"] = sim.time
                continue
            if a.kind == "ARR" or a.emer:
                self._arrival(a, ai)
            elif a.kind == "DEP":
                self._departure(a, ai)
            else:
                self._overflight(a, ai)

    # ---------------------------------------------------------------- helpers
    def _dest(self, a):
        sim = self.sim
        if a.emer:
            open_aps = [ap for ap in sim.airspace.airports if ap.id not in sim.closed] or sim.airspace.airports
            return min(open_aps, key=lambda ap: dist(a.x, a.y, ap.x, ap.y))
        if a.dest is not None and a.dest.id in sim.closed:
            open_aps = [ap for ap in sim.airspace.airports if ap.id not in sim.closed]
            if open_aps:
                return min(open_aps, key=lambda ap: dist(a.x, a.y, ap.x, ap.y))
        return a.dest

    def _arrival(self, a, ai):
        sim = self.sim
        ap = self._dest(a)
        if ap is None:
            return
        rw = ap.active
        along, xtk = a.loc_geometry(rw)
        d_if = dist(a.x, a.y, rw.if_x, rw.if_y)
        if a.missed:                      # went around: start again via the intermediate fix
            a.missed = False
            ai["phase"] = "inbound"
            ai["t"] = sim.time
            self.say(f"{a.callsign} DCT {rw.if_id}")
            return
        # 1. already lined up well enough? hand to the tower
        lined_up = sim._tower_check(a, rw) is None
        if sim.classic and lined_up:
            ai["t"] = sim.time
            self.say(f"{a.callsign} APP {ap.id} {rw.id}")
            return
        if not sim.classic:
            if a.established:
                ai["t"] = sim.time
                self.say(f"{a.callsign} HO")
                return
            if lined_up and a.runway is None:
                ai["t"] = sim.time
                self.say(f"{a.callsign} APP {ap.id} {rw.id}")
                return
        # sequencing: who is ahead of me for this runway?
        queue = sorted((b for b in sim.aircraft if b.kind == "ARR" and not b.live and b.state in (OWNED, "HANDED")
                        and self._dest(b) is ap),
                       key=lambda b: dist(b.x, b.y, rw.if_x, rw.if_y) if b.state == OWNED else -1)
        k = queue.index(a) if a in queue else 0
        ahead = queue[k - 1] if k > 0 else None
        gap_ok = ahead is None or dist(ahead.x, ahead.y, rw.thr_x, rw.thr_y) + 6 < dist(a.x, a.y, rw.thr_x, rw.thr_y)
        cmds = []
        if ai["phase"] in ("new", "inbound", "hold") and d_if < 3 and not gap_ok:
            hold_alt = rw.faf_alt + 1000 * min(k, 4)
            if ai["phase"] != "hold" or a.mode != "HOLD":
                ai["phase"], ai["t"] = "hold", sim.time
                self.say(f"{a.callsign} HOLD {rw.if_id} {'D' if hold_alt < a.alt else 'C'}{int(hold_alt // 100)}")
            return
        if ai["phase"] == "hold":
            ai["phase"] = "inbound"
        # 2. lateral: go to the intermediate fix, then turn to intercept
        if ai["phase"] in ("new", "inbound"):
            if a.mode != "DCT" or a.fix is None or a.fix.id != rw.if_id:
                cmds.append(f"DCT {rw.if_id}")
            ai["phase"] = "inbound"
            if d_if < 2.5 or (rw.faf_dist + 1 < along < rw.faf_dist + 9 and abs(xtk) < 3.5):
                side = 1 if xtk > 0 else -1                   # right of course -> turn left of it
                hdg = int(round(rw.course - side * (20 if abs(xtk) > 0.8 else 0))) % 360 or 360
                cmds = [f"H{hdg:03d}"]
                ai["phase"] = "intercept"
        elif ai["phase"] == "intercept":
            if along < rw.faf_dist - 0.5 or abs(xtk) > 6 or abs(angle_diff(rw.course, a.hdg)) > 45:
                ai["phase"] = "inbound"                       # overshot: go round again via the IF
        # 3. vertical: FAF altitude when near the IF, otherwise a step-down
        floor = rw.faf_alt + (0 if gap_ok else 1000 * min(k, 4))
        want = floor if d_if < 14 else max(floor, int(min(a.alt, 3000 + d_if * 300) // 1000 * 1000))
        recently_separated = sim.time - ai.get("sep_t", -999) < 60
        if (abs(a.tgt_alt - want) >= (100 if want == rw.faf_alt else 1000) and sim.time - ai["alt_t"] > 25
                and not recently_separated):
            cmds.append(f"{'D' if want < a.alt else 'C'}{int(want // 100)}")
            ai["alt_t"] = sim.time
        # 4. speed: slow down once
        if dist(a.x, a.y, ap.x, ap.y) < 22 and a.tgt_spd > 210 and a.cruise >= 200:
            cmds.append("S210")
        if cmds:
            ai["t"] = sim.time
            self.say(f"{a.callsign} " + " ".join(cmds))

    def _departure(self, a, ai):
        sim = self.sim
        g = a.exit_gate
        cmds = []
        if ai["phase"] == "new":
            alt = getattr(a, "exit_req", g.exit_alt)
            cmds.append(f"C{alt // 100}")
            if g.id in sim.airspace.fixes:
                cmds.append(f"DCT {g.id}")
            elif a.route:
                cmds.append("RTE")
            spd = getattr(a, "exit_spd", 0)
            if spd and a.cruise >= 200:
                cmds.append(f"S{spd}")
            ai["phase"] = "climb"
        else:
            d = sim.exit_dist(a)
            short = a.alt < getattr(a, "exit_req", a.alt) - 300
            leaving = d < 5 and d > ai.get("last_d", 99)
            ai["last_d"] = d
            if d < 4.5 and (not short or leaving):
                cmds.append("HO")
            elif short and d < 20 and not a.expedite:
                cmds.append("X")
        if cmds:
            ai["t"] = sim.time
            self.say(f"{a.callsign} " + " ".join(cmds))

    def _overflight(self, a, ai):
        sim = self.sim
        orig = getattr(a, "orig_alt", a.alt)
        d = sim.exit_dist(a)
        if d < 25 and a.tgt_alt != orig:
            ai["t"] = sim.time
            self.say(f"{a.callsign} {'C' if orig > a.alt else 'D'}{int(orig // 100)}")
            return
        if a.mode != "DCT" and d > 6 and sim.time - ai.get("turn_t", -999) > 60:
            ai["t"] = sim.time
            self.say(f"{a.callsign} RTE")
            return
        if d < 4.5 and abs(a.alt - orig) <= 300:
            ai["t"] = sim.time
            self.say(f"{a.callsign} HO")

    def _grant(self, a):
        r = a.req
        if r["kind"] == "DCT":
            self.say(f"{a.callsign} DCT {r['value']}")
        elif r["kind"] == "ALT":
            self.say(f"{a.callsign} {'C' if r['value'] > a.alt else 'D'}{r['value'] // 100}")
        elif r["kind"] == "LOWER":
            self.say(f"{a.callsign} D{int((a.alt - 2000) // 1000 * 10)}")
        elif r["kind"] == "DEV":
            self.say(f"{a.callsign} H{int(r['value']) % 360 or 360:03d}")

    @staticmethod
    def _future(a, t):
        x, y = move(a.x, a.y, a.hdg, a.spd * t / 3600.0)
        step = (abs(a.vs) if a.vs else 1800) * t / 60.0
        alt = a.alt + max(-step, min(step, a.tgt_alt - a.alt))
        return x, y, alt

    def _cpa_conflict(self, a, b, horizon=120):
        """Will they come within 4 NM and 1,000 ft in the next two minutes?"""
        for t in range(0, horizon + 1, 10):
            ax, ay, aalt = self._future(a, t)
            bx, by, balt = self._future(b, t)
            if dist(ax, ay, bx, by) < 4.0 and abs(aalt - balt) < 1000:
                return True
        return False

    def _separate(self, a, ai):
        """Predicted conflict: stop the climb/descent 1,000 ft short of the other aircraft,
        or move the level one 1,000 ft away."""
        if a.established:
            return False
        sim = self.sim
        others = [b for b in sim.aircraft if b is not a and not b.live and b.state in (OWNED, "HANDED", INCOMING)
                  and dist(a.x, a.y, b.x, b.y) < 30 and self._cpa_conflict(a, b)]
        if not others:
            return False
        b = min(others, key=lambda o: dist(a.x, a.y, o.x, o.y))

        def toward(x, y):
            return x.vs and (y.alt - x.alt) * x.vs > 0

        if b.state != OWNED or b.established:
            mover = a
        elif toward(a, b) != toward(b, a):
            mover = a if toward(a, b) else b
        else:
            mover = a if a.uid > b.uid else b
        if mover is not a or sim.time - ai.get("sep_t", -999) < 25:
            return False
        ai["sep_t"] = ai["t"] = sim.time
        above = a.alt >= b.alt
        ref = max(b.alt, b.tgt_alt) if above else min(b.alt, b.tgt_alt)
        new = ref + 1000 if above else ref - 1000
        new = int(math.ceil(new / 1000.0) * 1000) if above else int(math.floor(new / 1000.0) * 1000)
        floor = (a.dest.elev + 2000) if (a.kind == "ARR" and a.dest) else 2000
        if new < floor or new > sim.airspace.ceiling - 1000:
            hdg = int(a.hdg + 40) % 360 or 360
            ai["turn_t"] = sim.time
            self.say(f"{a.callsign} R{hdg:03d}")
        elif new != a.tgt_alt:
            self.say(f"{a.callsign} {'D' if new < a.alt else 'C'}{new // 100}")
        return True
