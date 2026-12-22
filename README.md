# smart-elevator-system
Smart elevator allocation system - Intro to Software Engineering, Ex3

## Setup

Tested with Python 3.14 on Windows. From the project folder:

```powershell
python -m pip install -r requirements.txt
```

## Run the tests

Fast tests only (tests that run a full simulation are marked `slow` and skipped):

```powershell
python -m pytest tests -q
```

All tests, including the slow ones. Run this before every commit:

```powershell
python -m pytest tests -q --runslow
```

To see the 10 slowest tests, add `--durations=10`.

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

## Metrics of any output file

Works on output files of other groups too:

```powershell
python -m src.simulator metrics tests/fixtures/external/aviya_cohen/results/run.output.csv
```
