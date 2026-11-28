"""Simplified aircraft performance table (game values, rounded typical figures)."""
import random

# type: (cruise_kt_in_tracon, approach_kt, min_kt, climb_fpm, descent_fpm, wake)
PERF = {
    "B738": (280, 145, 150, 2500, 2200, "M"),
    "A320": (280, 140, 145, 2500, 2200, "M"),
    "A321": (280, 145, 150, 2300, 2200, "M"),
    "B739": (280, 150, 155, 2300, 2200, "M"),
    "E175": (270, 135, 140, 2800, 2200, "M"),
    "CRJ9": (270, 140, 145, 2800, 2200, "M"),
    "DH8D": (240, 125, 130, 2200, 1800, "M"),
    "B752": (280, 145, 150, 3000, 2500, "H"),
    "C17":  (250, 125, 130, 2500, 2200, "H"),
    "C130": (230, 120, 125, 1800, 1800, "M"),
    "BE20": (220, 110, 115, 2000, 1800, "L"),
    "PC12": (210, 100, 105, 1600, 1500, "L"),
    "C172": (110, 70, 65, 700, 700, "L"),
    "SR22": (170, 90, 85, 1200, 1000, "L"),
    "CL35": (280, 130, 135, 3500, 2500, "M"),
}
DEFAULT = (250, 135, 140, 2200, 2000, "M")
ALIASES = {"B38M": "B738", "B39M": "B739", "B737": "B738", "A20N": "A320", "A21N": "A321", "A319": "A320",
           "E75L": "E175", "E75S": "E175", "E170": "E175", "CRJ7": "CRJ9", "CRJ2": "CRJ9", "DH8C": "DH8D",
           "B753": "B752", "B762": "B752", "C182": "C172", "C152": "C172", "PA28": "C172", "SR20": "SR22",
           "BE9L": "BE20", "B350": "BE20", "C560": "CL35", "C680": "CL35", "GLF4": "CL35", "C30J": "C130"}

AIRLINES = [
    ("SKW", ["E175", "CRJ9"], 5), ("UAL", ["B738", "A320", "B739"], 3),
    ("AAL", ["A321", "B738"], 3), ("ASA", ["B738", "B739"], 2),
    ("SWA", ["B738"], 3), ("QXE", ["E175", "DH8D"], 2), ("DAL", ["A321", "B752"], 1),
]
GA = [("N", ["C172", "SR22", "PC12", "BE20", "CL35"])]
MIL = [("RCH", ["C17"]), ("REACH", ["C17"]), ("HERKY", ["C130"])]


def perf(actype: str):
    t = (actype or "").upper()
    return PERF.get(t) or PERF.get(ALIASES.get(t, ""), DEFAULT)


def random_flight(rng: random.Random, military_ok=False):
    roll = rng.random()
    if military_ok and roll < 0.12:
        pre, types = rng.choice(MIL)
        return f"{pre}{rng.randint(100, 999)}", rng.choice(types)
    if roll < 0.75:
        tot = sum(w for _, _, w in AIRLINES)
        r = rng.uniform(0, tot)
        for code, types, w in AIRLINES:
            r -= w
            if r <= 0:
                return f"{code}{rng.randint(100, 4999)}", rng.choice(types)
    pre, types = GA[0]
    letters = "".join(rng.choice("ABCDEFGHJKLMNPRSTUVWXYZ") for _ in range(2))
    return f"N{rng.randint(1, 999)}{letters}", rng.choice(types)
