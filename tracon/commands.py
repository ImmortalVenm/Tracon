"""Controller command parser.

Syntax:  [CALLSIGN] CMD [CMD ...]
If no callsign is typed, the selected aircraft is used. A callsign can be
abbreviated to any unique prefix or the flight number (e.g. "123" for AAL123).

  H270  / H 270      fly heading 270 (shortest turn)
  L270  / R090       turn left / right heading
  A50  C50  D50      altitude 5,000 (hundreds of feet). C=climb D=descend, same effect
  S210               speed 210 kt
  DCT RZS            proceed direct to a fix / VOR / gate / airport
  HOLD GVO           hold at fix (right turns, 1-minute legs)
  APP 30 | ILS 30    cleared approach runway 30 at the destination
  APP SBA 25         cleared approach runway 25 at KSBA (changes destination)
  APP                cleared approach to the active runway at the destination
  ILS 30 / RNAV 30   cleared a specific approach type (FAA data)
  RTE                resume own navigation on the assigned route (SID / STAR / approach)
  DVIA / CVIA        descend via / climb via the route's published altitudes
  X                  expedite climb/descent
  GA                 go around
  DB9                move the data block (keypad 1-9 directions, 5 = automatic)
  HO                 hand off (to tower for arrivals, to center for departures/overflights)
  ACC                accept an incoming handoff
"""
import re

TOKEN_RE = re.compile(r"^([A-Z]+?)(\d+)$")
APP_WORDS = {"APP": None, "CA": None, "ILS": "I", "LOC": "L", "RNAV": "R", "RNV": "R", "GPS": "R",
             "RNP": "H", "VOR": "V", "VIS": "VIS", "VISUAL": "VIS"}


class CommandError(Exception):
    pass


def find_aircraft(sim, word):
    word = word.upper()
    cands = [a for a in sim.aircraft if not a.live and a.state != "DONE"]
    exact = [a for a in cands if a.callsign == word]
    if exact:
        return exact[0]
    pre = [a for a in cands if a.callsign.startswith(word)]
    if len(pre) == 1:
        return pre[0]
    if word.isdigit():
        num = [a for a in cands if re.sub(r"^[A-Z]+", "", a.callsign) == word
               or a.callsign.endswith(word)]
        if len(num) == 1:
            return num[0]
    return None


def split_tokens(text):
    """Normalise "H 270" -> "H270" so both styles work."""
    raw = text.upper().replace(",", " ").split()
    out, i = [], 0
    while i < len(raw):
        t = raw[i]
        if t in ("H", "L", "R", "A", "C", "D", "S", "DB") and i + 1 < len(raw) and raw[i + 1].isdigit():
            out.append(t + raw[i + 1])
            i += 2
            continue
        out.append(t)
        i += 1
    return out


def parse(sim, text, selected=None):
    """Return (aircraft, [(verb, arg), ...]). Raises CommandError."""
    toks = split_tokens(text)
    if not toks:
        raise CommandError("empty command")
    ac = None
    first = toks[0]
    if not _is_command(first):
        ac = find_aircraft(sim, first)
        if ac is None:
            raise CommandError(f"unknown aircraft '{first}'")
        toks = toks[1:]
    if ac is None:
        if selected is None or selected.live or selected.state == "DONE":
            raise CommandError(f"unknown aircraft '{first}'")
        ac = selected
    if not toks:
        return ac, []

    acts, i = [], 0
    while i < len(toks):
        t = toks[i]
        nxt = toks[i + 1] if i + 1 < len(toks) else None
        if t in ("HO", "HANDOFF"):
            acts.append(("HO", None))
        elif t in ("ACC", "ACCEPT", "OK", "REL", "RELEASE"):
            acts.append(("ACC", None))
        elif t in ("X", "EXP", "EXPEDITE"):
            acts.append(("EXP", None))
        elif t in ("GA", "GOAROUND"):
            acts.append(("GA", None))
        elif t in ("DCT", "DIRECT", "PD"):
            if not nxt:
                raise CommandError("DCT needs a fix")
            fix = sim.airspace.fixes.get(nxt)
            if fix is None:
                raise CommandError(f"unknown fix {nxt}")
            acts.append(("DCT", fix))
            i += 1
        elif t == "HOLD":
            if not nxt:
                raise CommandError("HOLD needs a fix")
            fix = sim.airspace.fixes.get(nxt)
            if fix is None:
                raise CommandError(f"unknown fix {nxt}")
            acts.append(("HOLD", fix))
            i += 1
        elif t in ("RTE", "RESUME", "RON", "OWN"):
            acts.append(("RTE", None))
        elif t in ("DVIA", "DESCENDVIA"):
            acts.append(("VIA", "D"))
        elif t in ("CVIA", "CLIMBVIA"):
            acts.append(("VIA", "C"))
        elif t in APP_WORDS:
            kind = APP_WORDS[t]
            ap = ac.dest
            rid = None
            if nxt and sim.airspace.airport(nxt):
                ap = sim.airspace.airport(nxt)
                i += 1
                nxt = toks[i + 1] if i + 1 < len(toks) else None
            if nxt and re.fullmatch(r"\d{1,2}[LRC]?", nxt):
                rid = nxt
                i += 1
            elif nxt and ap is not None and any(p.id == nxt for p in ap.approaches):
                proc = next(p for p in ap.approaches if p.id == nxt)
                rid, kind = proc.rwy, proc.id
                i += 1
            if ap is None:
                raise CommandError("no destination - use APP <airport> <runway>")
            rw = ap.runway(rid) if rid else ap.active
            if rw is None:
                raise CommandError(f"{ap.id} has no runway {rid}")
            acts.append(("APP", (rw, kind)))
        else:
            m = TOKEN_RE.match(t)
            if not m:
                raise CommandError(f"don't understand '{t}'")
            verb, num = m.group(1), int(m.group(2))
            if verb == "H":
                acts.append(("HDG", (_hdg(num), 0)))
            elif verb in ("L", "TL"):
                acts.append(("HDG", (_hdg(num), -1)))
            elif verb in ("R", "TR"):
                acts.append(("HDG", (_hdg(num), 1)))
            elif verb in ("A", "C", "D", "CM", "DM"):
                alt = num * 100 if num < 1000 else num
                if not 1000 <= alt <= sim.airspace.ceiling:
                    raise CommandError(f"altitude must be 1000-{sim.airspace.ceiling}")
                acts.append(("ALT", alt))
            elif verb == "DB":
                if not 1 <= num <= 9:
                    raise CommandError("DB needs 1-9 (keypad layout, 5 = automatic)")
                acts.append(("DB", num))
            elif verb == "S":
                if not 60 <= num <= 350:
                    raise CommandError("speed must be 60-350")
                acts.append(("SPD", num))
            else:
                raise CommandError(f"don't understand '{t}'")
        i += 1
    return ac, acts


def _hdg(n):
    if not 0 <= n <= 360:
        raise CommandError("heading must be 001-360")
    return 360 if n == 0 else n


def _is_command(tok):
    if tok in ("HO", "HANDOFF", "ACC", "ACCEPT", "OK", "REL", "RELEASE", "X", "EXP", "EXPEDITE", "GA",
               "DCT", "DIRECT", "PD", "HOLD", "RTE", "RESUME", "RON", "OWN", "DVIA", "CVIA",
               "DESCENDVIA", "CLIMBVIA") or tok in APP_WORDS:
        return True
    m = TOKEN_RE.match(tok)
    return bool(m and m.group(1) in ("H", "L", "R", "A", "C", "D", "S", "TL", "TR", "CM", "DM", "DB"))
