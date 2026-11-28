"""Synthesised alert tones (no sound files needed) + optional spoken readbacks."""
import math
import queue
import threading
from array import array

RATE = 22050


class Audio:
    def __init__(self, enabled=True, voice=False):
        self.ok = False
        self.sounds = {}
        self.voice_q = None
        if enabled:
            try:
                import pygame
                pygame.mixer.init(frequency=RATE, size=-16, channels=1)
                mk = lambda parts: pygame.mixer.Sound(buffer=self._tones(parts))
                self.sounds = {
                    "conflict": mk([(1050, .12), (0, .05), (1050, .12), (0, .05), (1050, .12)]),
                    "alert": mk([(880, .15), (660, .15)]),
                    "handoff": mk([(1400, .06), (0, .04), (1400, .06)]),
                    "land": mk([(660, .08), (880, .12)]),
                    "error": mk([(220, .25)]),
                    "key": mk([(2000, .01)]),
                }
                self.ok = True
            except Exception:  # noqa: BLE001 - no audio device is fine
                self.ok = False
        if voice:
            try:
                import pyttsx3  # optional dependency
                self.voice_q = queue.Queue()
                threading.Thread(target=self._voice_loop, args=(pyttsx3,), daemon=True).start()
            except Exception:  # noqa: BLE001
                self.voice_q = None

    @staticmethod
    def _tones(parts, vol=0.35):
        buf = array("h")
        for freq, secs in parts:
            n = int(RATE * secs)
            for i in range(n):
                if freq == 0:
                    buf.append(0)
                    continue
                env = min(1.0, i / 200, (n - i) / 200)
                # slightly square-ish tone, like an old console speaker
                v = math.sin(2 * math.pi * freq * i / RATE)
                v = max(-0.6, min(0.6, v * 1.6))
                buf.append(int(v * env * vol * 32767))
        return buf.tobytes()

    def play(self, name):
        if self.ok and name in self.sounds:
            try:
                self.sounds[name].play()
            except Exception:  # noqa: BLE001
                pass

    def speak(self, text):
        if self.voice_q is not None and self.voice_q.qsize() < 3:
            self.voice_q.put(text)

    def _voice_loop(self, pyttsx3):
        try:
            eng = pyttsx3.init()
            eng.setProperty("rate", 185)
        except Exception:  # noqa: BLE001
            return
        while True:
            t = self.voice_q.get()
            try:
                eng.say(t)
                eng.runAndWait()
            except Exception:  # noqa: BLE001
                pass
