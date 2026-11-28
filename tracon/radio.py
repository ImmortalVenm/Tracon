"""Radio phraseology: turns commands into what the controller says and what the
pilot reads back, the way the original TRACON's Communications window did."""
import re

TELEPHONY = {
    "SKW": "SKYWEST", "UAL": "UNITED", "AAL": "AMERICAN", "ASA": "ALASKA", "SWA": "SOUTHWEST",
    "QXE": "HORIZON", "DAL": "DELTA", "JBU": "JETBLUE", "FFT": "FRONTIER", "NKS": "SPIRIT",
    "FDX": "FEDEX", "UPS": "UPS", "RCH": "REACH", "REACH": "REACH", "HERKY": "HERKY",
    "ENY": "ENVOY", "RPA": "BRICKYARD", "EJA": "EXECJET", "AAY": "ALLEGIANT", "HAL": "HAWAIIAN",
}
PHONETIC = dict(zip("ABCDEFGHIJKLMNOPQRSTUVWXYZ",
                    "ALFA BRAVO CHARLIE DELTA ECHO FOXTROT GOLF HOTEL INDIA JULIETT KILO LIMA MIKE "
                    "NOVEMBER OSCAR PAPA QUEBEC ROMEO SIERRA TANGO UNIFORM VICTOR WHISKEY XRAY YANKEE "
                    "ZULU".split()))


def callsign_words(cs):
    """SKW3301 -> SKYWEST 3301, N738PJ -> NOVEMBER 738 PAPA JULIETT."""
    m = re.fullmatch(r"([A-Z]+?)(\d+[A-Z]*)", cs or "")
    if cs.startswith("N") and m and m.group(1) == "N":
        tail = cs[1:]
        digits = re.match(r"\d+", tail).group(0)
        letters = tail[len(digits):]
        return "NOVEMBER " + digits + "".join(" " + PHONETIC.get(c, c) for c in letters)
    if m and m.group(1) in TELEPHONY:
        return f"{TELEPHONY[m.group(1)]} {m.group(2)}"
    return cs


def alt_words(ft):
    return f"FLIGHT LEVEL {ft // 100:03d}" if ft >= 18000 else f"{ft:,}"


def controller_line(cs, acts):
    """acts: list of (verb, text) already rendered by the sim -> one transmission."""
    parts = [t.upper() for v, t in acts if t]
    return f"{callsign_words(cs)}, " + ", ".join(parts) if parts else callsign_words(cs)


def readback(cs, acts):
    """Short pilot readback, e.g. 'LEFT 270, DOWN TO 5,000, SKYWEST 3301'."""
    out = []
    for verb, text in acts:
        t = (text or "").upper()
        if verb == "HDG":
            m = re.search(r"(LEFT|RIGHT)?\s*HEADING (\d+)", t)
            out.append(f"{m.group(1) + ' ' if m and m.group(1) else 'HEADING '}{m.group(2) if m else ''}")
        elif verb == "ALT":
            m = re.search(r"(CLIMB|DESCEND|MAINTAIN)\D*([\d,]+|FLIGHT LEVEL \d+)", t)
            if m:
                word = {"CLIMB": "UP TO", "DESCEND": "DOWN TO", "MAINTAIN": "MAINTAIN"}[m.group(1)]
                out.append(f"{word} {m.group(2)}")
            else:
                out.append(t)
        elif verb == "SPD":
            out.append(t.replace("REDUCE ", "").replace("INCREASE ", ""))
        elif verb == "HO":
            out.append(t.replace("CONTACT", "OVER TO"))
        elif verb in ("ACC",):
            out.append("ROGER")
        else:
            out.append(t)
    return ", ".join(x for x in out if x) + f", {callsign_words(cs)}"
