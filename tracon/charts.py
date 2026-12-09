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
FORMAT = 2                                  # bump when the backdrop layout changes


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


def build_backdrop(tif_or_zip, center, radius_nm, out_name, layers=LAYERS, progress=print):
    """Re-project the chart onto the game's local grid (equirectangular, NM), one PNG per layer."""
    import numpy as np
    import rasterio
    from rasterio.warp import reproject, Resampling, transform as warp_transform
    from rasterio.transform import from_bounds

    tif = _tif_from(tif_or_zip)
    lat0, lon0 = center
    # Same maths as tracon.geo.Projection: 60 NM per degree of latitude.
    R = 60 * 1852.0 * 180.0 / 3.141592653589793
    dst_crs = f"+proj=eqc +lat_ts={lat0} +lat_0={lat0} +lon_0={lon0} +x_0=0 +y_0=0 +R={R} +units=m +no_defs"
    os.makedirs(CACHE, exist_ok=True)
    out = []
    with rasterio.open(tif) as src:
        progress(f"Chart {os.path.basename(tif)}: {src.width}x{src.height}, {src.crs.to_string()[:60]}")
        xs, ys = warp_transform("EPSG:4326", src.crs, [lon0], [lat0])
        r, c = src.index(xs[0], ys[0])
        if not (0 <= r < src.height and 0 <= c < src.width):
            raise ValueError("The airspace centre is not on this chart - try the neighbouring sectional.")
        if src.count >= 3:
            bands = [src.read(i + 1) for i in range(3)]
        else:                                   # palette (8-bit colour map) image
            idx = src.read(1)
            cmap = src.colormap(1)
            lut = np.zeros((256, 3), dtype=np.uint8)
            for k, v in cmap.items():
                lut[k] = v[:3]
            bands = [lut[idx][:, :, i] for i in range(3)]
        ones = np.full(bands[0].shape, 255, dtype=np.uint8)
        for n, (mult, px) in enumerate(layers):
            half = radius_nm * mult * 1852.0
            dst_tf = from_bounds(-half, -half, half, half, px, px)
            rgb = np.zeros((3, px, px), dtype=np.uint8)
            for i, band in enumerate(bands):
                reproject(band, rgb[i], src_transform=src.transform, src_crs=src.crs,
                          dst_transform=dst_tf, dst_crs=dst_crs, resampling=Resampling.bilinear)
            alpha = np.zeros((px, px), dtype=np.uint8)     # 255 where the chart has data, 0 beyond its edge
            reproject(ones, alpha, src_transform=src.transform, src_crs=src.crs,
                      dst_transform=dst_tf, dst_crs=dst_crs, resampling=Resampling.nearest)
            png = os.path.join(CACHE, f"{out_name}_L{n}.png")
            _save_rgba(np.transpose(rgb, (1, 2, 0)), alpha, png)
            out.append({"png": png, "half_nm": half / 1852.0})
            progress(f"Chart layer {n + 1}/{len(layers)} saved: {png}")
    inner = min(out, key=lambda m: m["half_nm"])
    meta = os.path.join(CACHE, f"{out_name}.json")
    with open(meta, "w", encoding="utf-8") as f:
        json.dump({"format": FORMAT, "png": inner["png"], "half_nm": inner["half_nm"], "layers": out,
                   "radius_nm": radius_nm, "center": [lat0, lon0], "source": os.path.basename(tif)}, f)
    return inner["png"]


def backdrop_layers(m):
    """[(png, half_nm), ...] widest first. Older single-image backdrops give one layer."""
    layers = m.get("layers") or [{"png": m["png"], "half_nm": m["half_nm"]}]
    return sorted(((x["png"], float(x["half_nm"])) for x in layers if os.path.exists(x["png"])),
                  key=lambda t: -t[1])


def backdrop_stale(m, radius_nm):
    """True if this cached backdrop is too small to fill the scope when zoomed out."""
    return m.get("format", 1) < FORMAT or max(h for _, h in backdrop_layers(m)) < radius_nm * 3.0 - 1e-6


def chart_for(center, override=""):
    """The sectional to use: the user's override if set, otherwise the one covering the airport."""
    if override and override in SECTIONALS:
        return override
    return sectional_for(center[0], center[1])


def make_for(center, radius_nm, override="", progress=print):
    """Download the right sectional for this airspace and build its backdrop. Returns the PNG path."""
    name = chart_for(center, override)
    if name is None:
        raise RuntimeError("No FAA sectional covers this airport.")
    progress(f"Chart: {name} sectional")
    path = download_sectional(name, progress)
    return build_backdrop(path, center, radius_nm, backdrop_name(center), progress=progress)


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
