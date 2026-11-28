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


def build_backdrop(tif_or_zip, center, radius_nm, out_name, px=4096, progress=print):
    """Re-project the chart onto the game's local grid (equirectangular, NM)."""
    import numpy as np
    import rasterio
    from rasterio.warp import reproject, Resampling, transform as warp_transform
    from rasterio.transform import from_bounds

    tif = _tif_from(tif_or_zip)
    lat0, lon0 = center
    half = radius_nm * 1.15 * 1852.0          # metres, a little beyond the circle
    # Same maths as tracon.geo.Projection: 60 NM per degree of latitude.
    R = 60 * 1852.0 * 180.0 / 3.141592653589793
    dst_crs = f"+proj=eqc +lat_ts={lat0} +lat_0={lat0} +lon_0={lon0} +x_0=0 +y_0=0 +R={R} +units=m +no_defs"
    dst_tf = from_bounds(-half, -half, half, half, px, px)
    with rasterio.open(tif) as src:
        progress(f"Chart {os.path.basename(tif)}: {src.width}x{src.height}, {src.crs.to_string()[:60]}")
        # Is the airspace centre on this chart at all?
        xs, ys = warp_transform("EPSG:4326", src.crs, [lon0], [lat0])
        r, c = src.index(xs[0], ys[0])
        if not (0 <= r < src.height and 0 <= c < src.width):
            raise ValueError("The airspace centre is not on this chart - try the neighbouring sectional.")
        rgb = np.zeros((3, px, px), dtype=np.uint8)
        if src.count >= 3:
            bands = [src.read(i + 1) for i in range(3)]
        else:                                   # palette (8-bit colour map) image
            idx = src.read(1)
            cmap = src.colormap(1)
            lut = np.zeros((256, 3), dtype=np.uint8)
            for k, v in cmap.items():
                lut[k] = v[:3]
            bands = [lut[idx][:, :, i] for i in range(3)]
        for i, band in enumerate(bands):
            reproject(band, rgb[i], src_transform=src.transform, src_crs=src.crs,
                      dst_transform=dst_tf, dst_crs=dst_crs, resampling=Resampling.bilinear)
    os.makedirs(CACHE, exist_ok=True)
    png = os.path.join(CACHE, f"{out_name}.png")
    meta = os.path.join(CACHE, f"{out_name}.json")
    try:
        from PIL import Image
        Image.fromarray(np.transpose(rgb, (1, 2, 0))).save(png)
    except ImportError:
        import pygame
        surf = pygame.surfarray.make_surface(np.transpose(rgb, (2, 1, 0)))
        pygame.image.save(surf, png)
    with open(meta, "w", encoding="utf-8") as f:
        json.dump({"png": png, "half_nm": half / 1852.0, "center": [lat0, lon0], "source": os.path.basename(tif)}, f)
    progress(f"Chart backdrop saved: {png}")
    return png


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
    return m if os.path.exists(m["png"]) else None
