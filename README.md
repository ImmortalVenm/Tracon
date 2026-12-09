# TRACON 2026  (v1.4.0)

An approach-control radar game in the spirit of **TRACON (Wesson International, 1988)**, rebuilt for Windows 10/11 and Ubuntu, with optional real aircraft from your own SDR (dump1090) or free online ADS-B feeds.

Work the **Central Coast TRACON** (Santa Maria, San Luis Obispo, Santa Barbara, Lompoc, Vandenberg, Paso Robles), one of the original game's six sectors (Los Angeles, San Francisco, Chicago, Miami, Boston, Seattle), or **any US airport you type in**. Accept handoffs, line arrivals up for the tower, release and climb departures out through the exit fixes, and keep everyone 3 NM / 1,000 ft apart.

**New in v1.4: friendlier start, Settings, live aircraft you control, real weather**
- **New start screen:** Play (Airport, Traffic, Difficulty, Weather, Rules, then Start), Learn (lessons, demo, guide) and Settings. Every option is a drop-down list you click, or use the arrow keys and ENTER.
- **One "Traffic" choice**, defaulting to **live aircraft you control**: real aircraft near your airport (free ADS-B from adsb.lol, airplanes.live as backup) become your traffic, and simulated ones fill quiet gaps. Also: watch only, your own SDR, simulated only (offline), or Flightradar24.
- **Live aircraft follow their real path until you give them an instruction.** From then on they're yours, and a faint amber marker shows where the real one is (switch it off in Settings or with the rail button). Real flights you never touch don't cost points when they land or leave.
- **Real weather:** live METARs set the runways, announce **runway changes** when the wind shifts, show **VFR / MVFR / IFR / LIFR**, and low cloud means some approaches end in a go-around. **Real rain radar** (NWS NEXRAD via Iowa Environmental Mesonet) under the scope. Or choose simulated weather.
- **Chart follows the airport:** the FAA sectional is picked from the airport's position (FAA chart corner coordinates) and downloads by itself the first time you switch the chart layer on.
- **Commands panel:** a Commands tab that shows what fits the selected aircraft first (with its real fix names and altitudes), click to fill in the command line, and a **Pop out** button for its own window.
- **Settings screen** with tabs: Traffic & live data, Gameplay, Weather, Display (window size, full screen), Sound & voice, Maps & FAA data, About.
- **Selecting fixed:** clicking right on an aircraft always selects it, even when another aircraft's tag covers it. Click its tag to drag the tag instead.

**New in v1.3.1**
- **Ubuntu installer:** a `.deb` package. Double-click it, or `sudo apt install ./tracon2026_*.deb`. It adds **TRACON 2026** to the app menu and a `tracon2026` command.
- **GitHub builds the installers:** every release automatically gets the Windows installer and the Ubuntu `.deb`, built and tested by GitHub. You no longer need to build them on your own PC.
- A test suite (`python tests/run_all.py`) that GitHub runs on every change.
- **Zoom fixed:** map labels no longer pile up on each other or on aircraft tags (tags win; less important labels step aside). Zoom range 80% to 600%, and a **Reset view** button under the zoom buttons (or HOME).

**New in v1.3: the 2026 look**
- A new screen layout: top bar (score, rating, clock, progress, wind, traffic source, speed buttons), map-layer buttons on the left, a modern radar scope, flight-strip cards with **Accept** / **Release** buttons, and a selected-aircraft panel with a vertical profile.
- The command bar shows how the pilot will read your command as you type ("Reads as"), plus clickable suggestions.
- Conflict banner, legend, and clearer colours: white = yours, blue with rings = handoff offered, grey = handed off, yellow = conflict predicted, red = separation lost, amber diamond = live ADS-B.
- Menus, setup, lessons and the how-to guide use the same look. Fonts: Inter and JetBrains Mono (SIL Open Font License, included).
- The old green "classic" scope and the classic/modern switch are gone.

**New in v1.2**
- **Pick your airport** (menu key **A**): seven built-in sectors, or type any US airport code or name and a sector is built around it.
- **Classic Rules** (key **R**) from the 1990 TRACON II manual: tower and Center handoff windows, departure release, the original scoring table, efficiency ratings.
- **Session setup** (key **E**): number of aircraft and minutes, weather, wind, pilots, emergencies and radar equipment.
- **Radio phraseology**: your commands and the pilots' readbacks in plain radio English.
- **Six lessons** and a **self-playing demo** (keys **L** and **P**).

> Game data only. Not for real navigation.

---

## 1. Start it

### Windows
1. Install Python 3.10 or newer from python.org. Tick **"Add python.exe to PATH"**.
2. Unzip this folder.
3. Double-click `run_windows.bat`. The first run installs pygame-ce, which takes about a minute.

### Windows installer (no Python needed)
1. Download `TRACON2026-Setup-<version>.exe` from the repo's **Releases** page.
2. Run it. Windows may show **"Windows protected your PC"** because the installer isn't code-signed. Click **More info**, then **Run anyway**.
3. Start **TRACON 2026** from the Start menu or the desktop.

When installed this way, your settings, high scores and FAA downloads are kept in `C:\Users\<you>\.tracon2026\`. They stay there when you uninstall or upgrade.

### Ubuntu installer (.deb, no Python needed)
1. Download `tracon2026_<version>-1_amd64.deb` from the repo's **Releases** page.
2. Double-click it and click **Install**. Or in a terminal: `sudo apt install ./tracon2026_*_amd64.deb`
3. Start **TRACON 2026** from the app menu, or type `tracon2026`.

Settings, scores and downloads are kept in `~/.tracon2026/`. Remove it with `sudo apt remove tracon2026`. Your `~/.tracon2026` folder is kept.
The `.deb` is for 64-bit PCs (Ubuntu 22.04 or newer). On a Raspberry Pi, use the next method.

### Ubuntu from source (also Raspberry Pi)
1. `sudo apt install python3-venv python3-pip`
2. `cd Tracon-main` (the unzipped folder)
3. `./run_ubuntu.sh`

A short **how-to guide** opens first. Page through it with the arrow keys. Untick **"Show this guide when TRACON starts"** (or press **D**) if you don't want it every time. Open it again any time with **G** in the menu, and switch it back on with **O**.

On the start screen, pick your **Airport**, **Traffic**, **Difficulty** and **Weather**, then press **Start** (or ENTER).

---

## 2. Use real FAA data (new in v1.1). Do this once per month.
1. Open **Settings → Maps & FAA data** and click **Download** next to *Real fixes and procedures (FAA CIFP)*.
2. The game downloads the current FAA **CIFP** file (free). It reads it, then saves `airspaces/central_coast_tracon_faa.json` and switches to that airspace.
3. You now have:
   - real fixes and airways
   - Class C/D airspace outlines
   - aircraft that fly published **STARs** (arrivals) and **SIDs** (departures)
   - real **ILS / RNAV approaches**

The FAA reissues the CIFP every 28 days. Download again when a new one comes out.

If the download fails:
1. Get `CIFP_YYMMDD.zip` yourself from the FAA CIFP page.
2. Run `python main.py --faa-update --cifp CIFP_YYMMDD.zip`

Other area: `python main.py --faa-update --center 33.94 -118.40 --radius 50 --name "SOCAL"`

Use **Airport** on the start screen to switch between airspaces.

### Chart backdrop (optional)
1. In the game, click the **chart** button on the left rail (or press **F9**). The first time, the game downloads the FAA sectional that covers your airport and fits it under the scope; it appears when it's ready.
2. **Chart beyond your airspace** (Settings → Maps & FAA data): *Fade out* (default) fades the chart into the scope just past your airspace ring, like a radar video map. *Join the next charts* also downloads the neighbouring sectionals so the map carries on when you zoom out. The printed legend and margins are always trimmed off.
3. The chart is chosen automatically from the airport's position, using the corner coordinates in the FAA's chart specification (IAC 2). To force a different one: **Settings → Maps & FAA data → Chart backdrop**.
4. Running from source, the one-time chart add-on (`rasterio`) installs when you use **Settings → Maps & FAA data → Download the chart now**.

SkyVector and FltPlan.com show these same FAA charts. TRACON 2026 takes them straight from the FAA, because SkyVector's terms only allow attributed screenshots and FltPlan.com needs an account.

---

## 3. The start screen

| Choice | Options |
|---|---|
| **Airport** | a built-in sector, or any US airport (type its code or name) |
| **Traffic** | **Live aircraft - you control them** (default) · Live aircraft - watch only · My SDR (dump1090) - you control them · My SDR - watch only · Simulated only (offline, like the original) · Flightradar24 (paid token) |
| **Difficulty** | 1 Quiet to 5 Overload |
| **Weather** | **Real weather** (default) · Real weather + extra storms · Clear · Low cloud · Turbulent · Stormy (simulated) |
| **Rules** | Classic (1990 manual) · Relaxed |

Click a choice to open its list, or use TAB / the arrow keys and ENTER. **L** lessons · **P** demo · **G** how-to guide · **S** Settings · **ENTER** start · **ESC** quit.

Live traffic and real weather need an internet connection. If live traffic can't be reached, the game says so and fills in with simulated aircraft.

### Choosing an airport
1. Click **Airport** on the start screen (or press **A**).
2. Pick a sector with **↑/↓** and **ENTER**, or type a code or name (for example `KSBP`, `FRESNO`, `DENVER`).
3. Pick a search result and press **ENTER**. The program builds a 35-40 NM sector around it with its nearby airports, runways and VORs, and saves it so it appears in the list next time.

Airport, runway and VOR positions come from OurAirports (public domain, sourced from FAA data). Exit fixes are generated automatically. For real fixes, airways and procedures, use **Settings → Maps & FAA data** afterwards (FAA CIFP).

### Classic vs Relaxed rules
- **CLASSIC** (default): a fixed number of aircraft over a set time. Arrivals are handed to the **tower** with `APP` near the final approach fix (the `+` on each funnel): within 200 ft of its altitude and 30° of the runway heading, or it's a missed approach. Departures wait for **release** (ENTER or `REL`). Exits are handed to **Center** within 5 NM of the exit fix at the requested altitude and speed. The session ends when all traffic is handled.
- **RELAXED**: the v1.1 rules. Endless or timed shift, `APP` then `HO`, smaller penalties.

### Settings (S)
| Tab | What's there |
|---|---|
| Traffic & live data | traffic choice, SDR connection (SBS or dump1090 web), SDR computer address and ports, Flightradar24 token, fill quiet gaps with simulated aircraft, real-position marker |
| Gameplay | rules, difficulty, aircraft per session and over how long, shift length, pilots (perfect · average · lousy), emergencies, radar equipment, how-to guide at start |
| Weather | weather choice, real rain radar on/off, simulated wind direction and speed |
| Display | window size, start full screen, map detail, chart backdrop at start |
| Sound & voice | sound effects, spoken pilot readbacks |
| Maps & FAA data | chart override, download the chart, download real FAA fixes and procedures |
| About | version and data sources |

Changes are saved as you make them.

### Lessons and demo (L, P)
Six short lessons on the Central Coast sector: radar contact, landing, releasing a departure, separation, overflights and requests, and an emergency. Pausing is free in lessons. **F12** goes back to the menu. The demo lets the computer work a shift. It isn't perfect: see if you can beat it.

---

## 4. Live traffic sources

| Source | Needs | Notes |
|---|---|---|
| `sbs` | dump1090 running with `--net` | Uses TCP port 30003. Works with every dump1090 fork. **Recommended.** |
| `dump1090` | dump1090 web server | Tries `/data/aircraft.json`, `/data.json` and the other common paths on port 8080 |
| `live` (default) | internet | adsb.lol first, airplanes.live if adsb.lol is down |
| `airplanes.live` | internet | Free, no key, non-commercial use, limited to 1 request per second. It refused requests from GitHub's cloud servers in our tests (HTTP 403); not yet checked from a home connection. |
| `adsb.lol` | internet | Free, no key |
| `adsb.fi` | internet | Free, no key |
| `fr24` | **paid** Flightradar24 API token | Put the token in `config.json` → `"fr24_token"` |

### Using your SDR (dump1090 on the Dell Latitude)
1. On the Latitude: `cd ~/dump1090 && ./dump1090 --interactive --net`
2. Find its IP address: `hostname -I`
3. In TRACON: **Settings → Traffic & live data**. Set *SDR connection* to **SBS (port 30003)** and *SDR computer address* to the Latitude's IP.
4. Back on the start screen, set **Traffic** to **My SDR (dump1090) - you control them** (or watch only) and start.

If it says `SBS error`:
- Open the firewall port on the Latitude: `sudo ufw allow 30003/tcp`
- Some dump1090 forks only listen on 127.0.0.1. If yours does, add `--net-bind-address 0.0.0.0` (only if your fork supports that option).

With a live source, real traffic you aren't controlling is drawn as amber ◇ "other traffic". It is never scored. Press `F3` (or the rail button) to toggle it.

---

## 5. Commands

Type a command and press ENTER. You can leave out the callsign if an aircraft is selected. You can also shorten a callsign to its number (`123` for `AAL123`).

| Command | Meaning |
|---|---|
| `H270` `L270` `R090` | Fly heading / turn left / turn right |
| `A50` (or `C50`, `D50`) | Altitude 5,000 ft (in hundreds) |
| `S210` | Speed 210 kt |
| `DCT RZS` | Direct to a fix, gate or airport |
| `HOLD GVO` | Hold at a fix |
| `APP` · `APP 30` · `APP SBA 25` | Cleared approach (active runway / runway 30 / another airport) |
| `X` | Expedite climb or descent |
| `GA` | Go around |
| `ILS 30` · `RNAV 30` · `VIS 30` | A specific approach type (FAA data) |
| `DCT HPSTR APP` | Proceed direct to a fix on the approach, cleared approach. The aircraft flies the rest of the published procedure. |
| `RTE` | Resume own navigation on the assigned SID/STAR |
| `DVIA` / `CVIA` | Descend via / climb via the published altitudes |
| `DB1`-`DB9` | Move the data block (keypad layout 7 8 9 / 4 5 6 / 1 2 3). `DB5` = automatic |
| `HO` | Hand off (to tower or center) |
| `ACC` | Accept a handoff. You can also click **Accept** on its strip, press ENTER on a blue (ringed) target, or right-click it. |

You can put several commands on one line: `AAL123 ACC H250 D60 S210`

### Screen size, laptops and 2-in-1s (new in v1.5)
- The window opens at the biggest size that fits your screen (**Settings → Display → Window size → Fit my screen**). It never opens bigger than the screen, whatever Windows display scaling you use.
- **Windows display scaling** (Settings → Display): *Automatic* draws at your screen's real resolution for sharp text when Windows scaling is 150 % or less, and lets Windows enlarge the game above that. Pick *Let Windows enlarge it* if the text looks too small, or *Sharp* for the crispest picture.
- Turn a 2-in-1 upright (tablet mode) and the strips panel moves under the radar.
- **Touch:** tap works like a click. Two fingers: pinch to zoom, drag to pan.
- **Touch keyboard:** tap the command box with your finger (or the keyboard button at its right end) and Windows' touch keyboard opens. While it's up, what you type also shows at the top of the radar, because the keyboard covers the bottom of the screen.

### Voice commands (new in v1.5)
Hold **V**, say the instruction the way a controller would, then let go. A quick tap of V still types the letter V.

| Say | Becomes |
|---|---|
| "American four one two, turn left heading two seven zero" | `AAL412 L270` |
| "descend and maintain four thousand" | `D40` (the selected aircraft) |
| "climb and maintain one one thousand" / "eleven thousand five hundred" | `C110` / `C115` |
| "reduce speed to one eight zero" · "maintain two one zero knots" | `S180` · `S210` |
| "proceed direct golf victor oscar" · "hold at golf victor oscar" | `DCT GVO` · `HOLD GVO` |
| "cleared I-L-S runway three zero approach" · "cleared visual approach runway two five" | `ILS 30` · `VIS 25` |
| "radar contact" · "contact tower" · "go around" · "expedite" · "resume own navigation" | `ACC` · `HO` · `GA` · `X` · `RTE` |

- **Callsigns:** say the airline name (American, United, Southwest, SkyWest, Alaska, Reach and others), or spell the letters (alpha, bravo...). Then say the number digit by digit or grouped ("thirteen thirty three"). General aviation: "November six one zero juliet sierra".
- **Fixes:** spell them with the phonetic alphabet, or "gate three" for the exit gates.
- The command bar shows what it heard and the command it made ("Reads as"). **Settings → Sound & voice → After you speak** chooses between sending right away and waiting for ENTER.
- The speech recogniser is **Vosk** with its small English model. It runs offline on your PC and only listens for ATC words and the callsigns on your scope, which keeps it quick and accurate. The 40 MB model downloads the first time you hold V (or from **Settings → Sound & voice**).
- **Ubuntu:** the microphone needs PortAudio: `sudo apt install libportaudio2` (the .deb recommends it). **From source:** `pip install vosk sounddevice`.

**Mouse:** drag a data block to move it (handy in heavy traffic) · left-click selects · right-click accepts a handoff · `CTRL`+click vectors toward that point · `SHIFT`+click a fix sends the aircraft direct to it · wheel zooms · right-drag pans.

**Keys:** `TAB` next aircraft · `F1` help · `F3` live traffic · `F4` map detail (airways, airspace, fixes) · `F9` chart backdrop · `F10` put all data blocks back to automatic · `F5` pause · `F6`/`F7` time ×1-×8 · `F8` sound · `F11` fullscreen.

---

## 6. How to land an arrival

**With FAA data (published procedures):**
1. Accept the handoff. The strip shows its STAR, e.g. `KRATR3.BUWZO`.
2. Type `DVIA` so it descends via the STAR's published altitudes. Click it to see each fix and its altitude limit drawn on the scope.
3. Near the end of the STAR, type something like `D40 DCT HPSTR APP`. It flies the published approach from HPSTR and captures the localizer.
4. Type `HO` once it shows `LOC`.

**By vectors (always works):**
1. Accept the handoff (blue target with rings; **Accept** on its strip).
2. Descend it below the glideslope. Roughly 300 ft per NM from the runway, plus field elevation: at 10 NM out, about 3,000 ft.
3. Vector it to cross the dashed extended centerline at 30° or less, 8-15 NM out.
4. Type `APP`. It captures the localizer by itself (`LOC` shows in its data block).
5. Type `HO` to hand it to tower, then watch it land.

If it is more than 600 ft high or not lined up inside 3 NM, it goes around.

## 7. Scoring

### Classic rules (from the TRACON II manual)
| Event | Points |
|---|---|
| Arrival handed to the tower and landed | +800 |
| Departure handed to Center correctly | +600 |
| Overflight handed to Center correctly | +500 |
| Bigger or military aircraft | +100 per step up the type list |
| Each command you give | -10 |
| Each minute an aircraft waits (handoff not accepted, departure not released) | -20 |
| Pilot request granted / emergency landed | +30 / +500 |
| Wrong speed / wrong altitude at handoff | -100 / -250 |
| Center handoff error (late, missing, wrong place) | -500 |
| Missed approach | -250 |
| Arrival lost (leaves the airspace) | -1,500 |
| Separation lost | -1,000 every radar sweep |
| Near miss (under 1 NM and 1,000 ft) | -5,000 |
| Pause (F5 twice) | -10,000 |

A midair collision ends the session and the score isn't recorded. Fall below minus 10,000 (or minus the session's best possible score, if bigger) and you are relieved of duty. Your rating is your **efficiency**: your score divided by the best score possible for that traffic. TRAINEE → DEVELOPMENTAL (25%) → CERTIFIED CONTROLLER (45%) → FULL PERFORMANCE LEVEL (65%) → SUPERVISOR (80%) → SEASONED VETERAN (92%).

### Relaxed rules
Arrival +100, departure +100, overflight +50, smaller penalties, no command or pause cost. Below -1,000 you are relieved of duty. Ratings end at TRACON MANAGER.

Lessons and the demo are never saved. High scores are saved to `~/.tracon2026/scores.json`.

---

## 8. Customising
- **`config.json`** is created the first time you start from the menu. `config.example.json` lists every option.
- **New airspace:** easiest is menu key **A** (type any US airport). By hand: copy `airspaces/central_coast.json`, edit the airports, runways, VORs and gates, then set `"airspace"` in config.json (or use `--airspace`).
- **Real weather:** METAR winds from aviationweather.gov choose each airport's active runway. If it can't reach the site, it uses `fallback_wind`.
- **Voice readbacks:** `pip install pyttsx3`, then set `"voice": true`. On Ubuntu it also needs `sudo apt install espeak-ng`.
- **Command line:** `python main.py --no-menu --mode live-watch --source sbs --host 192.168.1.50`
- **Build an airport from the command line:** `python main.py --airport KSBP`
- **Self-test without graphics:** `python main.py --test 1800` (the computer controller plays for 30 simulated minutes)
- **Full test suite:** `python tests/run_all.py`
- **Ubuntu .deb on your own machine:** `pip install pyinstaller`, then `python3 -m PyInstaller packaging/tracon.spec --noconfirm` and `bash packaging/linux/build_deb.sh`

## 9. Building the installers

### Automatic (GitHub)
GitHub builds both installers for you (`.github/workflows/build.yml`):
- **Every push:** runs the tests, then builds the Windows installer and the Ubuntu `.deb`. Open the run on the repo's **Actions** tab; the files are under **Artifacts** at the bottom.
- **Every release:** create a release with a new tag (for example `v1.3.1`) and GitHub attaches `TRACON2026-Setup-<version>.exe` and `tracon2026_<version>-1_amd64.deb` to it after about 10 minutes.

The version in `tracon/__init__.py` decides the file names, so bump it before tagging.

### On your own PC (Windows)
1. Install **Python 3.10+** from python.org (tick "Add python.exe to PATH").
2. Install **Inno Setup** (free) from https://jrsoftware.org/isdl.php. Version 6 or 7 both work.
3. Double-click `build_windows_installer.bat` in the TRACON folder.
4. Wait a few minutes. When it finishes, it opens the `Output` folder with `TRACON2026-Setup-<version>.exe`.

The script makes its own build environment (`.venv-build`), runs the self-test, packages the game with PyInstaller (`packaging/tracon.spec`) and wraps it with Inno Setup (`packaging/installer.iss`). The chart add-on (rasterio) and voice (pyttsx3) are included, which makes the installed program fairly large.

## 10. Known limits
- **Built-in airspace:** airport, runway-end and VORTAC positions come from OurAirports (sourced from FAA data). The gate names (PASOS, KERNN and so on) are made up, and the coastline is a rough sketch. Press **U** for the real FAA version.
- **FAA airspace:** procedures are simplified to fix-to-fix legs with their altitude and speed limits. Arcs, holds-in-lieu and missed approaches are not flown.
- The chart backdrop is cut to each sectional's map body using the corner coordinates in the FAA chart specification, pulled in by about 0.6 NM so the border line never shows. Where no sectional covers an area (open ocean), the scope stays dark even with "Join the next charts".
- The Windows touch keyboard is opened through Windows' own (undocumented but widely used) touch-keyboard interface. If it doesn't appear, tap the keyboard icon on the taskbar.
- Wind is one simple wind for the whole sector (1.5x stronger aloft). Terrain is not modelled.
- Real radar is drawn for you to see; pilots only ask to deviate around the simulated storm cells ("Real weather + extra storms" or "Stormy"), not around real radar echoes yet.
- The Commands pop-out window uses pygame-ce's second-window support. It was tested on a virtual display; if your desktop has trouble with it, use the Commands tab.
- Built airport sectors and the six original-style sectors use generated exit fixes and a generated final approach fix (5 NM, about 300 ft per mile). The FAA update (U) replaces them with the published ones.
- The demo's computer controller is good but not perfect, especially in busy or stormy sessions.
- The Windows installer is unsigned, so SmartScreen warns the first time it runs.
- Live-seed only knows where each real aircraft is and how it is moving, not its filed flight plan. It guesses arrival, departure or overflight from altitude, climb or descent, and track.
- The free feeds have no uptime guarantee and limit how often you can ask for data.
- Voice commands understand standard phraseology, not free conversation. Fix names spoken as words (like "PASOS") only work if they're in the recogniser's English vocabulary; spelling them always works. Accuracy depends on your microphone and accent.
