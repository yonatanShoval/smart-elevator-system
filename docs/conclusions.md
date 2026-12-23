# Conclusions and Results

This document addresses Task 12 of the assignment:

> Conclude the assignment; write down a short description of the results.

| Requirement | Source | Section |
|---|---|---|
| "Conclude the assignment" | Task 12 | §1, §6, §7 |
| "write down a short description of the results" | Task 12 | §3, §4, §5 |
| "minimize the overall waiting time (the time between calling an elevator and getting to the destination)" | Problem statement | §2, §3 |
| "The allocation should be done in real time (online)" | Problem statement | §5 |
| "test the allocation method for optimizing total waiting time" | Task 8 | §3 |

## 1. Summary

We built the whole chain: a request generator, a discrete-event simulator, the ETD allocator with two baselines,
a GUI, and the same allocator code running on an ESP32 over WiFi.

1. **ETD had the lowest mean total time in all three traffic profiles.** Against SCAN it was 7.0% lower on normal traffic,
   14.8% lower on up-peak and 5.0% lower on down-peak. ETD won 4 of 5 seeds, 5 of 5 and 4 of 5.
2. **ETD is not better on every metric.** On normal and down-peak traffic, SCAN had a lower 95th percentile and maximum.
3. **FCFS is not a usable method at this load.** Its mean total time was 3 to 4 times that of ETD.
4. **Idle parking at the lobby did not help where it was meant to.** On up-peak traffic it made ETD 5.3% slower,
   so it stays off by default.
5. **The ESP32 makes the same decisions as the PC**, on all 227 requests compared. It is fast enough on normal load
   (at most 0.37 s per decision) and too slow under heavy load (up to 4.26 s).

## 2. What was measured

| Item | Value |
|---|---|
| Building | `config/example.config.json`: floors −2 to 20, two elevators. E2 serves only the lobby and floors 10 to 20 |
| Traffic | 600 s, 6 arrivals per minute on average; profiles `normal`, `up_peak`, `down_peak` |
| Seeds | 42 to 46: five requests files per profile, 54 to 69 passengers each |
| Allocators | ETD (ours), SCAN in its LOOK version, FCFS (`docs/allocation_method.md` §10) |
| Dates | ESP32: 2026-12-22. All tables of §3 and §4: run on 2026-12-23; the normal profile without parking repeats the table already in `README.md`, with the same values |

**The metric is our objective.** The objective is `J`, the sum of the total times of all passengers
(`docs/problem_definition.md` §3), and in every run:

```
J          = sum over all passengers of (DROPOFF - ASSIGN)
total mean = J / N          N = number of passengers
```

All allocators get the same file, so `N` is the same for all of them, and the lowest total mean is also the lowest `J`.
This is exactly the quantity ETD minimizes, one decision at a time: each request goes to the elevator
that adds the least to the planned `J`. ETD is a greedy heuristic, so it does not guarantee the lowest possible `J` of a whole run.

A mean over seeds is the mean of the five total means; each seed counts equally.

**How to reproduce** (from the project folder; no randomness besides the seeds):

```powershell
python -m src.simulator compare --seeds 5 --profile normal    --parking off --out-dir data/compare/normal_off
python -m src.simulator compare --seeds 5 --profile up_peak   --parking off --out-dir data/compare/up_peak_off
python -m src.simulator compare --seeds 5 --profile down_peak --parking off --out-dir data/compare/down_peak_off
python -m src.simulator compare --seeds 5 --profile normal    --parking on  --out-dir data/compare/normal_on
python -m src.simulator compare --seeds 5 --profile up_peak   --parking on  --out-dir data/compare/up_peak_on
python -m src.simulator compare --seeds 5 --profile down_peak --parking on  --out-dir data/compare/down_peak_on
```

Each command prints the means over the seeds. The value of one seed comes from its output file, for example:

```powershell
python -m src.simulator metrics data/compare/up_peak_off/output_etd_seed43.csv
```

## 3. ETD against SCAN and FCFS

Means over the 5 seeds, in seconds, parking off. The lowest value of each profile is in bold.

| Profile | Allocator | Wait mean | Travel mean | Total mean | Total p95 | Total max | Seeds won |
|---|---|---|---|---|---|---|---|
| normal | ETD | **49.95** | 23.26 | **73.21** | 189.48 | 243.78 | 4 of 5 |
| normal | SCAN | 51.35 | 27.36 | 78.72 | **183.26** | **228.19** | 1 of 5 |
| normal | FCFS | 207.63 | **17.37** | 225.00 | 477.45 | 500.12 | 0 of 5 |
| up_peak | ETD | **36.88** | 27.35 | **64.23** | **144.68** | **195.78** | 5 of 5 |
| up_peak | SCAN | 41.27 | 34.12 | 75.38 | 183.16 | 227.09 | 0 of 5 |
| up_peak | FCFS | 243.72 | **17.34** | 261.06 | 515.41 | 548.26 | 0 of 5 |
| down_peak | ETD | **46.28** | 23.73 | **70.01** | 169.28 | 224.96 | 4 of 5 |
| down_peak | SCAN | 47.44 | 26.28 | 73.72 | **157.99** | **180.20** | 1 of 5 |
| down_peak | FCFS | 240.40 | **17.28** | 257.68 | 513.01 | 545.90 | 0 of 5 |

Total mean of every seed, in seconds. The lowest value of each row is in bold.

| Profile | Seed | Passengers | ETD | SCAN | FCFS |
|---|---|---|---|---|---|
| normal | 42 | 58 | 61.75 | **58.88** | 195.07 |
| normal | 43 | 64 | **69.36** | 74.83 | 226.11 |
| normal | 44 | 69 | **88.11** | 98.63 | 313.86 |
| normal | 45 | 58 | **75.63** | 81.55 | 192.80 |
| normal | 46 | 54 | **71.18** | 79.68 | 197.14 |
| up_peak | 42 | 58 | **57.97** | 74.35 | 242.81 |
| up_peak | 43 | 64 | **60.47** | 64.28 | 284.88 |
| up_peak | 44 | 69 | **69.19** | 89.42 | 363.89 |
| up_peak | 45 | 58 | **66.07** | 72.34 | 200.14 |
| up_peak | 46 | 54 | **67.43** | 76.53 | 213.59 |
| down_peak | 42 | 58 | **58.43** | 61.83 | 241.30 |
| down_peak | 43 | 64 | **69.83** | 75.82 | 282.18 |
| down_peak | 44 | 69 | **76.38** | 83.01 | 336.82 |
| down_peak | 45 | 58 | 73.26 | **72.11** | 210.24 |
| down_peak | 46 | 54 | **72.14** | 75.85 | 217.87 |

What the numbers show:

- **Most of ETD's gain over SCAN is travel time, not waiting time.** On up-peak the total is 11.15 s lower:
  6.77 s of travel and 4.39 s of waiting (rounded). The same holds on the other two profiles.
  This fits the objective: SCAN chooses an elevator by the pickup time only, ETD by the total time and the delay to others.
- **ETD pays for its average with the slowest passengers.** On normal and down-peak traffic its p95 and maximum are higher
  than SCAN's. `J` is a sum, so it has no term that protects one passenger from a long wait.
- **One file can mislead.** On seed 42 of the normal profile (`data/requests.csv`) SCAN wins, 58.88 s against 61.75 s.
  This is why we compare several seeds.
- **FCFS has the shortest travel time and by far the longest wait**, because it carries one passenger at a time.

## 4. Idle parking at the lobby

When most of the last 10 minutes of requests start at the lobby, an idle elevator drives there to wait
(`docs/low_level_design.md` §7.8). We expected this to help on up-peak traffic. Total mean over the 5 seeds, in seconds:

| Profile | Allocator | Parking off | Parking on | Change |
|---|---|---|---|---|
| up_peak | ETD | 64.23 | 67.62 | +5.3% |
| up_peak | SCAN | 75.38 | 77.32 | +2.6% |
| up_peak | FCFS | 261.06 | 260.31 | −0.3% |
| normal | ETD | 73.21 | 72.34 | −1.2% |
| normal | SCAN | 78.72 | 78.40 | −0.4% |
| normal | FCFS | 225.00 | 225.05 | 0.0% |
| down_peak | all three | – | – | No change |

ETD, total mean of every seed, in seconds:

| Profile | Parking | 42 | 43 | 44 | 45 | 46 |
|---|---|---|---|---|---|---|
| up_peak | off | 57.97 | 60.47 | 69.19 | 66.07 | 67.43 |
| up_peak | on | 58.83 | 62.21 | 75.69 | 72.21 | 69.17 |
| normal | off | 61.75 | 69.36 | 88.11 | 75.63 | 71.18 |
| normal | on | 60.64 | 69.36 | 86.04 | 74.48 | 71.18 |

- **Up-peak: worse.** ETD was slower with parking on all 5 seeds, by 0.9 to 6.5 s. The longest wait, averaged over the seeds,
  rose from 154.19 s to 212.41 s.
- **Normal: no conclusion.** The −1.2% change is within noise: 0.87 s on average, while the seeds themselves
  differ by up to 26 s. Three seeds improved by 1 to 2 s and two did not change. We do not claim an improvement.
- **Down-peak: no effect.** The output files with and without parking are identical. Only 17 of the 303 requests (5.6%) start
  at the lobby, counted as `src = 0` in the five files `data/compare/down_peak_off/requests_seed42.csv` to `requests_seed46.csv`
  (created by the commands of §2). The generator is set to 5% for this profile (`docs/low_level_design.md` §6).
  Parking needs more than half of the requests in the last 10 minutes to start there.

We did not measure the cause. Two possible explanations, both untested: the parking elevator leaves the upper floors,
where the other passengers call; and ETD's estimates count a door cycle at the parking stop that does not happen
(the known limitation in `docs/low_level_design.md` §7.8).

Conclusion: parking stays off by default.

## 5. The allocator on the ESP32

Full results: `docs/esp32_results.md`. The board is an ESP32-S3 with MicroPython, connected to the PC simulator over WiFi.

| Load | Requests | Same decision as the PC | Board time, mean | Board time, max |
|---|---|---|---|---|
| Normal load (3 files, 6 arrivals per minute) | 174 | 174 of 174 | 76 to 115 ms | 0.37 s |
| Heavy load (12 arrivals per minute, 4 persons per car) | 53 | 53 of 53 | 1.37 s | 4.26 s |

- **Correct:** the board runs the unchanged `src/models` and `src/algorithm` code. Its 32-bit floats changed no decision in these runs;
  a near-tie could still differ on other files.
- **Real time on normal load:** WiFi adds about 20 to 35 ms, so a passenger gets the answer in under 0.4 s.
- **Not real time under heavy load.** A passenger could wait more than 4 s to learn which elevator to take. The cost of one decision
  is `O(E * n^3)` for `n` planned stops, so the time grows faster than the load. The board was about 200 times slower than the PC on normal load.
- **Memory is not the limit:** 26,640 bytes for the code and the allocator, of a heap of about 2 MB.

## 6. Limitations

- **Five seeds per profile are few.** We report which allocator won on each seed and do not claim statistical significance.
- **The profiles are not independent samples.** For one seed, all three profiles have the same arrival times;
  only the origins and destinations differ. The 15 runs are therefore not 15 separate experiments.
- **One building, one arrival rate.** Other buildings, more elevators or heavier traffic may rank the allocators differently.
- **No passenger found a full elevator** in these runs, so they do not compare the allocators on crowded cars.
- **The traffic is generated,** not recorded in a real building.
- **The distance from the optimum is unknown.** ETD is compared with two baselines, not with an optimal solution.

## 7. Future work

| Idea | Motivation |
|---|---|
| Add a penalty for long waits to the cost | ETD's p95 and maximum are higher than SCAN's on two profiles (§3) |
| Find out why parking hurts, then change its rule or cancel a parking move while the elevator is moving | Parking made up-peak traffic slower (§4) |
| Evaluate fewer insertion positions, and update stop times incrementally | Heavy load on the ESP32 (§5; more options in `docs/esp32_results.md` §7) |
| Re-assign passengers who were not picked up yet | A decision cannot be corrected today; needs a change of the contract (`docs/allocation_method.md` §9) |
| More seeds, arrival rates and buildings | The limits of this comparison (§6) |
