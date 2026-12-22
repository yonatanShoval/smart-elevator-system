# smart-elevator-system
Smart elevator allocation system - Intro to Software Engineering, Ex3

## Setup

Tested with Python 3.14 on Windows. From the project folder:

```powershell
python -m pip install -r requirements.txt
```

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

To see the 10 slowest tests, add `--durations=10`.

Code coverage (report only, no failing threshold; the tests also run without `pytest-cov`).
Measured on 2026-12-22: 402 tests, 97% of statements in `src/` (3078 of 3162).

```powershell
python -m pytest tests -q --runslow --cov=src --cov-report=term-missing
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

Works on output files of other groups too:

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

## Assets and licenses

People in the GUI are from [Kenney](https://www.kenney.nl) "Toon Characters 1", license CC0
(`assets/kenney_toon_characters_1/License.txt`). Only the sprites in use are in the repository:
4 characters (Female adventurer, Female person, Male adventurer, Male person), poses `idle` and `walk0`..`walk7`.
The building and the elevators are drawn by the program.
