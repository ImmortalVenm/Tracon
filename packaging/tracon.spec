# PyInstaller build recipe for TRACON 2026.
# Run from the repo root:  pyinstaller packaging/tracon.spec --noconfirm --clean
# Output: dist/TRACON2026/  (TRACON2026.exe + its support files)
import os
import sys

from PyInstaller.utils.hooks import collect_all

ROOT = os.path.dirname(SPECPATH)          # noqa: F821  (SPECPATH is provided by PyInstaller)

datas = [
    (os.path.join(ROOT, "airspaces", fn), "airspaces")
    for fn in ("central_coast.json", "los_angeles.json", "san_francisco.json", "chicago.json",
               "miami.json", "boston.json", "seattle.json")
] + [
    (os.path.join(ROOT, "tracon", "data", "us_airports.json.gz"), os.path.join("tracon", "data")),
    (os.path.join(ROOT, "README.md"), "."),
    (os.path.join(ROOT, "config.example.json"), "."),
] + [
    (os.path.join(ROOT, "tracon", "fonts", fn), os.path.join("tracon", "fonts"))
    for fn in sorted(os.listdir(os.path.join(ROOT, "tracon", "fonts")))
    if fn.endswith((".ttf", ".txt"))
]
binaries = []
hiddenimports = []

# Optional extras: bundled when installed in the build environment.
#   rasterio + numpy -> FAA sectional chart backdrop (menu key C)
#   pyttsx3          -> spoken pilot readbacks ("voice": true)
#   vosk             -> voice commands (speech recognition, its native libvosk)
#   _sounddevice_data-> PortAudio for the microphone (Windows/macOS wheels; Ubuntu uses libportaudio2)
for pkg in ("rasterio", "pyttsx3", "vosk", "_sounddevice_data"):
    try:
        __import__(pkg)
    except ImportError:
        print(f"[tracon.spec] optional package {pkg} not installed - skipping")
        continue
    d, b, h = collect_all(pkg)
    datas += d
    binaries += b
    hiddenimports += h
    print(f"[tracon.spec] bundling {pkg}")
try:
    import sounddevice  # noqa: F401
    hiddenimports += ["sounddevice", "_cffi_backend"]
    print("[tracon.spec] bundling sounddevice")
except Exception as e:  # noqa: BLE001 - no PortAudio on this build machine
    print(f"[tracon.spec] sounddevice not usable here ({e}) - skipping")

a = Analysis(
    [os.path.join(ROOT, "main.py")],
    pathex=[ROOT],
    binaries=binaries,
    datas=datas,
    hiddenimports=hiddenimports,
    excludes=["tkinter", "matplotlib", "IPython", "pytest", "PIL", "yaml"],
    noarchive=False,
)
pyz = PYZ(a.pure)

exe = EXE(
    pyz,
    a.scripts,
    [],
    exclude_binaries=True,
    name="TRACON2026",
    icon=os.path.join(ROOT, "packaging", "tracon.ico"),
    console=False,              # no black console window behind the game
    upx=False,
)

coll = COLLECT(
    exe,
    a.binaries,
    a.datas,
    name="TRACON2026",
    upx=False,
)
