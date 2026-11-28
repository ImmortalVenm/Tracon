"""Where things live, for both "run from source" and the installed Windows .exe.

Installed (PyInstaller "frozen") builds sit in Program Files, which normal users
can't write to, so settings and generated data go to the user's own folder:
    C:\\Users\\<you>\\.tracon2026\\      (Linux: ~/.tracon2026/)
"""
import os
import sys

FROZEN = bool(getattr(sys, "frozen", False))

# Read-only files shipped with the program (built-in airspaces, README).
if FROZEN:
    APP_DIR = getattr(sys, "_MEIPASS", os.path.dirname(sys.executable))
else:
    APP_DIR = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))

USER_DIR = os.path.join(os.path.expanduser("~"), ".tracon2026")

# Settings: next to main.py when run from source (as before), user folder when installed.
CONFIG_PATH = os.path.join(USER_DIR if FROZEN else APP_DIR, "config.json")
SCORES_PATH = os.path.join(USER_DIR, "scores.json")

BUILTIN_AIRSPACES = os.path.join(APP_DIR, "airspaces")
USER_AIRSPACES = os.path.join(USER_DIR, "airspaces")
# FAA-built airspaces are written where the user can write.
WRITE_AIRSPACES = USER_AIRSPACES if FROZEN else BUILTIN_AIRSPACES


def airspace_dirs():
    out = []
    for d in (USER_AIRSPACES, BUILTIN_AIRSPACES):
        if d not in out and os.path.isdir(d):
            out.append(d)
    return out


def resolve_airspace(value):
    """Turn a config value ("airspaces/x.json", "x.json" or a full path) into a real file path."""
    if value and os.path.isabs(value) and os.path.exists(value):
        return value
    name = os.path.basename(value or "central_coast.json")
    for d in airspace_dirs():
        p = os.path.join(d, name)
        if os.path.exists(p):
            return p
    rel = os.path.join(APP_DIR, value or "")
    if value and os.path.exists(rel):
        return rel
    return os.path.join(BUILTIN_AIRSPACES, "central_coast.json")


def list_airspaces():
    names = set()
    for d in airspace_dirs():
        names.update(fn for fn in os.listdir(d) if fn.endswith(".json"))
    return sorted(names)
