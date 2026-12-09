"""Opening the game window at a size that fits the screen it's on.

Laptops and 2-in-1s often run Windows display scaling (150-250 %), which leaves about
1280 x 720 to 1536 x 960 of usable space. pygame reports the desktop size in the same
units the window uses, so fitting to it works whatever the scaling is.
"""
import os

import pygame

MIN_SIZE = (960, 600)
# Room for the window's title bar and the Windows taskbar, in the same units.
EDGE_W, EDGE_H = 16, 96


def windows_scale():
    """Windows display scaling of the main screen in percent (100, 125, 150...), or None elsewhere."""
    if os.name != "nt":
        return None
    try:
        import ctypes
        return int(ctypes.windll.shcore.GetScaleFactorForDevice(0))   # DEVICE_PRIMARY
    except Exception:  # noqa: BLE001 - older Windows
        return None


def setup_scaling(cfg):
    """Call before pygame.init(). Decides whether Windows stretches the game (blurry) or the game draws
    at the screen's real resolution (sharp). cfg "dpi": "auto" (sharp up to 150 % scaling), "sharp", "stretch".
    Uses SDL's SDL_WINDOWS_DPI_AWARENESS hint, which SDL also reads from the environment."""
    mode = cfg.get("dpi", "auto")
    scale = windows_scale()
    if mode == "auto":
        mode = "sharp" if scale is None or scale <= 150 else "stretch"
    os.environ["SDL_WINDOWS_DPI_AWARENESS"] = "permonitorv2" if mode == "sharp" else "unaware"
    return mode, scale


def desktop_size():
    try:
        sizes = pygame.display.get_desktop_sizes()
        if sizes:
            return tuple(sizes[0])
    except (pygame.error, AttributeError):
        pass
    info = pygame.display.Info()
    return info.current_w, info.current_h


def fit_size(want, desktop):
    """The wanted window size, shrunk (keeping nothing else) so it fits on the desktop."""
    dw, dh = desktop
    if dw <= 0 or dh <= 0:
        return tuple(want)
    w = min(int(want[0]), dw - EDGE_W)
    h = min(int(want[1]), dh - EDGE_H)
    return max(min(MIN_SIZE[0], dw), w), max(min(MIN_SIZE[1], dh), h)


def wanted(cfg):
    """cfg["window"]: [w, h], or "fit" (the default) for the biggest window that fits."""
    win = cfg.get("window", "fit")
    if not isinstance(win, (list, tuple)) or len(win) != 2:
        return (100000, 100000)
    return tuple(win)


def open_window(cfg):
    """Create (or re-create) the window. Returns the display surface."""
    os.environ.setdefault("SDL_VIDEO_CENTERED", "1")
    if cfg.get("fullscreen"):
        return pygame.display.set_mode((0, 0), pygame.FULLSCREEN)
    want = wanted(cfg)
    size = fit_size(want, desktop_size())
    screen = pygame.display.set_mode(size, pygame.RESIZABLE)
    if want[0] >= 100000:                      # "fit": also maximise, so it fills the screen neatly
        try:
            pygame.Window.from_display_module().maximize()
        except Exception:  # noqa: BLE001 - not every platform or pygame version can
            pass
    return pygame.display.get_surface() or screen
