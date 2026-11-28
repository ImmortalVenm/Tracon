#!/usr/bin/env python3
"""Developer tool: rebuild tracon/data/us_airports.json.gz and the sector presets
from the public-domain OurAirports data (https://ourairports.com/data/), which is
itself largely derived from FAA sources.

    python tools/build_airport_data.py /path/to/ourairports-csv-folder

Players never need to run this; the output files ship with the game.
"""
import csv
import gzip
import json
import os
import re
import sys

HERE = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, HERE)

PAVED = re.compile(r"ASP|CON|PEM|BIT|PAV|TAR|MAC", re.I)
NAV_TYPES = {"VOR", "VORTAC", "VOR-DME", "TACAN"}

PRESETS = [
    # file stem, main airport, display name, radius NM
    ("los_angeles", "KLAX", "LOS ANGELES TRACON", 40),
    ("san_francisco", "KSFO", "NORCAL TRACON - SAN FRANCISCO", 40),
    ("chicago", "KORD", "CHICAGO TRACON", 40),
    ("miami", "KMIA", "MIAMI TRACON", 40),
    ("boston", "KBOS", "BOSTON TRACON", 40),
    ("seattle", "KSEA", "SEATTLE TRACON", 40),
]


def short_name(n):
    n = " " + n.upper() + " "
    for a, b in ((" INTERNATIONAL ", " INTL "), (" MUNICIPAL ", " MUNI "), (" REGIONAL ", " RGNL "),
                 (" AIRPORT ", " "), (" FIELD ", " FLD "), (" COUNTY ", " CO "), (" AIR FORCE BASE ", " AFB "),
                 (" NAVAL AIR STATION ", " NAS "), (" ARMY AIR FIELD ", " AAF "), ("  ", " ")):
        n = n.replace(a, b)
    return n.strip()[:32]


def num(v, d=None):
    try:
        return float(v)
    except (TypeError, ValueError):
        return d


def main(src):
    airports = {}
    for r in csv.DictReader(open(os.path.join(src, "airports.csv"), encoding="utf-8")):
        if r["iso_country"] != "US" or r["type"] not in ("large_airport", "medium_airport", "small_airport"):
            continue
        ident = (r["icao_code"] or r["gps_code"] or r["ident"]).strip().upper()
        lat, lon = num(r["latitude_deg"]), num(r["longitude_deg"])
        if not ident or lat is None or lon is None:
            continue
        airports[r["ident"]] = dict(id=ident, name=short_name(r["name"]), lat=round(lat, 5), lon=round(lon, 5),
                                    elev=int(num(r["elevation_ft"], 0) or 0), size=r["type"][0].upper(),
                                    city=(r["municipality"] or "")[:30], runways=[])
    for r in csv.DictReader(open(os.path.join(src, "runways.csv"), encoding="utf-8")):
        a = airports.get(r["airport_ident"])
        if a is None or r["closed"] == "1" or not PAVED.search(r["surface"] or ""):
            continue
        length = int(num(r["length_ft"], 0) or 0)
        if length < 3000:
            continue
        ends = []
        for e in ("le", "he"):
            la, lo, hd = num(r[e + "_latitude_deg"]), num(r[e + "_longitude_deg"]), num(r[e + "_heading_degT"])
            rid = (r[e + "_ident"] or "").strip().upper()
            if la is None or lo is None or not re.fullmatch(r"\d{1,2}[LRC]?", rid):
                ends = []
                break
            ends.append([rid.zfill(2) if rid[-1].isdigit() else rid.zfill(3), round(la, 5), round(lo, 5),
                         None if hd is None else round(hd, 1), length])
        if len(ends) == 2:
            if ends[0][3] is None or ends[1][3] is None:          # compute true course from the ends
                import math
                k = math.cos(math.radians(ends[0][1]))
                b = math.degrees(math.atan2((ends[1][2] - ends[0][2]) * k, ends[1][1] - ends[0][1])) % 360
                ends[0][3], ends[1][3] = round(b, 1), round((b + 180) % 360, 1)
            a["runways"] += ends
    apts = [a for a in airports.values() if a["runways"]]
    navs = []
    for r in csv.DictReader(open(os.path.join(src, "navaids.csv"), encoding="utf-8")):
        if r["iso_country"] == "US" and r["type"] in NAV_TYPES:
            la, lo = num(r["latitude_deg"]), num(r["longitude_deg"])
            if la is not None and lo is not None:
                navs.append([r["ident"].upper(), r["type"], round(la, 5), round(lo, 5)])
    out = {"source": "OurAirports (public domain), https://ourairports.com/data/", "airports": apts, "navaids": navs}
    dst = os.path.join(HERE, "tracon", "data", "us_airports.json.gz")
    os.makedirs(os.path.dirname(dst), exist_ok=True)
    with gzip.open(dst, "wt", encoding="utf-8") as f:
        json.dump(out, f, separators=(",", ":"))
    print(f"{len(apts)} airports, {len(navs)} navaids -> {dst} ({os.path.getsize(dst) // 1024} KB)")

    from tracon import sectors
    for stem, icao, name, radius in PRESETS:
        doc = sectors.build_sector(icao, radius=radius, name=name)
        p = os.path.join(HERE, "airspaces", stem + ".json")
        with open(p, "w", encoding="utf-8") as f:
            json.dump(doc, f, indent=1)
        print(f"  {p}: {len(doc['airports'])} airports, {len(doc['navaids'])} navaids")


if __name__ == "__main__":
    main(sys.argv[1] if len(sys.argv) > 1 else ".")
