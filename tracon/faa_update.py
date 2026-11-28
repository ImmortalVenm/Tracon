"""Download the current FAA CIFP and build a real-data airspace file.

    python main.py --faa-update                     (uses the current airspace centre/radius)
    python main.py --faa-update --cifp CIFP_261126.zip   (use a file you downloaded yourself)

Source: FAA Aeronautical Information Services, CIFP (public domain), 28-day cycle.
"""
import datetime as dt
import json
import os
import ssl
import urllib.error
import urllib.request

from .cifp import CIFP, read_cifp_file

URL = "https://aeronav.faa.gov/Upload_313-d/cifp/CIFP_{yymmdd}.zip"
EPOCH = dt.date(2026, 10, 1)          # a known CIFP effective date; cycles are 28 days
CACHE = os.path.join(os.path.expanduser("~"), ".tracon2026", "faa")


def cycle_dates(today=None):
    """Effective date in force today, then the previous one (fallback)."""
    today = today or dt.date.today()
    n = (today - EPOCH).days // 28
    cur = EPOCH + dt.timedelta(days=28 * n)
    return [cur, cur - dt.timedelta(days=28)]


def download(progress=print):
    os.makedirs(CACHE, exist_ok=True)
    last_err = None
    for d in cycle_dates():
        name = f"CIFP_{d:%y%m%d}.zip"
        path = os.path.join(CACHE, name)
        if os.path.exists(path) and os.path.getsize(path) > 1_000_000:
            progress(f"Using cached {name}")
            return path
        url = URL.format(yymmdd=f"{d:%y%m%d}")
        progress(f"Downloading {url} ...")
        try:
            req = urllib.request.Request(url, headers={"User-Agent": "TRACON2026/1.1"})
            with urllib.request.urlopen(req, timeout=60, context=ssl.create_default_context()) as r, \
                    open(path + ".part", "wb") as f:
                total = int(r.headers.get("Content-Length") or 0)
                got = 0
                while True:
                    chunk = r.read(1 << 16)
                    if not chunk:
                        break
                    f.write(chunk)
                    got += len(chunk)
                    if total and got % (1 << 20) < (1 << 16):
                        progress(f"  {got >> 20} / {total >> 20} MB")
            os.replace(path + ".part", path)
            return path
        except (urllib.error.URLError, OSError) as e:
            last_err = e
            progress(f"  not available ({e}); trying previous cycle")
    raise RuntimeError(f"Could not download the CIFP: {last_err}")


def build(out_path, center, radius, name, cifp_path=None, progress=print, ceiling=17000):
    path = cifp_path or download(progress)
    progress("Reading CIFP (about 50 MB, takes a few seconds)...")
    data = CIFP(read_cifp_file(path))
    progress(f"Cycle {data.cycle}, effective {data.effective}. Extracting {radius} NM around {center}...")
    doc = data.extract(tuple(center), radius, name=name, ceiling=ceiling)
    os.makedirs(os.path.dirname(out_path), exist_ok=True)
    with open(out_path, "w", encoding="utf-8") as f:
        json.dump(doc, f, indent=1)
    n_proc = sum(len(a["procedures"][k]) for a in doc["airports"] for k in a["procedures"])
    progress(f"Wrote {out_path}: {len(doc['airports'])} airports, {n_proc} procedures, "
             f"{len(doc['fixes'])} fixes, {len(doc['airways'])} airways, {len(doc['airspace'])} airspace pieces")
    return doc
