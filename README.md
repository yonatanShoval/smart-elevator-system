# smart-elevator-system
Smart elevator allocation system - Intro to Software Engineering, Ex3

## Setup

Requires Python 3.11 or newer (check with `python --version`) and Git. Tested with Python 3.14 on Windows.

In PowerShell, from any folder:

```powershell
git clone https://github.com/yonatanShoval/smart-elevator-system.git
cd smart-elevator-system
python -m venv .venv
.\.venv\Scripts\Activate.ps1
python -m pip install -r requirements.txt
```

If PowerShell refuses to run `Activate.ps1` ("running scripts is disabled"), allow it for this window only,
and activate again:

```powershell
Set-ExecutionPolicy -Scope Process -ExecutionPolicy Bypass
```

Run every command below from the project folder, with the virtual environment active.

## Testing

The testing strategy (test levels, edge cases mapped to tests, regression tests,
the ESP32 hardware-in-the-loop plan, and what is not tested) is in
[docs/testing_strategy.md](docs/testing_strategy.md).

Fast tests only (tests that run a full simulation are marked `slow` and skipped):

```powershell
python -m pytest tests -q
```

All tests, including the slow ones. Run this before every commit:

```powershell
python -m pytest tests -q --runslow
```

All tests should pass. The tests that need a real ESP32 are skipped without a board;
`--esp32-host` runs them (see "Allocator on the ESP32").

To see the 10 slowest tests, add `--durations=10`.

Code coverage (report only, no failing threshold; the tests also run without `pytest-cov`).
Measured on 2026-12-23: 97% of statements in `src/` and `esp32/` (3568 of 3692).

```powershell
python -m pytest tests -q --runslow --cov=src --cov=esp32 --cov-report=term-missing
```

## Generate requests

```powershell
python -m src.generator
```

This writes `data/requests.csv` from `config/example.config.json`: 600 seconds,
6 arrivals per minute on average, normal traffic. The same configuration always
gives the same file, because all randomness comes from the configuration's `seed`.

| Option | Default | Meaning |
|---|---|---|
| `--config` | `config/example.config.json` | Building configuration |
| `--duration` | `600` | Length of the run, in seconds |
| `--rate` | `6` | Average arrivals per minute |
| `--profile` | `normal` | `normal`, `up_peak` or `down_peak` |
| `--out` | `data/requests.csv` | Output file; overwritten if it exists |

Example, morning peak:

```powershell
python -m src.generator --profile up_peak --out data/requests_up_peak.csv
```

The file format is defined in `docs/CONTRACT.md`, section 11.

## Run the simulation

```powershell
python -m src.simulator run --allocator etd --requests data/requests.csv --out data/output.csv
```

This writes `output.csv` (format: `docs/CONTRACT.md`, section 12) and prints the metrics:
waiting, travel and total time (mean, p50, p90, p95, max), the objective `J`,
full-car events, and the computation time of each allocation (mean and max, in milliseconds).

| Allocator | Method |
|---|---|
| `etd` | ETD with best insertion (`docs/allocation_method.md`) |
| `fcfs` | First come, first served: one passenger at a time, in request order |
| `scan` | One-way sweep, in its LOOK version (reverses at the last stop, not at the end of the building) |
| `remote` | ETD on the ESP32 (or the fake ESP), over TCP; needs `--host` (see "Allocator on the ESP32") |

## Output format

`output.csv` has the columns of `requests.csv` plus `elevator_id`, `event` and `floor`.
Each request has an `ASSIGN` row (the allocation), a `PICKUP` row and a `DROPOFF` row;
the rows with the same elevator, floor and time form one stop.

```csv
request_id,time_s,src,dst,elevator_id,event,floor
R3,38.78,0,1,E1,ASSIGN,0
R3,78.30,0,1,E1,PICKUP,0
R3,88.36,0,1,E1,DROPOFF,1
```

How this meets Task 10, the writing and reading rules, the known limitation (a parking stop has no row)
and the tests: [`docs/output_format.md`](docs/output_format.md).

## Compare the allocators

On one requests file:

```powershell
python -m src.simulator compare --requests data/requests_up_peak.csv
```

On several generated files, so the result does not depend on the luck of one file.
Seeds 42 to 46 (the configuration's seed and up), each with its own requests file:

```powershell
python -m src.simulator compare --seeds 5 --profile up_peak
```

The table shows the mean over the seeds, and how many runs each allocator won (lowest mean total time).
Files go to `data/compare/` (`--out-dir`), including the table as `comparison.md`.

## Idle parking at the lobby

With `--parking on` (`run` and `compare`; default `off`), an idle elevator drives to the lobby to park
when most requests of the last 10 minutes start there (up-peak traffic).
It is a simulator policy: the same for every allocator, and `output.csv` keeps its format.
Details: `docs/low_level_design.md` §7.8.

```powershell
python -m src.simulator compare --seeds 5 --profile up_peak --parking on --out-dir data/compare_parking
```

## Metrics of any output file

Works on output files of other groups too. The files in `tests/fixtures/external/` come from the
[shared class repository](https://github.com/aviya1221/ASG_3OOP_Algortihms) that the assignment's Q&A points to:

```powershell
python -m src.simulator metrics tests/fixtures/external/aviya_cohen/results/run.output.csv
```

## GUI

The GUI uses [pygame-ce](https://pyga.me/) (installed by `requirements.txt`).
It is optional: the simulator, the allocators and all non-GUI tests run without it.
If plain `pygame` is installed and conflicts with it:

```powershell
python -m pip uninstall pygame
python -m pip install pygame-ce
```

Race: ETD, SCAN and FCFS side by side, with the same configuration, requests and seed, on one clock.

```powershell
python -m src.gui --mode race --config config/example.config.json --requests data/requests.csv
```

Demo building, for presentations: 10 floors (0..9), 2 small elevators, E2 with an express zone (1..4).

```powershell
python -m src.gui --mode race --demo
```

The demo is for visualization only. All metrics, comparisons and conclusions use
`config/example.config.json`. Its requests file was made with our generator:

```powershell
python -m src.generator --config config/demo.config.json --duration 300 --rate 8 --out data/requests_demo.csv
```

One allocator, bigger view:

```powershell
python -m src.gui --mode single --allocator etd --config config/example.config.json --requests data/requests.csv
```

With the allocator on the ESP32 or on the fake ESP (`127.0.0.1`; see "Allocator on the ESP32"),
single mode only. The board decides every request first, then the window opens; the panel is titled "ETD on ESP32":

```powershell
python -m src.gui --mode single --allocator remote --host 127.0.0.1 --port 5050 --demo
```

To see parking, run a live mode (race or single) on an up-peak file with `--parking on`.
A parking move has no `output.csv` row, so replay mode cannot show it.
The car drives to the lobby with no one inside and waits there with its doors closed:

```powershell
python -m src.gui --mode race --config config/example.config.json --requests data/requests_up_peak.csv --parking on
```

Replay of any `output.csv`, also another group's:

```powershell
python -m src.gui --mode replay --config tests/fixtures/external/aviya_cohen/config/simulation.json --requests tests/fixtures/external/aviya_cohen/data/requests/run.csv --output tests/fixtures/external/aviya_cohen/results/run.output.csv
```

The window fits the screen (90% of its width and height, after the taskbar);
`--width` and `--height` override it. The bottom bar has clickable buttons:
Pause/Play, Slower, Faster, Step (when paused) and Restart, and the current speed.
Starting speed: x1 with `--demo`, x4 otherwise (`--speed` overrides).

| Key | Action |
|---|---|
| Space | Pause / resume |
| Right | One simulator event forward (when paused), also between events at one instant |
| `+` / `-` | Speed x0.1, x0.25, x0.5, x1, x2, x4, x8, x16 |
| R | Restart |
| L | Dashed line from each waiting passenger to its assigned elevator |
| Z / X, or Ctrl + mouse wheel | Zoom in / out (taller floors); in race mode all buildings together |
| Mouse wheel | Scroll up and down; Shift + wheel scrolls sideways (many elevators) |
| F | Follow the busiest region (on / off; scrolling by hand turns it off) |
| Esc | Quit; prints the average FPS |

What is drawn comes from the model, not from decoration: car positions from the motion model
(`ElevatorSpec.motion_at`), door times from `door_open_s` and `door_close_s`, persons in the car from the
`PICKUP` and `DROPOFF` rows, and the keypad from the `ASSIGN` row. Details: `docs/low_level_design.md` §8.
The final summary shows the same metrics as `python -m src.simulator run` (with re-request links);
a replay shows those of `python -m src.simulator metrics`.
A replay made with a different motion model shows a warning with the number of timing conflicts.

Demo building (`--demo`), window 1229x648 (a 1366x768 laptop screen):

| Race start | Mid-race, assignment lines on | Final summary |
|---|---|---|
| ![Demo race start](docs/images/demo_race_start.png) | ![Demo mid-race](docs/images/demo_race_mid.png) | ![Demo final summary](docs/images/demo_race_final.png) |

Example building (`config/example.config.json`, `data/requests.csv`), and the 4-elevator
configuration of another group (`tests/fixtures/external/aviya_cohen/config/simulation.json`):

| Example building, t = 200 s | External configuration, t = 600 s |
|---|---|
| ![Example building race](docs/images/example_race.png) | ![External configuration race](docs/images/external_race.png) |

On `data/requests.csv` alone, SCAN wins on mean total time (58.88 s against ETD's 61.75 s),
so the crown ends on SCAN in that race. One file is not enough to compare;
over 5 generated files (seeds 42 to 46, normal profile, 600 s, 6 arrivals per minute):

```powershell
python -m src.simulator compare --seeds 5
```

| Allocator | Wait mean (s) | Wait p95 (s) | Total mean (s) | Total p95 (s) | Total max (s) | Wins |
|---|---|---|---|---|---|---|
| ETD | 49.95 | 158.51 | 73.21 | 189.48 | 243.78 | 4 |
| SCAN (LOOK) | 51.35 | 152.34 | 78.72 | 183.26 | 228.19 | 1 |
| FCFS | 207.63 | 465.33 | 225.00 | 477.45 | 500.12 | 0 |

Values are means over the 5 runs; Wins counts the runs with the lowest mean total time.
ETD has the lowest mean total time (the objective), and SCAN has a lower p95 and maximum.

Measured: about 60 FPS on average in race mode (Windows 10, Python 3.14, pygame-ce 2.5.8).

## Allocator on the ESP32 (Task 11)

The ETD allocator runs on an ESP32-S3 under MicroPython, with the same `src/models` and `src/algorithm` code.
The PC simulator connects to it over WiFi (TCP) through `RemoteAllocator`, a Proxy with the same `Allocator`
interface, so the simulator does not know whether the allocator is local or remote.
Only contract messages cross the link (configuration once, then `Request`, `ElevatorState`, `Response`),
one JSON object per line. Design: `docs/low_level_design.md` §4–§5.

```
PC: Simulator -> RemoteAllocator -> WifiTransport ==TCP==> ESP32: server.py -> ETDAllocator
```

### Full pipeline without a board (fake ESP)

The fake ESP runs the board's own `esp32/server.py` under CPython on the PC; only the WiFi step is skipped.
Two terminals, both in the project folder.

Terminal 1, the fake ESP (Ctrl+C stops it):

```powershell
python esp32/fake_esp.py
```

Terminal 2, the simulation with the remote allocator, and the same run with the local allocator:

```powershell
python -m src.simulator run --allocator remote --host 127.0.0.1 --port 5050 --out data/output_remote.csv
python -m src.simulator run --allocator etd --out data/output_etd.csv
(Get-FileHash data\output_remote.csv).Hash -eq (Get-FileHash data\output_etd.csv).Hash
```

Expected: the same metrics table for `remote` and `etd`, and then `True` (byte-identical files).
The remote run also prints the round trip measured on the PC:

```
Round trip to 127.0.0.1:5050 (send Request -> receive Response, on the PC): count 58, mean 0.940 ms, p95 2.303 ms, max 3.598 ms
```

Terminal 1 prints the allocation time measured on the "board" (`time.ticks_us`) when the run ends:

```
ALLOC SUMMARY count=58 mean_ms=0.676 p95_ms=1.684 max_ms=2.472
```

The same check as tests (the fake ESP is started by the test itself):

```powershell
python -m pytest tests/test_hil.py -q --runslow
```

| Option of `run --allocator remote` | Default | Meaning |
|---|---|---|
| `--host` | none, required | The IP the ESP printed after `WIFI OK`; `127.0.0.1` for the fake ESP |
| `--port` | `5050` | TCP port |
| `--timeout` | `5` | Seconds to wait for the connection and for each `Response` |

Every failure stops the run with a clear error and exit code 1, and no `output.csv` is written:
no connection, a lost connection, a timeout, or an invalid `Response`. There is no fallback to the local allocator.

### Results on the real board

Measured on 2026-12-22 on a Waveshare ESP32-S3-Zero over an iPhone hotspot. Full results, raw log lines and photos:
[docs/esp32_results.md](docs/esp32_results.md).

| Run | Requests | Equal `ASSIGN` rows | Board time mean / max (ms) | Round trip mean (ms) |
|---|---|---|---|---|
| `data/requests.csv` | 58 | 100%, `output.csv` byte-identical | 115.398 / 374.102 | 138.260 |
| `data/requests_up_peak.csv` (parking on) | 58 | 100% | 98.640 / 308.888 | 133.069 |
| `data/requests_down_peak.csv` | 58 | 100% | 75.991 / 269.491 | 104.530 |
| Stress (double rate, 4 persons per car) | 53 | 100%, `output.csv` byte-identical | 1367.510 / 4256.782 | 1390.296 |
| GUI, demo building | 35 | Same metrics as local ETD | – | 147.664 |

The board is about 200 times slower than the PC, and the network adds about 20–35 ms.
On normal load a decision takes under 0.4 s; under stress up to 4.3 s, because the cost of ETD grows with the
number of planned stops (details and possible optimizations: `docs/esp32_results.md` §7).
The board has 32-bit floats and the PC 64-bit; no decision differed in these runs (`docs/low_level_design.md` §5.3).

### Network

Most ESP32 chips have only a 2.4 GHz radio, and the PC must be able to reach the board.
Campus and guest networks usually do not work (5 GHz, a login page, or client isolation).
Use a phone hotspot and join both the PC and the board to it:

- iPhone: Settings > Personal Hotspot, turn on "Maximize Compatibility" (2.4 GHz). Keep that screen open while the board connects.
- The default iPhone name contains a curly apostrophe (`’`). Rename the phone to plain letters (Settings > General > About > Name), so `WIFI_SSID` is easy to type exactly.
- On an iPhone hotspot the addresses are usually `172.20.10.x`.

### Running on your own ESP32

Any ESP32-family board with WiFi that MicroPython supports should work: ESP32, ESP32-S2, ESP32-S3, ESP32-C3, ESP32-C6.
Not suitable: ESP32-H2 (no WiFi). Only the board below was tested.

| Tested on | Value |
|---|---|
| Board | Waveshare ESP32-S3-Zero: 4 MB flash, 2 MB PSRAM, native USB |
| Firmware | MicroPython v1.29.0, `ESP32_GENERIC_S3`, standard variant |
| Ports on Windows | `COM3` in bootloader mode, `COM4` when MicroPython runs |

**Memory.** The firmware and the allocator take 26,640 bytes of heap after import
(measured with `deploy.py --check`, example configuration with 2 elevators).
The plans of a run and the import itself need more on top of that. Recommended: at least 100 KB of free heap after boot
(step 5 prints it as `free`). Boards without PSRAM were not tested.

**Speed.** On our board one decision took up to 0.4 s on normal load and up to 4.3 s under stress.
A slower board, or a heavier load, may need a longer `--timeout` (we used 120 s for the stress run).

1. **Install the tools** (once):

   ```powershell
   python -m pip install esptool mpremote
   ```

2. **Download the firmware** from the official site only: https://micropython.org/download/ .
   Find your board (search for its name), or the generic page of its chip, for example
   https://micropython.org/download/ESP32_GENERIC_S3/ . Under Releases, download the `.bin` file of the latest release
   (not `.uf2`, not a preview build). If the page lists variants (for example for PSRAM or flash size),
   take the one that matches your board; the standard variant worked on ours.

3. **Bootloader mode and the port.** Hold BOOT (on some boards `IO0` or `B`), press and release RST
   (`EN` or `RESET`), then release BOOT. Boards with a USB-UART chip (CP210x, CH340) usually do this by themselves
   when `esptool` starts, and may need the chip's driver. Find the port in Device Manager > Ports (COM & LPT),
   or with `python -m mpremote devs`.
   On boards with native USB (S2, S3, C3, C6) **the COM port changes** between bootloader mode and normal mode
   (ours: `COM3`, then `COM4`); check it again after step 4.

4. **Erase and write the firmware.** The address depends on the chip
   (from the installation instructions on the board pages of micropython.org):

   | Chip | `--chip` | Address |
   |---|---|---|
   | ESP32 | `esp32` | `0x1000` |
   | ESP32-S2 | `esp32s2` | `0x1000` |
   | ESP32-S3 | `esp32s3` | `0` |
   | ESP32-C3 | `esp32c3` | `0` |
   | ESP32-C6 | `esp32c6` | `0` |

   ```powershell
   python -m esptool --chip esp32s3 --port COM3 erase-flash
   python -m esptool --chip esp32s3 --port COM3 write-flash 0 ESP32_GENERIC_S3-20260824-v1.29.0.bin
   ```

   Older `esptool` versions spell the commands `erase_flash` and `write_flash`. Then press RST
   (or unplug and plug in again), and check that MicroPython runs, on the port of normal mode:

   ```powershell
   python -m mpremote connect COM4 exec 'import sys; print(sys.implementation)'
   ```

5. **WiFi settings and copying.** Copy the template and fill in the network name and password (see "Network").
   `esp32/secrets.py` is git-ignored and never printed. Then copy everything in one command:

   ```powershell
   copy esp32\secrets.example.py esp32\secrets.py
   python esp32/deploy.py COM4
   ```

   `deploy.py` copies the shared code (`src/models`, `src/algorithm`, without the PC-only `io.py`) and the firmware
   to the board, `main.py` included, so the server starts at every boot. The firmware files go to the root of the
   flash, next to `src/`, because MicroPython has a built-in module named `esp32`. At the end it imports the code
   on the board and prints:

   ```
   CHECK OK platform=micropython version=1.29.0 float=32-bit port=5050
   MEMORY code_and_allocator=26640 bytes, free=2032464 bytes, heap=2062848 bytes
   ```

   `--no-main` leaves out `main.py`; `--check` copies nothing and only prints these two lines.

6. **Reset and read the IP.** Press RST. `main.py` joins the network and starts the server.
   Read its log (Ctrl+] exits; this does not stop the server):

   ```powershell
   python -m mpremote connect COM4 repl
   ```

   Within 10 s it shows `WAITING for the PC on 172.20.10.2:5050`: that is the board's IP.
   To see the whole start, `WIFI OK ssid=... ip=...` included, run it from the PC instead
   (Ctrl+C stops it): `python -m mpremote connect COM4 run esp32/main.py`

7. **Run the simulator and the GUI with the board.** Join the PC to the same network, and use the board's IP:

   ```powershell
   python -m src.simulator run --allocator remote --host 172.20.10.2 --port 5050 --out data/output_esp32.csv
   python -m src.gui --mode single --allocator remote --host 172.20.10.2 --port 5050 --timeout 30 --demo
   python -m pytest tests/test_hil.py -q -s --runslow --esp32-host 172.20.10.2 -k real_esp32
   ```

   The GUI first lets the board decide every request of the run, then opens the window; the panel is titled
   "ETD on ESP32". The board's log shows `ALLOC SUMMARY` (time on the board); the PC prints the round trip;
   the test prints the share of `ASSIGN` rows equal to the PC.

8. **Clean up** before giving the board away: delete the WiFi password from it, check, and erase the flash
   (in bootloader mode, on that port):

   ```powershell
   python -m mpremote connect COM4 rm :secrets.py
   python -m mpremote connect COM4 ls
   python -m esptool --chip esp32s3 --port COM3 erase-flash
   ```

| Message | Meaning |
|---|---|
| `WIFI FAIL ... reason=NO_AP_FOUND` | Network not found: not 2.4 GHz, hotspot off, or `WIFI_SSID` not exact |
| `WIFI FAIL ... reason=WRONG_PASSWORD` (or `HANDSHAKE_TIMEOUT`) | Check `WIFI_PASSWORD` |
| `ERROR secrets.py is missing` / `secrets.py is still the template` | Step 5 |
| `ImportError: no module named 'src...'` | Run step 5 again |
| `mpremote failed` | Wrong port (it changes after flashing), or another program (an open `mpremote`) uses it |
| PC: `cannot connect to <IP>:5050` | Wrong IP, the PC on another network, or a network that isolates devices |
| PC: `no Response ... within 5.0 s` | A slow board or a heavy load: a longer `--timeout` |

## Conclusions (Task 12)

Full results, the value of every seed, limitations and the commands to reproduce them:
[docs/conclusions.md](docs/conclusions.md).

Mean total time (call to arrival) in seconds, over 5 seeds, in the example building:

| Profile | ETD | SCAN (LOOK) | FCFS | ETD won |
|---|---|---|---|---|
| `normal` | 73.21 | 78.72 | 225.00 | 4 of 5 seeds |
| `up_peak` | 64.23 | 75.38 | 261.06 | 5 of 5 seeds |
| `down_peak` | 70.01 | 73.72 | 257.68 | 4 of 5 seeds |

- ETD has the lowest mean total time; SCAN has a lower p95 and maximum on `normal` and `down_peak`.
- Idle parking made ETD 5.3% slower on `up_peak`, so it is off by default.
- The ESP32 made the same decisions as the PC: under 0.4 s each on normal load, up to 4.3 s under heavy load.

## Assets and licenses

People in the GUI are from [Kenney](https://www.kenney.nl) "Toon Characters 1", license CC0
(`assets/kenney_toon_characters_1/License.txt`). Only the sprites in use are in the repository:
4 characters (Female adventurer, Female person, Male adventurer, Male person), poses `idle` and `walk0`..`walk7`.
The building and the elevators are drawn by the program.
