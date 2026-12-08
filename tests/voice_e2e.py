"""End-to-end voice check: synthesised speech -> Vosk -> translator -> command.

Needs: espeak-ng, numpy, vosk, and the model unzipped (VOSK_MODEL=path, default ~/.tracon2026/voice/<model>).
    python tests/voice_e2e.py
The voice is a robot (espeak-ng), so this is a floor for accuracy, not a measure of a real person's voice.
Exits 1 if fewer than MIN_OK phrases come out right.
"""
import os
import subprocess
import sys
import tempfile
import wave

os.environ.setdefault("SDL_VIDEODRIVER", "dummy")
os.environ.setdefault("SDL_AUDIODRIVER", "dummy")
ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, ROOT)
sys.path.insert(0, os.path.join(ROOT, "tests"))
os.chdir(ROOT)

import numpy as np  # noqa: E402
import vosk  # noqa: E402

import run_all  # noqa: E402
from main import build  # noqa: E402
from tracon import voice  # noqa: E402

MIN_OK = 0.7


def speak(text, path):
    subprocess.run(["espeak-ng", "-s", "150", "-w", path, text], check=True)


def wav_16k(path):
    with wave.open(path, "rb") as w:
        rate, n = w.getframerate(), w.getnframes()
        x = np.frombuffer(w.readframes(n), dtype=np.int16).astype(np.float32)
    t_new = np.arange(0, len(x) / rate, 1 / voice.RATE)
    y = np.interp(t_new, np.arange(len(x)) / rate, x)
    pad = np.zeros(int(0.3 * voice.RATE), dtype=np.float32)      # a little silence each side, like a real press
    return np.concatenate([pad, y, pad]).astype(np.int16).tobytes()


def main():
    model_dir = os.environ.get("VOSK_MODEL", voice.model_path())
    vosk.SetLogLevel(-1)
    model = vosk.Model(model_dir)
    cfg = run_all.cfg_for(airspace="central_coast")
    sim, _ = build(cfg)
    for _ in range(3000):
        sim.update(1.0)
        if any(a.state == "INCOMING" and not a.live for a in sim.aircraft):
            break
    a = next(x for x in sim.aircraft if x.state == "INCOMING" and not x.live)
    sim.selected = a
    cs, say = a.callsign, " ".join(voice.callsign_phrases(a.callsign)[0])
    cases = [
        (f"{say} turn left heading two seven zero", f"{cs} L270"),
        (f"{say} turn right heading one two zero", f"{cs} R120"),
        (f"{say} descend and maintain four thousand", f"{cs} D40"),
        ("climb and maintain one one thousand", "C110"),
        ("descend and maintain three thousand five hundred", "D35"),
        ("fly heading three six zero", "H360"),
        ("reduce speed to one eight zero", "S180"),
        ("proceed direct golf victor oscar", "DCT GVO"),
        ("cleared i l s runway three zero approach", "ILS 30"),
        ("contact tower", "HO"),
        ("radar contact", "ACC"),
        ("go around", "GA"),
        ("expedite", "X"),
        ("resume own navigation", "RTE"),
    ]
    vocab = voice.vocabulary(sim)
    ok = 0
    with tempfile.TemporaryDirectory() as d:
        for i, (spoken, want) in enumerate(cases):
            p = os.path.join(d, f"{i}.wav")
            speak(spoken, p)
            heard = voice.recognise(model, wav_16k(p), vocab)
            got, _ = voice.translate(sim, heard)
            good = got == want
            ok += good
            print(f"{'PASS' if good else 'MISS'}  said {spoken!r}\n      heard {heard!r} -> {got!r} (want {want!r})")
    rate = ok / len(cases)
    print(f"\n{ok}/{len(cases)} phrases understood ({rate:.0%}); pass mark {MIN_OK:.0%}")
    sys.exit(0 if rate >= MIN_OK else 1)


if __name__ == "__main__":
    main()
