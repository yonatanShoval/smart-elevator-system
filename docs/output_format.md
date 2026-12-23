# Output Format (Task 10)

## 1. The requirement

> "The output of the simulator should be the same format as the time-based request list,
> just with an allocation, and a line for each stop (with elevator ID)."
> (assignment, Task 10)

The simulator writes `output.csv`, defined in `docs/CONTRACT.md` §12. This document shows
how that format meets each part of the requirement, how it is written and read, and how it is tested.

## 2. Requirement → format

Header of `requests.csv` (contract §11) and of `output.csv` (contract §12):

```csv
request_id,time_s,src,dst
request_id,time_s,src,dst,elevator_id,event,floor
```

| Part of the requirement | Where it is in `output.csv` |
|---|---|
| "the same format as the time-based request list" | The first four columns are the columns of `requests.csv`, in the same order, with the same types, encoding (UTF-8), separator (`,`) and decimal point (`.`). The `ASSIGN` row of a request repeats its `requests.csv` row exactly. The same reader code handles both files. |
| "just with an allocation" | The `ASSIGN` row: `elevator_id` is the elevator the allocator chose, `time_s` is the request time, `floor` is `src`. |
| "a line for each stop" | `PICKUP` rows (doors open at `src`, the passenger boards) and `DROPOFF` rows (doors open at `dst`, the passenger leaves). |
| "(with elevator ID)" | `elevator_id` is on every row, `ASSIGN`, `PICKUP` and `DROPOFF`. |

One row per passenger per event, so no cell holds a list.
**One stop = all `PICKUP` and `DROPOFF` rows with the same `elevator_id`, `floor` and `time_s`**
(contract §12), with the one exception below.

| `event` | `time_s` | `floor` |
|---|---|---|
| `ASSIGN` | the request time | `src` |
| `PICKUP` | the moment the doors opened at `src` (exception below) | `src` |
| `DROPOFF` | the moment the doors opened at `dst` | `dst` |

**Exception: a passenger who calls while the doors are already open** (our interpretation of the
contract for this edge case). If a request arrives while an elevator's doors are open at its `src`,
and the request is merged into that stop, the passenger boards at once. Its `PICKUP` `time_s` is the
request time (waiting time 0), not the earlier moment the doors opened. This is the only reading that
keeps `ASSIGN ≤ PICKUP`, which the contract's metrics need and `check_output_rows` enforces.
Such a row belongs to the same stop as the rows written when the doors opened, even though its
`time_s` differs: a stop is identified by the interval between the simulator's `DOORS_OPENED` and
`DOORS_CLOSED` events of that elevator at that floor. The tests check stops this way (§9, check (c)).

Every metric comes from the file alone: waiting time `PICKUP − ASSIGN`, travel time `DROPOFF − PICKUP`,
total time `DROPOFF − ASSIGN` (`python -m src.simulator metrics <file>`).

## 3. A real example

From `python -m src.simulator run` (default: `data/requests.csv`, ETD, seed 42, parking off).
Two rows of `data/requests.csv`:

```csv
request_id,time_s,src,dst
R3,38.78,0,1
R8,76.80,0,3
```

Their rows in `data/output.csv` (the file is in time order; the rows of these two requests are shown here):

```csv
request_id,time_s,src,dst,elevator_id,event,floor
R3,38.78,0,1,E1,ASSIGN,0
R8,76.80,0,3,E1,ASSIGN,0
R3,78.30,0,1,E1,PICKUP,0
R8,78.30,0,3,E1,PICKUP,0
R3,88.36,0,1,E1,DROPOFF,1
R8,99.16,0,3,E1,DROPOFF,3
```

- The `ASSIGN` rows repeat the request rows, plus the allocation (`E1`).
- `E1, floor 0, 78.30` is one stop with two rows: R3 and R8 board together.
- `E1, floor 1, 88.36` and `E1, floor 3, 99.16` are two more stops, one row each.

## 4. Writing is strict

`write_output_csv` in `src/models/io.py`:

1. Rounds every time to 2 decimals (`TIME_DECIMALS`) and writes it with exactly 2 decimals.
2. Checks every row before writing anything (`check_output_rows`):
   the schema of the contract, a finite time, `src ≠ dst`,
   `floor` is `src` for `ASSIGN` and `PICKUP` and `dst` for `DROPOFF`.
3. Checks every request: one `ASSIGN`; `PICKUP` and `DROPOFF` together or not at all;
   the same `src`, `dst` and `elevator_id` on all its rows; `ASSIGN ≤ PICKUP < DROPOFF`.
4. Sorts the rows (`output_order`): by time, then elevator, then floor,
   so the rows of one stop are together; inside a stop `DROPOFF` rows come before `PICKUP` rows.
5. If any check fails, raises `ValueError` and creates no file.

## 5. Reading is lenient, but never silent

`read_output_csv` in `src/models/io.py`:

- Accepts the rows in any order (the contract does not fix one) and sorts them with `output_order`.
- Accepts a request with an `ASSIGN` row only: a passenger who found the elevator full
  and called again under a new `request_id` (see §7).
- Fails loudly with `ValueError` on a wrong header (the message names the file),
  a wrong number of columns or a value of the wrong type (file and line number),
  or any rule of §4 steps 2–3 (the request id).

## 6. Interoperability with other groups

`tests/fixtures/external/` holds files made by another group (Aviya Cohen). They come from the shared class
repository with the JSON formats, which the assignment's Q&A points to:
https://github.com/aviya1221/ASG_3OOP_Algortihms (commit and details: `tests/fixtures/external/aviya_cohen/README.md`).
`tests/test_external_fixtures.py` finds
every file there by its header, reads every `output.csv` with our reader, and checks that every request is
assigned once. `python -m src.simulator metrics` and the GUI replay mode read the same files.

## 7. Full elevator

A passenger who cannot board because the elevator is full calls again under a new `request_id`
(for example `R2` → `R2-r1`). Both appear in `output.csv`: `R2` with an `ASSIGN` row only,
`R2-r1` with its own `ASSIGN`, `PICKUP` and `DROPOFF`. The file has no extra column for the link;
the simulator keeps it (`Simulator.reissued`), and the metrics use it to count from the original request.

## 8. Known limitation: a stop with no passenger has no row

With `--parking on` (off by default), an idle elevator can drive to the lobby to park, or turn around there.
Such a stop serves nobody, so the doors do not open and **no row is written**.
The contract has only `ASSIGN`, `PICKUP` and `DROPOFF` events, and adding an event or a column is not allowed,
so these moves are not in `output.csv`. They have no effect on any passenger's times, so every metric
is still correct. With parking off, every stop has at least one row (tested, §9).

## 9. Tests

`tests/test_output_format.py` runs `data/requests.csv` with every allocator (ETD, FCFS, SCAN),
and a small full-car run (one elevator of 1 person, `R2` re-requests as `R2-r1`), and checks:

| | Check |
|---|---|
| (a) | Every row of `requests.csv` is the first four columns of exactly one `ASSIGN` row, and every row of that request has its `src` and `dst`. A `request_id` not in `requests.csv` is allowed only as a re-request linked through `Simulator.reissued`; any other extra id fails. |
| (b) | Every request has one `ASSIGN`, then `PICKUP`, then `DROPOFF`, on one elevator; or `ASSIGN` only, and then a re-request link that ends in a `DROPOFF`. |
| (c) | Every stop (rows with the same elevator, floor and time) falls inside a real door cycle of that elevator at that floor, taken from the simulator's own `DOORS_OPENED` and `DOORS_CLOSED` events. Every door cycle has at least one row, unless everyone there found the car full and re-requested. |
| (d) | Write, then read back, gives the same rows (times rounded to 2 decimals); writing them again gives the same bytes; the header is exact. |

Tests that already covered parts of this, so they were not repeated:

| Test | What it covers |
|---|---|
| `tests/test_io.py` | Contract example, chronological order, rows of one stop together, round trip on hand-made rows, lenient reading, loud failures, no file on invalid rows |
| `tests/test_simulator.py::test_full_file_gives_a_valid_output_csv` | A full file gives a valid `output.csv` with 3 rows per request (ETD) |
| `tests/test_simulator.py::test_full_elevator_passenger_requests_again` | The re-request link for a full car, with exact times |
| `tests/test_simulator_cli.py::test_run_writes_a_valid_output_and_prints_the_metrics` | The `run` command writes a valid file |
| `tests/test_external_fixtures.py` | Other groups' files (§6) |
