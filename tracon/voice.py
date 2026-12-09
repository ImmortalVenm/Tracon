"""Voice commands: hold V, speak ATC phraseology, release.

  "American four one two turn left heading two seven zero"   ->  AAL412 L270
  "descend and maintain four thousand"                       ->  D40   (selected aircraft)
  "Skywest fifty three cleared ILS runway three zero"        ->  SKW53 ILS 30

Speech-to-text is Vosk (offline). Its recogniser is limited to ATC words plus the callsigns
and fixes on the scope, which keeps it accurate and fast on an ordinary CPU.
The translator (`translate`) is plain text-to-text so it can be tested without a microphone.
"""
import json
import os
import re
import threading
import time
import zipfile

MODEL_NAME = "vosk-model-small-en-us-0.15"
MODEL_URL = f"https://alphacephei.com/vosk/models/{MODEL_NAME}.zip"
VOICE_DIR = os.path.join(os.path.expanduser("~"), ".tracon2026", "voice")
RATE = 16000
TAP_SECS = 0.35            # a quicker press of V just types the letter V

# ------------------------------------------------------------------ vocabulary
DIGITS = {"zero": 0, "oh": 0, "one": 1, "two": 2, "three": 3, "tree": 3, "four": 4, "fower": 4, "five": 5,
          "fife": 5, "six": 6, "seven": 7, "eight": 8, "nine": 9, "niner": 9}
TEENS = {"ten": 10, "eleven": 11, "twelve": 12, "thirteen": 13, "fourteen": 14, "fifteen": 15,
         "sixteen": 16, "seventeen": 17, "eighteen": 18, "nineteen": 19}
TENS = {"twenty": 20, "thirty": 30, "forty": 40, "fifty": 50, "sixty": 60, "seventy": 70, "eighty": 80,
        "ninety": 90}
SCALES = {"hundred": 100, "thousand": 1000}
NUMBER_WORDS = set(DIGITS) | set(TEENS) | set(TENS) | set(SCALES)

PHONETIC = {"alpha": "A", "alfa": "A", "bravo": "B", "charlie": "C", "delta": "D", "echo": "E", "foxtrot": "F",
            "golf": "G", "hotel": "H", "india": "I", "juliet": "J", "juliett": "J", "kilo": "K", "lima": "L",
            "mike": "M", "november": "N", "oscar": "O", "papa": "P", "quebec": "Q", "romeo": "R",
            "sierra": "S", "tango": "T", "uniform": "U", "victor": "V", "whiskey": "W", "x-ray": "X",
            "xray": "X", "yankee": "Y", "zulu": "Z"}
LETTER_WORD = {v: k for k, v in PHONETIC.items() if k not in ("alfa", "juliett", "xray")}

# Airline telephony (radio call signs). FAA Order JO 7340.2 "Contractions" lists these designators.
TELEPHONY = {"AAL": "american", "UAL": "united", "DAL": "delta", "SWA": "southwest", "ASA": "alaska",
             "SKW": "skywest", "JBU": "jetblue", "NKS": "spirit", "FFT": "frontier wing", "QXE": "horizon",
             "FDX": "fedex", "UPS": "ups", "AAY": "allegiant", "HAL": "hawaiian", "ENY": "envoy",
             "RPA": "brickyard", "ASH": "air shuttle", "EJA": "execjet", "ACA": "air canada", "WJA": "westjet",
             "AWE": "cactus", "GTI": "giant", "ABX": "abex", "BAW": "speedbird", "DLH": "lufthansa",
             "AFR": "air france", "KAL": "korean air", "JAL": "japan air", "ANA": "all nippon",
             "CPA": "cathay", "QFA": "qantas", "VIR": "virgin", "AMX": "aeromexico", "VOI": "volaris",
             "RCH": "reach", "CNV": "convoy", "N": "november"}
# Words that are the same in one airline name but spoken as two words.
JOIN = {"jet blue": "jetblue", "sky west": "skywest", "fed ex": "fedex", "u p s": "ups", "x ray": "xray"}

APPROACH_WORDS = {"ils": "ILS", "localizer": "LOC", "rnav": "RNAV", "gps": "GPS", "visual": "VIS", "vor": "VOR"}
SIDE = {"left": "L", "right": "R", "center": "C"}

COMMAND_VOCAB = """turn left right heading fly climb descend maintain and to at via speed knots reduce increase
direct proceed hold cleared approach runway ils localizer rnav are nav gps visual vor i l s expedite go around
contact tower departure center handoff hand off radar resume own navigation accept gate flight level
please thanks good day the""".split()


# FAA phraseology says altitudes and headings digit by digit ("one six thousand"), so 13-19 are only
# needed for grouped flight numbers. Leaving them out stops "six turn" being heard as "sixteen".
RARE = {"thirteen", "fourteen", "fifteen", "sixteen", "seventeen", "eighteen", "nineteen"}


def base_vocabulary():
    return sorted((set(COMMAND_VOCAB) | NUMBER_WORDS | set(PHONETIC) | {"x", "ray"}) - RARE)


def callsign_phrases(callsign):
    """Ways a pilot/controller says a callsign, as lists of words. 'AAL412' -> american four one two, ..."""
    m = re.match(r"^([A-Z]+?)(\d+[A-Z]*)$", callsign) or re.match(r"^([A-Z]+)()$", callsign)
    if not m:
        return []
    prefix, rest = m.group(1), m.group(2)
    if prefix.startswith("N") and len(prefix) == 1:
        prefix = "N"
    names = []
    if prefix in TELEPHONY:
        names.append(TELEPHONY[prefix].split())
    if len(prefix) >= 4:                      # military / company words like HERKY, REACH, CACTUS
        names.append([prefix.lower()])
    names.append([LETTER_WORD[c] for c in prefix])
    tail = [LETTER_WORD[c] if c.isalpha() else _digit_word(c) for c in rest]
    out = [n + tail for n in names]
    if rest and rest.isdigit() and 2 <= len(rest) <= 4:   # group form: "fifty three", "twelve thirty four"
        grouped = _grouped(rest)
        if grouped:
            out += [n + grouped for n in names]
    return out


def _digit_word(c):
    return {"0": "zero", "1": "one", "2": "two", "3": "three", "4": "four", "5": "five", "6": "six",
            "7": "seven", "8": "eight", "9": "nine"}[c]


def _two(n):
    n = int(n)
    if n < 10:
        return None
    if n < 20:
        return [k for k, v in TEENS.items() if v == n][:1]
    t, d = divmod(n, 10)
    words = [k for k, v in TENS.items() if v == t * 10][:1]
    if d:
        words.append([k for k, v in DIGITS.items() if v == d][0])
    return words


def _grouped(num):
    if len(num) == 2:
        return _two(num)
    if len(num) == 3 and num[1] != "0":
        t = _two(num[1:])
        return [[k for k, v in DIGITS.items() if v == int(num[0])][0]] + t if t else None
    if len(num) == 4:
        a, b = _two(num[:2]), _two(num[2:])
        return a + b if a and b else None
    return None


def vocabulary(sim):
    """Every word the recogniser may hear right now."""
    words = set(base_vocabulary())
    for a in sim.aircraft:
        if a.state != "DONE":
            for p in callsign_phrases(a.callsign):
                words.update(p)
    for name in sim.airspace.fixes:
        if name.isalpha():
            words.add(name.lower())
    return sorted(words)


# ------------------------------------------------------------------ text -> command
def _normalise(text):
    t = " " + text.lower().replace("-", " ") + " "
    t = re.sub(r"[^a-z0-9 ]", " ", t)
    for k, v in JOIN.items():
        t = t.replace(f" {k} ", f" {v} ")
    t = t.replace(" are nav ", " rnav ").replace(" r nav ", " rnav ").replace(" i l s ", " ils ")
    t = t.replace(" go around ", " goaround ").replace(" hand off ", " handoff ")
    canon = {"niner": "nine", "tree": "three", "fife": "five", "fower": "four", "oh": "zero"}
    return [canon.get(w, w) for w in t.split() if w not in ("unk",)]


def read_number(words, i):
    """Read a spoken number from words[i:]. Returns (value, next_index, had_scale) or (None, i, False)."""
    j, digits, total, cur, scale_seen = i, "", 0, None, False
    while j < len(words):
        w = words[j]
        if w in DIGITS:
            digits += str(DIGITS[w])
        elif w in TEENS:
            digits += str(TEENS[w])
        elif w in TENS:
            v = TENS[w]
            if j + 1 < len(words) and words[j + 1] in DIGITS and DIGITS[words[j + 1]] != 0:
                v += DIGITS[words[j + 1]]
                j += 1
            digits += str(v)
        elif w in SCALES and (digits or cur):
            n = int(digits) if digits else cur
            total += n * SCALES[w]
            digits, scale_seen = "", True
        elif w.isdigit():                      # the recogniser sometimes writes numerals
            digits += w
        else:
            break
        j += 1
    if j == i:
        return None, i, False
    if scale_seen:
        return total + (int(digits) if digits else 0), j, True
    return (int(digits) if digits else None), j, False


def _read_letters(words, i):
    s, j = "", i
    while j < len(words) and words[j] in PHONETIC:
        s += PHONETIC[words[j]]
        j += 1
    return s, j


def match_callsign(sim, words):
    """Longest callsign spoken at the start. Returns (callsign or None, words used)."""
    best, used = None, 0
    for a in sim.aircraft:
        if a.state == "DONE" or a.live:
            continue
        for p in callsign_phrases(a.callsign):
            if len(p) > used and words[:len(p)] == p:
                best, used = a.callsign, len(p)
    if best:
        return best, used
    # Airline name heard but the number garbled: fine if only one aircraft has that name.
    owners = {}
    for a in sim.aircraft:
        if a.state == "DONE" or a.live:
            continue
        for p in callsign_phrases(a.callsign):
            for k in range(1, len(p)):
                if p[k] in NUMBER_WORDS:          # p[:k] is the name part
                    if words[:k] == p[:k]:
                        owners.setdefault(k, set()).add(a.callsign)
                    break
    for k in sorted(owners, reverse=True):
        if len(owners[k]) == 1:
            j = k
            while j < len(words) and (words[j] in NUMBER_WORDS or words[j] in PHONETIC):
                j += 1
            return next(iter(owners[k])), j
    # Flight number on its own ("four one two")
    n, j, scaled = read_number(words, 0)
    if n is not None and not scaled:
        hits = [a.callsign for a in sim.aircraft
                if a.state != "DONE" and not a.live and re.sub(r"^[A-Z]+", "", a.callsign) == str(n)]
        if len(hits) == 1 and (j >= len(words) or words[j] not in NUMBER_WORDS):
            return hits[0], j
    return None, 0


def _fix(sim, words, i):
    """A fix spoken as phonetic letters, as its name, or 'gate three'."""
    if i < len(words) and words[i] == "gate":
        n, j, _ = read_number(words, i + 1)
        if n is not None and f"GATE{n}" in sim.airspace.fixes:
            return f"GATE{n}", j
    letters, j = _read_letters(words, i)
    if letters and letters in sim.airspace.fixes:
        return letters, j
    if letters and ("K" + letters) in sim.airspace.fixes:
        return "K" + letters, j
    if i < len(words) and words[i].upper() in sim.airspace.fixes:
        return words[i].upper(), i + 1
    return None, i


def translate(sim, text):
    """Spoken words -> (command text for commands.parse, list of words not understood)."""
    words = _normalise(text)
    out, unknown = [], []
    cs, i = match_callsign(sim, words)
    if cs:
        out.append(cs)
    pending_alt = None          # "climb" / "descend" waiting for its number
    while i < len(words):
        w = words[i]
        nxt = words[i + 1] if i + 1 < len(words) else ""
        if w == "turn" and nxt in ("left", "right"):
            i += 1
            continue
        if w in ("left", "right") or w == "heading" or (w == "fly" and nxt == "heading"):
            letter = {"left": "L", "right": "R"}.get(w, "H")
            j = i + 1
            while j < len(words) and words[j] in ("heading", "fly", "turn"):
                j += 1
            n, j, _ = read_number(words, j)
            if n is None:
                unknown.append(w)
                i += 1
                continue
            out.append(f"{letter}{n:03d}")
            i = j
            continue
        if w in ("climb", "descend"):
            if nxt == "via":
                out.append("CVIA" if w == "climb" else "DVIA")
                i += 2
                continue
            pending_alt = "C" if w == "climb" else "D"
            i += 1
            continue
        if w in ("maintain", "and", "to", "at", "the", "flight", "level", "please", "thanks", "good", "day",
                 "proceed", "reduce", "increase", "radar") and not (w == "radar" and nxt == "contact"):
            if w == "maintain" and pending_alt is None:
                pending_alt = "A"
            i += 1
            continue
        if w == "speed":
            j = i + 1
            while j < len(words) and words[j] in ("to", "at", "of"):
                j += 1
            n, j, _ = read_number(words, j)
            if n is not None:
                out.append(f"S{n}")
                i = j + (1 if j < len(words) and words[j] == "knots" else 0)
                pending_alt = None
                continue
        if w in NUMBER_WORDS or w.isdigit():
            n, j, scaled = read_number(words, i)
            if n is not None and j < len(words) and words[j] == "knots":
                out.append(f"S{n}")
                i, pending_alt = j + 1, None
                continue
            if n is not None and pending_alt:
                # "four thousand" -> 4000 ft; "flight level one eight zero" / "five zero" -> hundreds of feet,
                # the same as typing A180 / A50.
                alt = n if (scaled or n >= 1000) else n * 100
                out.append(f"{pending_alt}{alt // 100}")
                pending_alt = None
                i = j
                continue
            unknown.append(w)
            i = j if j > i else i + 1
            continue
        if w == "direct":
            fix, j = _fix(sim, words, i + 1)
            if fix:
                out += ["DCT", fix]
                i = j
                continue
            unknown.append("direct")
            i += 1
            continue
        if w == "hold":
            j = i + 1 + (1 if nxt == "at" else 0)
            fix, j = _fix(sim, words, j)
            if fix:
                out += ["HOLD", fix]
                i = j
                continue
            unknown.append("hold")
            i += 1
            continue
        if w == "cleared" or w in APPROACH_WORDS or w == "approach":
            kind, j = "APP", i
            while j < len(words) and words[j] in ("cleared", "approach", "for", "the", "runway") or \
                    (j < len(words) and words[j] in APPROACH_WORDS):
                if words[j] in APPROACH_WORDS:
                    kind = APPROACH_WORDS[words[j]]
                j += 1
            # Misheard words between "cleared" and "runway" (e.g. "I L S" heard as "niner left"):
            # skip to the runway number, and leave the approach type to the default.
            if "runway" in words[j:j + 5] and (j >= len(words) or words[j] != "runway"):
                j = words.index("runway", j) + 1
            n, k, _ = read_number(words, j)
            if n is not None:
                rwy = str(n)
                if k < len(words) and words[k] in SIDE:
                    rwy += SIDE[words[k]]
                    k += 1
                while k < len(words) and words[k] == "approach":
                    k += 1
                out += [kind, rwy]
                i = k
            else:
                out.append(kind)
                i = j
            continue
        if w == "expedite":
            out.append("X")
        elif w == "goaround":
            out.append("GA")
        elif w == "resume" or (w == "own" and nxt == "navigation"):
            out.append("RTE")
            while i + 1 < len(words) and words[i + 1] in ("own", "navigation"):
                i += 1
        elif w in ("contact", "handoff"):
            out.append("HO")
            if i + 1 < len(words) and words[i + 1] in ("tower", "departure", "center", "approach"):
                i += 1
        elif w == "radar" and nxt == "contact":
            out.append("ACC")
            i += 1
        elif w == "accept":
            out.append("ACC")
        else:
            unknown.append(w)
        i += 1
    return " ".join(out), unknown


# ------------------------------------------------------------------ engine
def available():
    try:
        import sounddevice  # noqa: F401
        import vosk  # noqa: F401
        return True
    except Exception:  # noqa: BLE001 - missing PortAudio raises OSError
        return False


def model_path():
    return os.path.join(VOICE_DIR, MODEL_NAME)


def model_ready():
    return os.path.isfile(os.path.join(model_path(), "am", "final.mdl"))


def download_model(progress=print):
    """Download and unpack the small English model (about 40 MB) once."""
    import urllib.request
    os.makedirs(VOICE_DIR, exist_ok=True)
    if model_ready():
        progress("Voice model already installed.")
        return model_path()
    tmp = os.path.join(VOICE_DIR, MODEL_NAME + ".zip.part")
    progress(f"Downloading the voice model ({MODEL_NAME}, about 40 MB)...")
    with urllib.request.urlopen(MODEL_URL, timeout=60) as r, open(tmp, "wb") as f:
        size = int(r.headers.get("Content-Length") or 0)
        got, last = 0, 0.0
        while True:
            chunk = r.read(1 << 16)
            if not chunk:
                break
            f.write(chunk)
            got += len(chunk)
            if size and time.time() - last > 0.5:
                progress(f"Voice model: {got * 100 // size}%")
                last = time.time()
    with zipfile.ZipFile(tmp) as z:
        z.extractall(VOICE_DIR)
    os.remove(tmp)
    if not model_ready():
        raise RuntimeError("The voice model download looks incomplete - try again.")
    progress("Voice model installed.")
    return model_path()


class Listener:
    """Push-to-talk recorder + recogniser. All slow work happens on background threads."""

    def __init__(self):
        self.model = None
        self.status = "idle"      # idle | loading | downloading | ready | recording | thinking | error
        self.message = ""
        self.level = 0.0
        self._chunks = []
        self._stream = None
        self._result = None
        self._lock = threading.Lock()
        self._loader = None

    # -- model
    def prepare(self):
        """Load the model in the background (downloading it first if needed)."""
        if self.model is not None or (self._loader and self._loader.is_alive()):
            return
        if not available():
            self.status, self.message = "error", "Voice add-on missing (vosk / sounddevice)"
            return

        def job():
            try:
                if not model_ready():
                    self.status = "downloading"
                    download_model(lambda m: setattr(self, "message", m))
                self.status, self.message = "loading", "Loading the voice model..."
                import vosk
                vosk.SetLogLevel(-1)
                self.model = vosk.Model(model_path())
                self.status, self.message = "ready", "Voice ready - hold V and speak"
            except Exception as e:  # noqa: BLE001
                self.status, self.message = "error", f"Voice: {str(e)[:80]}"
        self._loader = threading.Thread(target=job, daemon=True)
        self._loader.start()

    # -- push to talk
    def start(self):
        if self._stream is not None:
            return True
        try:
            import sounddevice as sd
            self._chunks = []

            def cb(data, frames, t, status):
                b = bytes(data)
                self._chunks.append(b)
                if b:
                    import array
                    a = array.array("h", b)
                    peak = max(abs(min(a)), abs(max(a))) if a else 0
                    self.level = min(1.0, peak / 12000)
            self._stream = sd.RawInputStream(samplerate=RATE, channels=1, dtype="int16", blocksize=1600, callback=cb)
            self._stream.start()
            self.status = "recording"
            return True
        except Exception as e:  # noqa: BLE001
            self._stream = None
            self.status, self.message = "error", f"Microphone: {str(e)[:80]}"
            return False

    def cancel(self):
        self._close()
        self._chunks = []
        if self.status == "recording":
            self.status = "ready" if self.model else "idle"

    def stop(self, vocab):
        """Stop recording and recognise in the background; collect the text with result()."""
        self._close()
        audio, self._chunks = b"".join(self._chunks), []
        if self.model is None:
            self.status = self.status if self.status in ("downloading", "loading", "error") else "idle"
            return
        self.status = "thinking"
        threading.Thread(target=self._recognise, args=(audio, list(vocab)), daemon=True).start()

    def _recognise(self, audio, vocab):
        text = recognise(self.model, audio, vocab)
        with self._lock:
            self._result = text
        self.status = "ready"

    def result(self):
        with self._lock:
            r, self._result = self._result, None
        return r

    def _close(self):
        s, self._stream = self._stream, None
        self.level = 0.0
        if s is not None:
            try:
                s.stop()
                s.close()
            except Exception:  # noqa: BLE001
                pass


def recognise(model, audio, vocab):
    """16 kHz mono int16 bytes -> text, limited to `vocab` words."""
    import vosk
    rec = vosk.KaldiRecognizer(model, RATE, json.dumps(list(vocab) + ["[unk]"]))
    rec.AcceptWaveform(audio)
    return json.loads(rec.FinalResult()).get("text", "")
