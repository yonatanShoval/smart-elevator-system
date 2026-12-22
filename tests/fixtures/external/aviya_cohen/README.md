# External fixtures – Aviya Cohen

Data files made by another group, used to check that our readers and our allocator
work with files we did not create (interoperability).
Only data files were copied, not code. The files are unchanged.

| | |
|---|---|
| Author | Aviya Cohen |
| Source | https://github.com/aviya1221/ASG_3OOP_Algortihms, folder `Aviya_Cohen` |
| Commit | `3207d4b57908acccef252500ac91c398e81bb116` |
| Copied on | 2026-12-22 |

## Files

The paths are the same as in the source folder.

| File | Kind |
|---|---|
| `config/simulation.json` | Configuration, 4 elevators |
| `config/example-small.json` | Configuration, 2 elevators |
| `data/requests/run.csv` | `requests.csv`, 627 requests |
| `data/requests/example-small.csv` | `requests.csv`, 3 requests |
| `results/run.output.csv` | `output.csv` for `run.csv` |
| `results/example-small.output.csv` | `output.csv` for `example-small.csv` |

## Runs

Which configuration each requests file was made for.
`tests/test_external_fixtures.py` reads this table; every requests file must appear in it.

| Requests | Configuration |
|---|---|
| `data/requests/run.csv` | `config/simulation.json` |
| `data/requests/example-small.csv` | `config/example-small.json` |

An output file belongs to the requests file with the same name: `X.csv` and `X.output.csv`.
