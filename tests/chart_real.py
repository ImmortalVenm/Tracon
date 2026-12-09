"""Real FAA chart check (GitHub Actions; needs internet + rasterio).

Downloads the current Los Angeles sectional (and its neighbours for 'join'), builds the Central Coast
backdrop both ways, renders the scope fully zoomed out, and prints small JPEG thumbnails as base64
between markers so they can be looked at from the log.
"""
import base64
import os
import sys
import tempfile

os.environ.setdefault("SDL_VIDEODRIVER", "dummy")
os.environ.setdefault("SDL_AUDIODRIVER", "dummy")
ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, ROOT)
sys.path.insert(0, os.path.join(ROOT, "tests"))
os.chdir(ROOT)

import pygame  # noqa: E402

import run_all  # noqa: E402
from main import build  # noqa: E402
from tracon import charts  # noqa: E402
from tracon.ui import UI  # noqa: E402


def thumb(surf, label):
    w, h = surf.get_size()
    small = pygame.transform.smoothscale(surf, (640, int(640 * h / w)))
    p = os.path.join(tempfile.gettempdir(), label + ".jpg")
    pygame.image.save(small, p)
    data = base64.b64encode(open(p, "rb").read()).decode()
    print(f"===THUMB {label} {len(data)}===")
    for i in range(0, len(data), 4000):
        print(data[i:i + 4000])
    print(f"===END {label}===")


def main():
    pygame.init()
    pygame.display.set_mode((1600, 960))
    cfg = run_all.cfg_for(airspace="central_coast", chart_backdrop=True)
    sim, _ = build(cfg)
    sp = sim.airspace
    for edge in ("fade", "join"):
        charts.make_for(sp.center, sp.radius, "", progress=print, join=edge == "join")
        m = charts.load_backdrop(sp.center)
        print("source:", m.get("source"), "| layers:", [(round(h), os.path.getsize(p) >> 10) for p, h in
                                                        charts.backdrop_layers(m)])
        ui = UI(sim, dict(cfg, chart_edge=edge), None)
        ui.layers["chart"] = True
        ui.zoom = 0.8
        ui.draw()
        thumb(ui.screen, f"zoomout_{edge}")
        if edge == "fade":
            ui.zoom = 1.6
            ui.draw()
            thumb(ui.screen, "zoom16_fade")


if __name__ == "__main__":
    main()
