"""The choices offered on the start screen and in Settings, and how each one maps to the game's settings.

Each choice list is [(value, label, description)].
"""
from .sim import LEVELS

TRAFFIC = [
    ("live", "Live aircraft - you control them",
     "Real aircraft near the airport (free ADS-B feeds) become your traffic. Simulated ones fill quiet gaps."),
    ("live-watch", "Live aircraft - watch only", "Real aircraft on the scope. You can't give them instructions."),
    ("sdr", "My SDR (dump1090) - you control them", "Your own dongle's aircraft become your traffic."),
    ("sdr-watch", "My SDR (dump1090) - watch only", "Your own dongle's aircraft on the scope."),
    ("sim", "Simulated only", "Like the original game. No internet needed."),
    ("fr24", "Flightradar24 - you control them", "Needs your paid Flightradar24 API token (Settings)."),
]

WEATHER = [
    ("real", "Real weather", "Live METAR: wind picks the runways, low cloud means missed approaches, real radar rain."),
    ("real+storms", "Real weather + extra storms", "Real weather plus moving storm cells to work around."),
    ("clear", "Clear (simulated)", "No weather trouble. Wind from Settings."),
    ("minimums", "Low cloud (simulated)", "Pilots may miss the approach and come back to you."),
    ("turbulent", "Turbulent (simulated)", "Bumpy: aircraft drift off their headings."),
    ("stormy", "Stormy (simulated)", "Moving storm cells. Center may be too busy to take handoffs."),
]

RULES = [
    ("classic", "Classic (1990 manual)", "Hand arrivals to the tower at the final approach fix; original scoring."),
    ("relaxed", "Relaxed", "Gentler rules: clear the approach, hand off once established."),
]


def difficulty():
    names = {1: "Quiet", 2: "Steady", 3: "Busy", 4: "Rush hour", 5: "Overload"}
    return [(n, f"{n} - {names[n]}", f"about {LEVELS[n][2]} aircraft in a Classic session") for n in range(1, 6)]


PILOTS = [("perfect", "Perfect", "Every instruction heard and flown exactly."),
          ("average", "Average", "Now and then a missed call or a wrong readback."),
          ("lousy", "Lousy", "Missed calls, wrong readbacks, drifting off heading.")]
EMERGENCIES = [("none", "None", ""), ("maybe", "Sometimes", "Fuel, engine or fire now and then; closed runways."),
               ("nightmare", "Often", "Expect several.")]
EQUIPMENT = [("perfect", "Perfect", ""), ("unreliable", "Unreliable", "Data blocks drop out now and then."),
             ("off", "Off", "Targets only - no data blocks. Hard!")]
ONOFF = [(True, "On", ""), (False, "Off", "")]
VOICE_SEND = [("send", "Send right away", "like a real radio"), ("enter", "Wait for Enter", "check it first")]
COUNT = [(None, "Automatic (from difficulty)", "")] + [(n, str(n), "") for n in (6, 8, 10, 12, 15, 18, 22, 26, 30, 36, 45, 60)]
MINUTES = [(n, f"{n} minutes", "") for n in (15, 20, 30, 45, 60, 90)]
SHIFT = [(0, "Endless", "")] + [(n, f"{n} minutes", "") for n in (15, 30, 45, 60, 90)]
WIND_DIR = [(d, f"{d:03d}°", "") for d in range(0, 360, 30)]
WIND_SPD = [(k, "Calm" if k == 0 else f"{k} kt", "") for k in (0, 5, 10, 15, 20, 25, 30)]
SDR_LINK = [("sbs", "SBS (port 30003)", "dump1090 --net: the usual choice"),
            ("dump1090", "dump1090 web page (aircraft.json)", "if only the web map is reachable")]
WINDOW = [("fit", "Fit my screen", "biggest window that fits (best for laptops)"), ((1280, 720), "1280 x 720", ""), ((1600, 960), "1600 x 960", ""), ((1920, 1080), "1920 x 1080", ""),
          ((2560, 1440), "2560 x 1440", "")]
DPI = [("auto", "Automatic", "sharp up to 150 % Windows scaling"), ("sharp", "Sharp", "real screen pixels"),
       ("stretch", "Let Windows enlarge it", "bigger, a little soft")]
CHART_EDGE = [("fade", "Fade out", "the chart fades away just past your airspace"),
              ("join", "Join the next charts", "also downloads the neighbouring sectionals")]
DETAIL = [(0, "Basic", "rings, airports, fixes"), (1, "Normal", "+ airways and airspace"),
          (2, "Everything", "+ all fixes")]


def label(choices, value):
    for v, lab, _ in choices:
        if v == value:
            return lab
    return str(value)


def apply(cfg):
    """Turn the friendly choices into the settings the game engine uses."""
    t = cfg.get("traffic", "live")
    link = cfg.get("sdr_link", "sbs")
    mode, source = {
        "live": ("live-seed", "live"), "live-watch": ("live-watch", "live"),
        "sdr": ("live-seed", link), "sdr-watch": ("live-watch", link),
        "sim": ("classic", "none"), "fr24": ("live-seed", "fr24"),
    }.get(t, ("classic", "none"))
    cfg["mode"], cfg["source"] = mode, source
    w = cfg.get("weather_mode", "real")
    if w in ("real", "real+storms"):
        cfg["real_weather"] = True
        cfg["weather"] = "stormy" if w == "real+storms" else "clear"
    else:
        cfg["real_weather"] = False
        cfg["weather"] = w
    return cfg
