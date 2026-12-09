"""Colour probe of the real Los Angeles sectional (GitHub only): what the printed legend panels look like
compared with the ocean and land, along lines of latitude from the chart's west edge to the coast."""
import os
import sys
from collections import Counter

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, ROOT)
import rasterio  # noqa: E402
from rasterio.warp import transform as wt  # noqa: E402

from tracon import charts  # noqa: E402

tif = charts._tif_from(charts.download_sectional("Los Angeles", progress=lambda m: None))
with rasterio.open(tif) as src:
    cmap = src.colormap(1) if src.count == 1 else None
    print("bands", src.count, "size", src.width, src.height, "palette" if cmap else "rgb")
    idx = src.read(1, out_shape=(src.height // 4, src.width // 4))
    sx, sy = src.width / idx.shape[1], src.height / idx.shape[0]
    for lat in (35.6, 35.2, 34.8, 34.4, 34.0, 33.6):
        row = []
        for k in range(0, 31):
            lon = -122.0 + k * 0.06
            x, y = wt("EPSG:4326", src.crs, [lon], [lat])
            r, c = src.index(x[0], y[0])
            r, c = int(r / sy), int(c / sx)
            win = idx[max(0, r - 6):r + 7, max(0, c - 6):c + 7].ravel().tolist()
            v, n = Counter(win).most_common(1)[0]
            col = cmap[v][:3] if cmap else v
            row.append(f"{lon:.2f}:{col}x{n * 100 // len(win)}%")
        print(f"lat {lat}:", "  ".join(row))
    whole = Counter(idx.ravel().tolist()).most_common(14)
    print("most common colours:", [((cmap[v][:3] if cmap else v), round(n * 100 / idx.size, 1)) for v, n in whole])
