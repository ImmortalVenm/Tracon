# TRACON 2026  (v1.3.1)

An approach-control radar game in the spirit of **TRACON (Wesson International, 1988)**, rebuilt for Windows 10/11 and Ubuntu, with optional real aircraft from your own SDR (dump1090) or free online ADS-B feeds.

Work the **Central Coast TRACON** (Santa Maria, San Luis Obispo, Santa Barbara, Lompoc, Vandenberg, Paso Robles), one of the original game's six sectors (Los Angeles, San Francisco, Chicago, Miami, Boston, Seattle), or **any US airport you type in**. Accept handoffs, line arrivals up for the tower, release and climb departures out through the exit fixes, and keep everyone 3 NM / 1,000 ft apart.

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

In the menu, press **ENTER** to start a shift.

---

## 2. Use real FAA data (new in v1.1). Do this once per month.
1. In the menu, press **U**.
2. The game downloads the current FAA **CIFP** file (free). It reads it, then saves `airspaces/central_coast_tracon_faa.json` and switches to that airspace.
3. You now have:
   - real fixes and airways
   - Class C/D airspace outlines
   - aircraft that fly published **STARs** (arrivals) and **SIDs** (departures)
   - real **ILS / RNAV approaches**

The FAA reissues the CIFP every 28 days. Press **U** again when a new one comes out.

If the download fails:
1. Get `CIFP_YYMMDD.zip` yourself from the FAA CIFP page.
2. Run `python main.py --faa-update --cifp CIFP_YYMMDD.zip`

Other area: `python main.py --faa-update --center 33.94 -118.40 --radius 50 --name "SOCAL"`

Press **A** in the menu to switch between airspaces.

### Chart backdrop (optional)
1. In the menu, press **V** to pick the FAA sectional that covers your area (Los Angeles by default).
2. Press **C**. The game installs the one-time chart add-on (`rasterio`), downloads the sectional from the FAA, and fits it exactly under the scope.
3. In game, press **F9** to turn the chart on or off.

SkyVector and FltPlan.com show these same FAA charts. TRACON 2026 takes them straight from the FAA, because SkyVector's terms only allow attributed screenshots and FltPlan.com needs an account.

---

## 3. Game modes

| Key | Mode | What happens |
|---|---|---|
| 1 | **CLASSIC** | Generated traffic, like the 1988 original |
| 2 | **LIVE-SEED** | Real aircraft entering the area come to you as handoffs. Once you accept one, you control it. If live traffic is quiet, generated traffic fills in. |
| 3 | **LIVE-WATCH** | Real traffic on the scope, display only. Separation alerts are shown, nothing is scored. |

Other menu keys: `A` airport · `M` mode · `R` rules · `E` setup · `L` lessons · `P` demo · `←/→` level 1-5 · `↑/↓` shift length (Relaxed rules) · `S` traffic source · `H` SDR host · `T` FR24 token. Every row in the menu can also be clicked.

### Choosing an airport (A)
1. Press **A** in the menu.
2. Pick a sector with **↑/↓** and **ENTER**, or type a code or name (for example `KSBP`, `FRESNO`, `DENVER`).
3. Pick a search result and press **ENTER**. The program builds a 35-40 NM sector around it with its nearby airports, runways and VORs, and saves it so it appears in the list next time.

Airport, runway and VOR positions come from OurAirports (public domain, sourced from FAA data). Exit fixes are generated automatically. For real fixes, airways and procedures, press **U** afterwards (FAA CIFP).

### Classic vs Relaxed rules (R)
- **CLASSIC** (default): a fixed number of aircraft over a set time. Arrivals are handed to the **tower** with `APP` near the final approach fix (the `+` on each funnel): within 200 ft of its altitude and 30° of the runway heading, or it's a missed approach. Departures wait for **release** (ENTER or `REL`). Exits are handed to **Center** within 5 NM of the exit fix at the requested altitude and speed. The session ends when all traffic is handled.
- **RELAXED**: the v1.1 rules. Endless or timed shift, `APP` then `HO`, smaller penalties.

### Setup (E)
| Option | Choices |
|---|---|
| Aircraft / minutes | how many, and the time they arrive over (Classic) |
| Weather | clear · minimums (missed approaches) · turbulent · stormy (moving storm cells; Center can be too busy) |
| Pilots | perfect · average · lousy (missed calls, wrong readbacks, drifting) |
| Emergencies | none · maybe · nightmare (fuel, engine, fire, closed airports) |
| Equipment | perfect · unreliable (data blocks drop out) · off (blobs only) |
| Wind | real METAR, or a direction and speed you choose |

### Lessons and demo (L, P)
Six short lessons on the Central Coast sector: radar contact, landing, releasing a departure, separation, overflights and requests, and an emergency. Pausing is free in lessons. **F12** goes back to the menu. The demo lets the computer work a shift. It isn't perfect: see if you can beat it.

---

## 4. Live traffic sources

| Source | Needs | Notes |
|---|---|---|
| `sbs` | dump1090 running with `--net` | Uses TCP port 30003. Works with every dump1090 fork. **Recommended.** |
| `dump1090` | dump1090 web server | Tries `/data/aircraft.json`, `/data.json` and the other common paths on port 8080 |
| `airplanes.live` | internet | Free, no key, non-commercial use, limited to 1 request per second |
| `adsb.lol` | internet | Free, no key |
| `adsb.fi` | internet | Free, no key |
| `fr24` | **paid** Flightradar24 API token | Put the token in `config.json` → `"fr24_token"` |

### Using your SDR (dump1090 on the Dell Latitude)
1. On the Latitude: `cd ~/dump1090 && ./dump1090 --interactive --net`
2. Find its IP address: `hostname -I`
3. In TRACON's menu, press `S` until it shows `sbs`, press `H`, type the Latitude's IP, then press ENTER.
4. Choose mode 2 or 3 and start.

If it says `SBS error`:
- Open the firewall port on the Latitude: `sudo ufw allow 30003/tcp`
- Some dump1090 forks only listen on 127.0.0.1. If yours does, add `--net-bind-address 0.0.0.0` (only if your fork supports that option).

Even in CLASSIC mode, real traffic is drawn as amber ◇ "other traffic" whenever a source is set. It is never scored. Press `F3` to toggle it.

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
- The chart backdrop uses only the main body of one sectional. The legend margins are not trimmed.
- Wind is one simple wind for the whole sector (1.5x stronger aloft). Terrain is not modelled.
- Built airport sectors and the six original-style sectors use generated exit fixes and a generated final approach fix (5 NM, about 300 ft per mile). The FAA update (U) replaces them with the published ones.
- The demo's computer controller is good but not perfect, especially in busy or stormy sessions.
- The Windows installer is unsigned, so SmartScreen warns the first time it runs.
- Live-seed only knows where each real aircraft is and how it is moving, not its filed flight plan. It guesses arrival, departure or overflight from altitude, climb or descent, and track.
- The free feeds have no uptime guarantee and limit how often you can ask for data.
