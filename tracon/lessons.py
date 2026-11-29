"""Guided lessons (like the original's "tracon lesson1" files) and the self-playing demo.

Each lesson sets up a small scenario at Santa Maria (Central Coast) and checks
each step as you do it. Pausing is free in lessons.
"""
import math

from .aircraft import Aircraft, INCOMING, OWNED, HANDED, WAITING, DONE
from .geo import angle_diff, move, bearing

LESSON_CFG = dict(rules="classic", weather="clear", pilots="perfect", emergencies="none",
                  equipment="perfect", mode="classic", real_weather=False, fallback_wind=[300, 8],
                  airspace="airspaces/central_coast.json", source="none")


class Step:
    def __init__(self, text, check, hint="", back=None):
        self.text, self.check, self.hint, self.back = text, check, hint, back


class Lesson:
    id = ""
    title = ""

    def __init__(self):
        self.steps = []
        self.i = 0
        self.t_step = 0.0
        self.done = False
        self.ac = {}

    # -------- helpers shared by the lessons
    @staticmethod
    def smx(sim):
        ap = sim.airspace.airport("KSMX")
        return ap, ap.active

    @staticmethod
    def make(sim, cs, ty, kind, x, y, hdg, alt, spd, state=OWNED):
        a = Aircraft(cs, ty, kind, x, y, hdg, alt, spd)
        a.tgt_spd = spd
        a.state = state
        a.offer_time = sim.time
        a.inside_once = True
        sim._register(a, sim.S[kind.lower()])
        a.emer_at = None
        sim.aircraft.append(a)
        return a

    def setup(self, sim):
        raise NotImplementedError

    # -------- runtime
    def start(self, sim):
        sim.lesson = self
        sim.free_pause = True
        sim.auto_traffic = False
        sim.schedule = []
        sim.total_traffic = 0
        self.setup(sim)
        sim.say(f"LESSON: {self.title}", "cyan")
        self.i = 0
        self._enter(sim)

    def tick(self, sim):
        if self.done or sim.over:
            return
        st = self.steps[self.i]
        lost = [a for a in self.ac.values() if a.state == DONE and not a.landed and not getattr(a, "_ok_done", False)]
        if lost:
            sim.end("LESSON FAILED - an aircraft was lost. Press N to try again.")
            return
        if st.back is not None and st.back(sim, self):
            self.i = max(0, self.i - 1)
            self._enter(sim)
            return
        if st.check(sim, self):
            self.i += 1
            if self.i >= len(self.steps):
                self.done = True
                sim.end(f"LESSON COMPLETE - {self.title}")
                return
            self._enter(sim)

    def _enter(self, sim):
        self.step_start = sim.time
        on = getattr(self.steps[self.i], "on_enter", None)
        if on:
            on(sim, self)

    def panel_lines(self, sim=None):
        out = [(f"LESSON {self.id}: {self.title}", "title")]
        for k, st in enumerate(self.steps):
            if k < self.i:
                out.append(("✓ " + st.text.split("\n")[0][:66], "done"))
            elif k == self.i:
                for j, ln in enumerate(st.text.split("\n")):
                    out.append((("→ " if j == 0 else "   ") + ln, "now"))
                if st.hint:
                    out.append(("   tip: " + st.hint, "hint"))
                break
        out.append((f"step {min(self.i + 1, len(self.steps))} of {len(self.steps)}   ·   F5 pause is free here   ·   F12 menu", "done"))
        return out


# ------------------------------------------------------------------------------ lessons
class L1(Lesson):
    id, title = "1", "Radar contact"

    def setup(self, sim):
        ap, rw = self.smx(sim)
        x, y = move(ap.x, ap.y, 40, 30)
        a = self.make(sim, "SKW3301", "E175", "ARR", x, y, bearing(x, y, ap.x, ap.y), 11000, 250, INCOMING)
        a.dest = ap
        a.set_direct(sim.airspace.fixes[ap.id])
        self.ac["a"] = a
        self.steps = [
            Step("A blue target with rings is a handoff from Center.\nPress TAB (or click it) to select SKW3301.",
                 lambda s, l: s.selected is l.ac["a"]),
            Step("Press ENTER to accept the handoff - now it's yours.",
                 lambda s, l: l.ac["a"].state == OWNED),
            Step("Turn it: type  H230  and press ENTER  (fly heading 230).",
                 lambda s, l: l.ac["a"].tgt_hdg == 230, "headings are 3 digits: H090, H230, H360"),
            Step("Descend it: type  D60  and ENTER  (descend and maintain 6,000).",
                 lambda s, l: l.ac["a"].tgt_alt == 6000, "altitudes are in hundreds of feet: D60 = 6,000"),
            Step("Slow it down: type  S210  and ENTER.",
                 lambda s, l: l.ac["a"].tgt_spd == 210),
            Step("Watch the data block: 2nd line shows altitude now, v, and 060.\nWait until it levels off at 6,000.",
                 lambda s, l: abs(l.ac["a"].alt - 6000) < 60, "F7 speeds up time"),
        ]
        self.ac["a"]._ok_done = True


class L2(Lesson):
    id, title = "2", "Landing an arrival"

    def setup(self, sim):
        ap, rw = self.smx(sim)
        # 14 NM out on the final, 6 NM to its right, flying across towards the centreline
        px, py = move(rw.thr_x, rw.thr_y, rw.course + 180, rw.faf_dist + 9)
        x, y = move(px, py, rw.course + 90, 6)
        a = self.make(sim, "QXE2201", "DH8D", "ARR", x, y, (rw.course - 90) % 360, 5000, 210)
        a.dest = ap
        a.tgt_hdg = a.hdg
        self.ac["a"] = a
        c = int(round(rw.course))
        ih = (c - 30) % 360 or 360
        fa = rw.faf_alt
        self.steps = [
            Step(f"QXE2201 lands Santa Maria runway {rw.id}. The funnel is the final approach;\n"
                 f"the + is the final approach fix {rw.faf_id} ({fa:,} ft). Select QXE2201 (TAB).",
                 lambda s, l: s.selected is l.ac["a"]),
            Step(f"Descend to the final approach fix altitude:  D{fa // 100}",
                 lambda s, l: l.ac["a"].tgt_alt == fa),
            Step(f"Turn to cut the final at 30 degrees:  H{ih:03d}\n(the final course is {c:03d}; 30 deg or less is allowed)",
                 lambda s, l: abs(angle_diff(l.ac["a"].tgt_hdg, rw.course)) <= 30, "H" + f"{(c - 20) % 360:03d} works too"),
            Step(f"When it is level at {fa:,} and near the funnel, outside {rw.faf_id},\n"
                 f"type  APP  - that hands it to the tower (TRACON II rule: within 200 ft, 30 deg).",
                 lambda s, l: l.ac["a"].state == HANDED,
                 "if the tower says 'missed approach', turn it out (e.g. R" + f"{(c + 90) % 360 or 360:03d}" +
                 "), come back round and try again"),
            Step("The tower has it. Watch it capture the final and land.",
                 lambda s, l: s.stats["landed"] >= 1),
        ]


class L3(Lesson):
    id, title = "3", "Releasing a departure"

    def setup(self, sim):
        ap, rw = self.smx(sim)
        gate = sim.airspace.fixes.get("CHANL") or sim.airspace.gates[0]
        x, y = move(rw.end_x, rw.end_y, rw.course, 0.6)
        a = self.make(sim, "UAL1843", "B738", "DEP", x, y, rw.course, ap.elev + 800, 170, WAITING)
        a.origin = ap
        a.exit_gate = gate
        a.tgt_alt = int(math.ceil((ap.elev + 3000) / 1000.0) * 1000)
        a.exit_req, a.exit_spd = gate.exit_alt, 250 if gate.exit_alt < 10000 else 280
        a.expected = 900
        self.ac["a"] = a
        req, spd = a.exit_req, a.exit_spd
        self.steps = [
            Step(f"The tower has UAL1843 ready on runway {rw.id}. Its strip says READY.\nPress TAB to select it.",
                 lambda s, l: s.selected is l.ac["a"]),
            Step("Press ENTER to release it. It takes off about a minute later.",
                 lambda s, l: l.ac["a"].release_at is not None),
            Step("Wait for it to appear off the runway (F7 speeds up time).",
                 lambda s, l: l.ac["a"].state == OWNED),
            Step(f"Its strip shows the exit: {gate.id} {req // 100:03d}/{spd}. Climb it:  C{req // 100}",
                 lambda s, l: l.ac["a"].tgt_alt == req),
            Step(f"Send it to the exit fix:  DCT {gate.id}",
                 lambda s, l: l.ac["a"].mode == "DCT" and l.ac["a"].fix is gate),
            Step(f"Give it its exit speed:  S{spd}",
                 lambda s, l: l.ac["a"].tgt_spd == spd),
            Step(f"Hand off to Center within 5 NM of {gate.id}, at {req:,}:  HO\n(too early = 'can't see you yet' - just try again closer)",
                 lambda s, l: l.ac["a"].state == HANDED),
        ]
        self.ac["a"]._ok_done = True


class L4(Lesson):
    id, title = "4", "Keeping them apart"

    def setup(self, sim):
        ap, rw = self.smx(sim)
        meet = move(ap.x, ap.y, 60, 14)
        x1, y1 = move(*meet, 0, 19)
        x2, y2 = move(*meet, 95, 20)
        a = self.make(sim, "SWA1407", "B738", "ARR", x1, y1, 180, 9000, 250, INCOMING)
        b = self.make(sim, "DAL88", "A321", "ARR", x2, y2, 275, 9000, 260, INCOMING)
        for z in (a, b):
            z.dest = ap
            z.tgt_hdg = z.hdg
            z._ok_done = True
        self.ac = {"a": a, "b": b}
        self.steps = [
            Step("Two arrivals at 9,000 ft are converging. Accept both:\nTAB, ENTER, TAB, ENTER.",
                 lambda s, l: l.ac["a"].state == OWNED and l.ac["b"].state == OWNED),
            Step("Yellow = conflict coming. Separate them by 1,000 ft or more,\ne.g.  DAL88 D80  (or turn one away with a heading).",
                 lambda s, l: abs(l.ac["a"].tgt_alt - l.ac["b"].tgt_alt) >= 1000
                 or abs(angle_diff(l.ac["a"].tgt_hdg, 180)) >= 30 or abs(angle_diff(l.ac["b"].tgt_hdg, 275)) >= 30,
                 "3 NM apart OR 1,000 ft apart is enough"),
            Step("Watch them pass each other without going red (F7 to speed up).",
                 lambda s, l: l._passed(s)),
        ]


    def _passed(self, s):
        if s.stats["sep_errors"] > 0:
            s.end("LESSON FAILED - separation lost (red). Press N to try again.")
            return False
        return s.time - self.step_start > 150


class L5(Lesson):
    id, title = "5", "Overflights and pilot requests"

    def setup(self, sim):
        g1 = sim.airspace.fixes.get("OCEAN") or sim.airspace.gates[0]
        g2 = sim.airspace.fixes.get("CUYMA") or sim.airspace.gates[-1]
        x, y = move(g1.spawn_x, g1.spawn_y, bearing(g1.spawn_x, g1.spawn_y, g2.x, g2.y), 4)
        a = self.make(sim, "AAL1922", "A321", "OVR", x, y, bearing(x, y, g2.x, g2.y), 13000, 280, INCOMING)
        a.entry_gate, a.exit_gate = g1, g2
        a.orig_alt = a.exit_req = 13000
        a.exit_spd = 280
        a.set_direct(g2)
        a._ok_done = True
        self.ac["a"] = a

        def ask(s, l):
            z = l.ac["a"]
            z.req = dict(kind="ALT", value=15000, text="REQUEST 15,000 FOR THE RIDE", since=s.time, last=s.time)
            s.say("‹ AMERICAN 1922, REQUEST 15,000 FOR THE RIDE", "yellow")

        s3 = Step("The pilot asks for 15,000 (REQ on the tag). Grant it:  C150\n(granting a request earns a small bonus)",
                  lambda s, l: l.ac["a"].tgt_alt == 15000)
        s3.on_enter = ask
        self.steps = [
            Step(f"An overflight is crossing from {g1.id} to {g2.id} at 13,000. Accept it (TAB, ENTER).",
                 lambda s, l: l.ac["a"].state == OWNED),
            Step("Overflights just need to cross safely. Let it fly a moment (F7).",
                 lambda s, l: s.time - l.step_start > 20),
            s3,
            Step(f"Rule: overflights must LEAVE at their original altitude.\nBefore {g2.id}, put it back:  D130",
                 lambda s, l: l.ac["a"].tgt_alt == 13000),
            Step(f"Within 5 NM of {g2.id}, level at 13,000, hand off:  HO",
                 lambda s, l: l.ac["a"].state == HANDED),
        ]


class L6(Lesson):
    id, title = "6", "Emergency!"

    def setup(self, sim):
        ap, rw = self.smx(sim)
        x, y = move(ap.x, ap.y, 75, 24)
        a = self.make(sim, "N738PJ", "PC12", "ARR", x, y, bearing(x, y, ap.x, ap.y), 8000, 200, OWNED)
        a.dest = sim.airspace.airport("KSBA") or ap
        a.set_direct(sim.airspace.fixes[a.dest.id])
        self.ac["a"] = a
        fa = rw.faf_alt

        def declare(s, l):
            z = l.ac["a"]
            z.emer = dict(kind="FUEL", deadline=s.time + 900, declared=s.time, ack=False, mayday=False)
            z.no_climb = True
            s.say("‹ NOVEMBER 738 PAPA JULIETT: DECLARING AN EMERGENCY, MINIMUM FUEL, REQUEST NEAREST AIRPORT", "red")

        s1 = Step("N738PJ just declared a fuel emergency (EMR, red strip with a countdown).\n"
                  f"Answer fast: send it to Santa Maria's final:  DCT {rw.if_id}",
                  lambda s, l: l.ac["a"].emer["ack"] and l.ac["a"].mode == "DCT" and l.ac["a"].fix is not None
                  and l.ac["a"].fix.id == rw.if_id,
                  "ignore it for 60 s and it becomes a MAYDAY with less time")
        s1.on_enter = declare
        self.steps = [
            Step("N738PJ is yours, heading for Santa Barbara. Select it (TAB).",
                 lambda s, l: s.selected is l.ac["a"]),
            s1,
            Step(f"Descend to the final approach fix altitude:  D{fa // 100}   (it can't climb now)",
                 lambda s, l: l.ac["a"].tgt_alt == fa),
            Step(f"Near {rw.if_id}, turn onto the final:  H{int(round(rw.course)) % 360 or 360:03d}",
                 lambda s, l: abs(angle_diff(l.ac["a"].tgt_hdg, rw.course)) <= 30),
            Step(f"Clear it to land at Santa Maria:  APP SMX {rw.id}\n(emergencies get 500 ft of tolerance)",
                 lambda s, l: l.ac["a"].state == HANDED),
            Step("Watch it land. Landing an emergency earns +500.",
                 lambda s, l: s.stats["landed"] >= 1),
        ]


LESSONS = [L1, L2, L3, L4, L5, L6]


class Demo(Lesson):
    """Self-playing demo: the AI controller works a normal Classic shift."""
    id, title = "D", "Demo - the computer is the controller"

    def __init__(self):
        super().__init__()
        self.last = ""

    def start(self, sim):
        sim.lesson = self
        sim.free_pause = True
        sim.say("DEMO: watch the computer work a shift. It types the same commands you would.", "cyan")

    def tick(self, sim):
        if not sim.schedule and not any(not a.live for a in sim.aircraft) and sim.time > 30:
            sim.end("DEMO COMPLETE")

    def panel_lines(self, sim=None):
        cmds = [m for _, m, c in (sim.log if sim else []) if m.startswith("›")][-3:]
        out = [("DEMO - the computer is controlling (F12 = menu, F7 = faster)", "title"),
               ("It accepts handoffs, sends arrivals to the IF fix, descends to the FAF altitude,", "text"),
               ("turns them onto the final within 30 deg and types APP. Departures: release,", "text"),
               ("climb, direct the exit fix, hand off within 5 NM.  Recent transmissions:", "text")]
        out += [(c[:70], "now") for c in cmds]
        out.append(("It isn't perfect - see if you can beat its score.", "hint"))
        return out
