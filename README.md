# smart-elevator-system
Smart elevator allocation system - Intro to Software Engineering, Ex3

## Setup

Tested with Python 3.14 on Windows. From the project folder:

```powershell
python -m pip install -r requirements.txt
```

## Run the tests

```powershell
python -m pytest tests -q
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
