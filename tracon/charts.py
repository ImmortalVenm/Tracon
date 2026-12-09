"""Optional chart backdrop: FAA VFR sectional, re-projected under the radar scope.

These are the same FAA charts SkyVector and FltPlan.com display, taken straight
from the source (free, public domain): https://www.faa.gov/air_traffic/flight_info/aeronav/digital_products/vfr/

Needs the optional packages `rasterio` and `numpy`:   pip install rasterio
Output: a PNG + JSON in ~/.tracon2026/charts/ that the game loads (F9 toggles it).
"""
import datetime as dt
import json
import os
import ssl
import urllib.error
import urllib.request
import zipfile

CACHE = os.path.join(os.path.expanduser("~"), ".tracon2026", "charts")
VISUAL_EPOCH = dt.date(2026, 10, 29)        # a known sectional edition date; editions are 56 days
URL = "https://aeronav.faa.gov/visual/{mmddyyyy}/sectional-files/{name}.zip"
SECTIONALS = ["Los Angeles", "San Francisco", "Las Vegas", "Phoenix", "Klamath Falls", "Seattle",
              "Salt Lake City", "Denver", "Albuquerque", "El Paso", "Dallas-Ft Worth", "Houston",
              "San Antonio", "Kansas City", "Omaha", "Chicago", "Detroit", "New York", "Washington",
              "Atlanta", "Charlotte", "Jacksonville", "Miami", "New Orleans", "Memphis", "St Louis",
              "Cincinnati", "Montreal", "Halifax", "Green Bay", "Twin Cities", "Billings", "Great Falls",
              "Cheyenne", "Wichita", "Brownsville", "Hawaiian Islands", "Anchorage", "Fairbanks", "Juneau"]


# Corner coordinates of each sectional (SW, NW, SE, NE) as (lat, lon) in degrees, from the FAA's
# chart specification "IAC 2" (21 October 2026), Table 1.3 "Corner Coordinates - Sectional Charts".
# https://www.faa.gov/air_traffic/flight_info/aeronav/iac/media/IAC2/IAC-2-21OCT2026-complete.pdf
def _d(deg, mins, west=True):
    v = deg + mins / 60.0
    return -v if west else v


def _box(sw, nw, se, ne):
    return [(_d(*sw[0], west=False), _d(*sw[1])), (_d(*nw[0], west=False), _d(*nw[1])),
            (_d(*se[0], west=False), _d(*se[1])), (_d(*ne[0], west=False), _d(*ne[1]))]


COVERAGE = {
    "Albuquerque": _box(((32, 0), (109, 0)), ((36, 13), (109, 0)), ((32, 0), (101, 59)), ((36, 12), (101, 47))),
    "Anchorage": _box(((60, 0), (151, 30)), ((64, 10), (151, 30)), ((60, 0), (140, 16)), ((64, 6), (139, 24))),
    "Atlanta": _box(((32, 0), (88, 0)), ((36, 13), (88, 0)), ((32, 0), (80, 59)), ((36, 12), (80, 47))),
    "Billings": _box(((44, 26), (109, 0)), ((49, 1), (109, 0)), ((44, 25), (100, 39)), ((48, 59), (100, 17))),
    "Brownsville": _box(((24, 0), (103, 0)), ((28, 13), (103, 0)), ((24, 0), (96, 44)), ((28, 12), (96, 36))),
    "Charlotte": _box(((32, 0), (82, 0)), ((36, 13), (82, 0)), ((32, 0), (75, 12)), ((36, 12), (75, 1))),
    "Cheyenne": _box(((40, 0), (109, 0)), ((44, 31), (109, 0)), ((40, 0), (100, 57)), ((44, 30), (100, 39))),
    "Chicago": _box(((40, 0), (93, 0)), ((44, 13), (93, 0)), ((40, 0), (84, 57)), ((44, 12), (84, 40))),
    "Cincinnati": _box(((36, 0), (85, 0)), ((40, 13), (85, 0)), ((36, 0), (77, 57)), ((40, 12), (77, 45))),
    "Dallas-Ft Worth": _box(((32, 0), (102, 0)), ((36, 13), (102, 0)), ((32, 0), (94, 59)), ((36, 12), (94, 47))),
    "Denver": _box(((35, 35), (111, 0)), ((40, 3), (111, 0)), ((35, 35), (103, 57)), ((40, 2), (103, 44))),
    "Detroit": _box(((40, 0), (85, 0)), ((44, 13), (85, 0)), ((40, 0), (76, 57)), ((44, 12), (76, 40))),
    "El Paso": _box(((28, 0), (109, 0)), ((32, 13), (109, 0)), ((28, 0), (102, 36)), ((32, 12), (102, 28))),
    "Fairbanks": _box(((64, 0), (158, 0)), ((68, 10), (158, 0)), ((64, 0), (144, 55)), ((68, 7), (143, 45))),
    "Great Falls": _box(((44, 26), (117, 0)), ((49, 1), (117, 0)), ((44, 25), (108, 39)), ((48, 59), (108, 17))),
    "Green Bay": _box(((44, 0), (93, 0)), ((48, 20), (93, 0)), ((44, 0), (84, 41)), ((48, 18), (84, 21))),
    "Halifax": _box(((44, 0), (69, 0)), ((48, 13), (69, 0)), ((44, 0), (60, 57)), ((48, 12), (60, 39))),
    "Hawaiian Islands": _box(((21, 52), (160, 55)), ((23, 36), (159, 43)), ((18, 22), (155, 22)), ((20, 4), (154, 7))),
    "Houston": _box(((28, 0), (97, 0)), ((32, 13), (97, 0)), ((28, 0), (90, 36)), ((32, 12), (90, 28))),
    "Jacksonville": _box(((28, 0), (85, 0)), ((32, 13), (85, 0)), ((28, 0), (78, 36)), ((32, 13), (78, 28))),
    "Juneau": _box(((56, 0), (141, 0)), ((60, 10), (141, 0)), ((56, 0), (130, 25)), ((60, 8), (129, 44))),
    "Kansas City": _box(((36, 0), (97, 0)), ((40, 13), (97, 0)), ((36, 0), (89, 57)), ((40, 12), (89, 45))),
    "Klamath Falls": _box(((40, 0), (125, 0)), ((44, 31), (125, 0)), ((40, 0), (116, 57)), ((44, 30), (116, 39))),
    "Las Vegas": _box(((35, 35), (118, 0)), ((40, 3), (118, 0)), ((35, 25), (110, 55)), ((40, 2), (110, 41))),
    "Los Angeles": _box(((32, 0), (122, 0)), ((36, 6), (122, 0)), ((32, 0), (114, 45)), ((36, 5), (114, 34))),
    "Memphis": _box(((32, 0), (95, 0)), ((36, 13), (95, 0)), ((32, 0), (87, 59)), ((36, 12), (87, 47))),
    "Miami": _box(((24, 0), (83, 0)), ((28, 7), (83, 0)), ((24, 0), (76, 40)), ((28, 6), (76, 32))),
    "Montreal": _box(((44, 0), (77, 0)), ((48, 13), (77, 0)), ((44, 0), (68, 41)), ((48, 12), (68, 21))),
    "New Orleans": _box(((28, 0), (91, 0)), ((32, 13), (91, 0)), ((28, 0), (84, 36)), ((32, 12), (84, 28))),
    "New York": _box(((40, 0), (77, 0)), ((44, 13), (77, 0)), ((40, 0), (68, 57)), ((44, 12), (68, 40))),
    "Omaha": _box(((40, 0), (101, 0)), ((44, 31), (101, 0)), ((40, 0), (92, 57)), ((44, 30), (92, 39))),
    "Phoenix": _box(((31, 16), (116, 0)), ((35, 44), (116, 0)), ((31, 16), (108, 57)), ((35, 43), (108, 45))),
    "Salt Lake City": _box(((40, 0), (117, 0)), ((44, 31), (117, 0)), ((40, 0), (108, 57)), ((44, 30), (108, 39))),
    "San Antonio": _box(((28, 0), (103, 0)), ((32, 13), (103, 0)), ((28, 0), (96, 36)), ((32, 12), (96, 28))),
    "San Francisco": _box(((36, 0), (125, 0)), ((40, 13), (125, 0)), ((36, 0), (117, 55)), ((40, 12), (117, 43))),
    "Seattle": _box(((44, 26), (125, 0)), ((49, 1), (125, 0)), ((44, 25), (116, 39)), ((48, 59), (116, 39))),
    "St Louis": _box(((36, 0), (91, 0)), ((40, 13), (91, 0)), ((36, 0), (83, 57)), ((40, 12), (83, 45))),
    "Twin Cities": _box(((44, 26), (101, 0)), ((49, 1), (101, 0)), ((44, 25), (92, 39)), ((48, 59), (92, 17))),
    "Washington": _box(((36, 0), (79, 0)), ((40, 13), (79, 0)), ((36, 0), (71, 57)), ((40, 12), (71, 45))),
    "Wichita": _box(((36, 0), (104, 0)), ((40, 13), (104, 0)), ((36, 0), (96, 52)), ((40, 12), (96, 39))),
}


def _margin(lat, lon, box):
    """How far (degrees, roughly) a point is inside a chart's four-sided boundary; negative = outside."""
    sw, nw, se, ne = box
    import math
    k = math.cos(math.radians(lat))

    def side(a, b):            # signed distance from the line a->b, positive on the inside (left of a->b)
        ax, ay = a[1] * k, a[0]
        bx, by = b[1] * k, b[0]
        px, py = lon * k, lat
        dx, dy = bx - ax, by - ay
        return ((dx * (py - ay)) - (dy * (px - ax))) / max(1e-9, math.hypot(dx, dy))
    return min(side(sw, se), side(se, ne), side(ne, nw), side(nw, sw))


def sectional_for(lat, lon):
    """The FAA sectional that covers a point best (the point furthest inside it), or None."""
    best, bm = None, 0.0
    for name, box in COVERAGE.items():
        m = _margin(lat, lon, box)
        if m > bm:
            best, bm = name, m
    return best


def editions(today=None):
    today = today or dt.date.today()
    n = (today - VISUAL_EPOCH).days // 56
    cur = VISUAL_EPOCH + dt.timedelta(days=56 * n)
    return [cur, cur - dt.timedelta(days=56)]


def available():
    try:
        import numpy  # noqa: F401
        import rasterio  # noqa: F401
        return True
    except ImportError:
        return False


def download_sectional(name, progress=print):
    os.makedirs(CACHE, exist_ok=True)
    last = None
    for d in editions():
        for fname in (name.replace(" ", "_"), name.replace(" ", "%20"), name.replace(" ", "")):
            local = os.path.join(CACHE, f"{name.replace(' ', '_')}_{d:%Y%m%d}.zip")
            if os.path.exists(local) and zipfile.is_zipfile(local):
                return local
            url = URL.format(mmddyyyy=f"{d:%m-%d-%Y}", name=fname)
            progress(f"Downloading {url}")
            try:
                req = urllib.request.Request(url, headers={"User-Agent": "TRACON2026/1.1"})
                with urllib.request.urlopen(req, timeout=60, context=ssl.create_default_context()) as r, \
                        open(local + ".part", "wb") as f:
                    got = 0
                    while True:
                        b = r.read(1 << 16)
                        if not b:
                            break
                        f.write(b)
                        got += len(b)
                        if got % (8 << 20) < (1 << 16):
                            progress(f"  {got >> 20} MB")
                os.replace(local + ".part", local)
                if zipfile.is_zipfile(local):
                    return local
            except (urllib.error.URLError, OSError) as e:
                last = e
    raise RuntimeError(f"Could not download the {name} sectional ({last}). Download the GEO-TIFF zip from the "
                       f"FAA VFR page yourself and use --chart-file.")


def _tif_from(path):
    if zipfile.is_zipfile(path):
        out_dir = os.path.join(CACHE, os.path.splitext(os.path.basename(path))[0])
        with zipfile.ZipFile(path) as z:
            tifs = [n for n in z.namelist() if n.lower().endswith((".tif", ".tiff"))]
            if not tifs:
                raise ValueError("no .tif in the zip")
            main = max(tifs, key=lambda n: z.getinfo(n).file_size)      # main body, not the insets
            z.extractall(out_dir, [n for n in z.namelist() if os.path.splitext(n)[0] == os.path.splitext(main)[0]])
            return os.path.join(out_dir, main)
    return path


# Backdrop layers: a sharp inner image for zoomed-in work and a wider, lighter one so
# the chart still fills the scope at full zoom-out (the view reaches ~3.1x radius on a 21:9 screen).
LAYERS = ((1.15, 4096), (3.2, 2560))      # (half-width as a multiple of the radius, pixels)
FORMAT = 3                                  # bump when the backdrop layout changes (3: collar trimmed)


def _save_rgba(rgb, alpha, png):
    """Save with pygame (Pillow isn't in the packaged builds). Transparent where the chart has no data."""
    import numpy as np
    import pygame
    h, w = alpha.shape
    surf = pygame.Surface((w, h), pygame.SRCALPHA, 32)
    px = pygame.surfarray.pixels3d(surf)
    px[...] = np.transpose(rgb, (1, 0, 2))      # (rows, cols, 3) -> pygame (x, y, 3)
    del px
    a = pygame.surfarray.pixels_alpha(surf)
    a[...] = alpha.T
    del a
    pygame.image.save(surf, png)


def _name_from_path(path):
    """Which sectional a downloaded/handed-in file is, from its name (e.g. Los_Angeles_20261029.zip)."""
    base = os.path.basename(path).replace("_", " ").replace("%20", " ").lower()
    hits = [n for n in COVERAGE if base.startswith(n.lower())]
    return max(hits, key=len) if hits else None


def neatline(name, inset_deg=0.01, steps=48):
    """The map body's outline (lat, lon) from the FAA corner table, edges densified so a curved
    parallel stays on the parallel once projected. Pulled in slightly so the black border and the
    printed margin (legend, title block, notes) never show."""
    sw, nw, se, ne = COVERAGE[name]
    lat_c = (sw[0] + nw[0]) / 2
    import math
    k = 1 / max(0.2, math.cos(math.radians(lat_c)))
    sw = (sw[0] + inset_deg, sw[1] + inset_deg * k)
    nw = (nw[0] - inset_deg, nw[1] + inset_deg * k)
    ne = (ne[0] - inset_deg, ne[1] - inset_deg * k)
    se = (se[0] + inset_deg, se[1] - inset_deg * k)
    ring = []
    for a, b in ((sw, se), (se, ne), (ne, nw), (nw, sw)):
        for i in range(steps):
            t = i / steps
            ring.append((a[0] + (b[0] - a[0]) * t, a[1] + (b[1] - a[1]) * t))
    return ring


def charts_around(center, half_nm, primary):
    """The primary sectional plus the neighbours that cover any part of the square around the airspace."""
    import math
    lat0, lon0 = center
    k = math.cos(math.radians(lat0))
    names = [primary] if primary else []
    n = 9
    for i in range(n):
        for j in range(n):
            y = -half_nm + 2 * half_nm * i / (n - 1)
            x = -half_nm + 2 * half_nm * j / (n - 1)
            c = sectional_for(lat0 + y / 60.0, lon0 + x / (60.0 * k))
            if c and c not in names:
                names.append(c)
    return names


def _read_rgb(src):
    import numpy as np
    if src.count >= 3:
        return [src.read(i + 1) for i in range(3)]
    idx = src.read(1)                           # palette (8-bit colour map) image
    cmap = src.colormap(1)
    lut = np.zeros((256, 3), dtype=np.uint8)
    for k, v in cmap.items():
        lut[k] = v[:3]
    return [lut[idx][:, :, i] for i in range(3)]


def hide_sea_panels(bands, inside, transform=None, progress=None, min_km2=15.0, fill=0.5):
    """Sectionals print their legend, notes and title block over open ocean inside the map body.
    Find large, mostly-filled areas of paper white (255, 255, 255) inside the map body and, where the
    area around them is ocean, paint them over with the ocean colour. White boxes on land (airspace notes)
    are left alone. Measured on the Los Angeles sectional: ocean (216, 232, 246), legend (255, 255, 255).
    Works on a thinned copy for speed; edits `bands` in place. Returns how many panels were hidden."""
    import numpy as np
    from rasterio import features
    from affine import Affine
    h, w = bands[0].shape
    step = max(1, int(round(min(h, w) / 1600)))
    r, g, b = (x[::step, ::step] for x in bands)
    ins = inside[::step, ::step] > 0
    white = (r >= 250) & (g >= 250) & (b >= 250) & ins
    px_km = abs(transform.a) / 1000.0 if transform is not None else None
    min_px = (min_km2 / (px_km * px_km)) if px_km else h * w * 0.002
    n = 0
    for geom, _ in features.shapes(white.astype(np.uint8), mask=white, transform=Affine.scale(step)):
        ring = geom["coordinates"][0]
        xs, ys = [p[0] for p in ring], [p[1] for p in ring]
        area = 0.5 * abs(sum(xs[i] * ys[i + 1] - xs[i + 1] * ys[i] for i in range(len(ring) - 1)))
        c0, c1, r0, r1 = int(min(xs)), int(max(xs)), int(min(ys)), int(max(ys))
        box = max(1, (c1 - c0) * (r1 - r0))
        if area < min_px or area / box < fill:
            continue
        # what's just around the box (inside the map body only)?
        pad = 6 * step
        R0, R1, C0, C1 = max(0, r0 - pad), min(h, r1 + pad), max(0, c0 - pad), min(w, c1 + pad)
        sl = (slice(R0 // step, R1 // step), slice(C0 // step, C1 // step))
        inner = np.zeros(ins[sl].shape, bool)
        inner[(r0 - R0) // step:(r1 - R0) // step, (c0 - C0) // step:(c1 - C0) // step] = True
        around = ins[sl] & ~inner
        if around.sum() < 20:
            continue
        cols = np.stack([r[sl][around], g[sl][around], b[sl][around]], axis=1)
        sea = (cols[:, 2].astype(int) >= 230) & (cols[:, 2].astype(int) - cols[:, 0].astype(int) >= 18)
        if sea.mean() < 0.35:
            continue                              # on land: a note box, keep it
        colour = np.median(cols[sea], axis=0).astype(np.uint8)
        region = inside[r0:r1, c0:c1] > 0
        for k in range(3):
            bands[k][r0:r1, c0:c1][region] = colour[k]
        n += 1
        if progress:
            km2 = area * px_km * px_km if px_km else 0
            progress(f"  printed panel over the sea hidden: rows {r0}-{r1}, cols {c0}-{c1} ({km2:.0f} km2)")
    return n


def build_backdrop(sources, center, radius_nm, out_name, layers=LAYERS, progress=print, joined=False):
    """Re-project chart(s) onto the game's local grid (equirectangular, NM), one PNG per layer.

    sources: a .zip/.tif path, or a list of (path, sectional name or None) with the main chart first.
    Each chart is cut to its map body (the FAA corner table), so the printed margin never shows.
    Later sources only fill where earlier ones have nothing."""
    import numpy as np
    import rasterio
    from rasterio.features import geometry_mask
    from rasterio.warp import reproject, Resampling, transform as warp_transform
    from rasterio.transform import from_bounds

    if isinstance(sources, (str, os.PathLike)):
        sources = [(sources, _name_from_path(sources))]
    lat0, lon0 = center
    # Same maths as tracon.geo.Projection: 60 NM per degree of latitude.
    R = 60 * 1852.0 * 180.0 / 3.141592653589793
    dst_crs = f"+proj=eqc +lat_ts={lat0} +lat_0={lat0} +lon_0={lon0} +x_0=0 +y_0=0 +R={R} +units=m +no_defs"
    os.makedirs(CACHE, exist_ok=True)
    grids = []
    for mult, px in layers:
        half = radius_nm * mult * 1852.0
        grids.append((half, px, from_bounds(-half, -half, half, half, px, px),
                      np.zeros((px, px, 3), dtype=np.uint8), np.zeros((px, px), dtype=np.uint8)))
    used = []
    for n_src, (path, name) in enumerate(sources):
        tif = _tif_from(path)
        with rasterio.open(tif) as src:
            progress(f"Chart {os.path.basename(tif)}: {src.width}x{src.height}")
            if n_src == 0:
                xs, ys = warp_transform("EPSG:4326", src.crs, [lon0], [lat0])
                r, c = src.index(xs[0], ys[0])
                if not (0 <= r < src.height and 0 <= c < src.width):
                    raise ValueError("The airspace centre is not on this chart - try the neighbouring sectional.")
            bands = _read_rgb(src)
            if name in COVERAGE:                # keep only the map body
                ring = neatline(name)
                xs, ys = warp_transform("EPSG:4326", src.crs, [p[1] for p in ring], [p[0] for p in ring])
                geom = {"type": "Polygon", "coordinates": [list(zip(xs, ys)) + [(xs[0], ys[0])]]}
                inside = geometry_mask([geom], out_shape=(src.height, src.width), transform=src.transform,
                                       invert=True)
                valid = inside.astype(np.uint8) * 255
                del inside
                hide_sea_panels(bands, valid, src.transform, progress)
            else:
                valid = np.full((src.height, src.width), 255, dtype=np.uint8)
                progress("  (unknown chart: its printed margin can't be trimmed)")
            for half, px, dst_tf, rgb_out, a_out in grids:
                alpha = np.zeros((px, px), dtype=np.uint8)
                reproject(valid, alpha, src_transform=src.transform, src_crs=src.crs,
                          dst_transform=dst_tf, dst_crs=dst_crs, resampling=Resampling.nearest)
                fill = (alpha > 0) & (a_out == 0)
                if not fill.any():
                    continue
                for i, band in enumerate(bands):
                    tmp = np.zeros((px, px), dtype=np.uint8)
                    reproject(band, tmp, src_transform=src.transform, src_crs=src.crs,
                              dst_transform=dst_tf, dst_crs=dst_crs, resampling=Resampling.bilinear)
                    rgb_out[..., i][fill] = tmp[fill]
                a_out[fill] = 255
            del bands, valid
        used.append(os.path.basename(tif))
    out = []
    for n, (half, px, _, rgb_out, a_out) in enumerate(grids):
        png = os.path.join(CACHE, f"{out_name}_L{n}.png")
        _save_rgba(rgb_out, a_out, png)
        out.append({"png": png, "half_nm": half / 1852.0})
        progress(f"Chart layer {n + 1}/{len(grids)} saved: {png}")
    inner = min(out, key=lambda m: m["half_nm"])
    meta = os.path.join(CACHE, f"{out_name}.json")
    with open(meta, "w", encoding="utf-8") as f:
        json.dump({"format": FORMAT, "png": inner["png"], "half_nm": inner["half_nm"], "layers": out,
                   "radius_nm": radius_nm, "center": [lat0, lon0], "source": ", ".join(used),
                   "joined": bool(joined)}, f)
    return inner["png"]


def backdrop_layers(m):
    """[(png, half_nm), ...] widest first. Older single-image backdrops give one layer."""
    layers = m.get("layers") or [{"png": m["png"], "half_nm": m["half_nm"]}]
    return sorted(((x["png"], float(x["half_nm"])) for x in layers if os.path.exists(x["png"])),
                  key=lambda t: -t[1])


def backdrop_stale(m, radius_nm, joined=False):
    """True if this cached backdrop needs building again: older format (margin not trimmed, too small
    to fill the scope zoomed out) or the "join neighbouring charts" setting changed."""
    return (m.get("format", 1) < FORMAT or max(h for _, h in backdrop_layers(m)) < radius_nm * 3.0 - 1e-6
            or bool(m.get("joined", False)) != bool(joined))


def chart_for(center, override=""):
    """The sectional to use: the user's override if set, otherwise the one covering the airport."""
    if override and override in SECTIONALS:
        return override
    return sectional_for(center[0], center[1])


def make_for(center, radius_nm, override="", progress=print, join=False):
    """Download the right sectional for this airspace and build its backdrop. Returns the PNG path.
    join=True also downloads the neighbouring sectionals so the map carries on past the chart's edge."""
    name = chart_for(center, override)
    if name is None:
        raise RuntimeError("No FAA sectional covers this airport.")
    names = charts_around(center, radius_nm * LAYERS[-1][0], name) if join else [name]
    progress("Chart: " + " + ".join(f"{n} sectional" for n in names))
    sources = []
    for n in names:
        try:
            sources.append((download_sectional(n, progress), n))
        except RuntimeError as e:
            if n == name:
                raise
            progress(f"  skipped {n}: {e}")
    return build_backdrop(sources, center, radius_nm, backdrop_name(center), progress=progress, joined=join)


def backdrop_name(center):
    return f"chart_{center[0]:.3f}_{center[1]:.3f}".replace("-", "m").replace(".", "_")


def load_backdrop(center):
    meta = os.path.join(CACHE, backdrop_name(center) + ".json")
    if not os.path.exists(meta):
        return None
    with open(meta, "r", encoding="utf-8") as f:
        m = json.load(f)
    if abs(m["center"][0] - center[0]) > 1e-4 or abs(m["center"][1] - center[1]) > 1e-4:
        return None
    return m if backdrop_layers(m) else None
