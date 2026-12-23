# Allocation Method – ETD with Best Insertion

This document addresses Task 5 of the assignment.
It specifies the allocation algorithm implemented by `ETDAllocator` (see `low_level_design.md`, §3).
The objective and constraints are defined in `problem_definition.md`.

---

## 1. Idea

The method is based on ETD (Estimated Time to Destination), the standard approach for destination dispatch systems.

When a request arrives, the allocator tries to insert the new passenger into the plan of every eligible elevator.
For each elevator it computes how much the total time of all passengers would grow,
and assigns the request to the elevator with the smallest growth (marginal cost).

This directly follows the objective function: it minimizes the increase of `J` at every decision,
including the delay caused to passengers already assigned.

---

## 2. Elevator Model

The allocator keeps one `ElevatorModel` per elevator:

| Field | Meaning |
|---|---|
| `floor` | Floor the elevator is at, or last departed from |
| `time_s` | Time the elevator is free to leave `floor` (doors closed) |
| `stops` | Ordered list of planned stops; each `Stop` has `floor`, `pickups`, `dropoffs` |
| `onboard` | Passengers currently inside |
| `moving` | True if the elevator has already left `floor` toward `stops[0]` |
| `reported` | True once a state report has arrived for this elevator (Section 7) |

The plan starts at:

```
start_time = time_s              if moving
start_time = max(time_s, now)    otherwise
```

A stop is removed from `stops` only when it has ended (Section 7).
So while the elevator is late at `stops[0]` (boarding took longer than expected),
it is still there, and it cannot leave before `now`:

```
departure from stops[0] = max(predicted departure, now)      if moving
```

---

## 3. Timing a Plan

Given a plan (a list of stops), the time of every event is computed by walking the stops in order.
The motion model is the one defined in the contract.

```
t = start_time
f = floor
for stop in stops:
    t = t + travel_time(f, stop.floor)
    doors_open = t + door_open_s                 # PICKUP / DROPOFF time (contract §12)
    record doors_open for every pickup and dropoff at this stop
    n = len(stop.pickups) + len(stop.dropoffs)
    t = doors_open + n * boarding.mean + door_close_s
    if stop is the first stop and moving:
        t = max(t, now)                          # Section 2: a late stop has not ended yet
    f = stop.floor
```

Travel time over `d` floors:

```
if d >= v*v / acc:     travel = d / v + v / acc
else:                  travel = 2 * sqrt(d / acc)
```

The expected boarding time (`boarding.mean`) is used for planning.
The simulator uses sampled boarding times; the difference is corrected through `update()`.

---

## 4. Candidate Plans (Insertion)

For a new request `(src, dst)`, a candidate plan is created by inserting a pickup at position `i`
and a dropoff at position `j`, with `i <= j`, into the current stop list.

If the inserted floor equals the floor of an adjacent stop, the two stops are merged
(no extra door cycle; only boarding time is added).

All pairs `(i, j)` are tried. A candidate is valid only if all the following rules hold:

| Rule | Description |
|---|---|
| R1 – Eligibility | The elevator serves both `src` and `dst` |
| R2 – Pickup after request | Doors open at `src` no earlier than the request time |
| R3 – Can still stop | If `moving`, the first stop must be a floor the elevator can still brake for (Section 4.1) |
| R4 – Direction consistency | No passenger, the new one included, is carried away from (or past) their destination unless the current plan already does so |
| R5 – Capacity | The new passenger's boarding does not make the number inside exceed `max_persons` |
| R6 – Existing order | Existing stops keep their relative order |

Rule R4 prevents zig-zag routes: a passenger is never carried away from their destination.
Together with trying all positions, it produces SCAN-like routes (sweep in one direction, then reverse).

Every rule checks only what the insertion changes.
The model is a prediction, and it can be out of step with reality,
for example when a report shows more passengers than the plan knows about.
A problem that is already in the current plan must not reject every candidate:

| Rule | Already in the current plan | Rejects the candidate? |
|---|---|---|
| R4 | Passenger `p` is carried away | No, if `p` was carried away before too. Yes, for anyone else |
| R5 | The others alone exceed `max_persons` | No. It rejects only where the others fill the car exactly, so the new passenger makes it exceed |

### 4.2 Fallback – an answer for every valid request

If no candidate is valid in any eligible elevator, the passenger is appended at the end of the queue:
pickup after the last stop, then dropoff.
The elevator with the smallest marginal cost of this plan wins (ties: lower id).

This plan is always possible.
No existing stop moves, so R3, R4 and R6 hold for everyone already planned,
and the new passenger rides straight from `src` to `dst`.
If merging the pickup into the last stop would board the passenger before the request
(that stop's doors already opened), the pickup is a separate stop at the same floor: the doors open again.
Two existing stops at the same floor are never merged later; only a stop created for the new request is merged.

Example (Section 8 configuration): E1 opened its doors at 7 at 22.22 to drop off R1.
At 23.00 a passenger at 7 calls for floor 3.
Every insertion boards them at 22.22, before the call (R2), so all are invalid. The fallback plan:

```
7 (R1 alights, doors close 25.92)  ->  7 (doors open again 27.92, R2 boards)  ->  3
```

Weight: the contract has no per-passenger weight, so capacity is checked by persons.
If a state report shows `load_kg >= max_weight_kg`, the elevator is treated as full until the next report.

### 4.1 Rule R3 in detail – where a moving elevator can still stop

A moving elevator left `floor` at `time_s` toward `stops[0]`.
By the motion model, after `tau = now - time_s` seconds it has travelled `x` floors at speed `u`.
It needs `u*u / (2*acc)` more floors to brake, so the nearest floor it can still stop at is:

```
can_stop_after = x + u*u / (2*acc)
nearest        = floor + direction * ceil(can_stop_after)
```

| Situation | Allowed first stop |
|---|---|
| Not yet braking for `stops[0]` | `nearest`, or any floor beyond it in the direction of travel |
| Braking for `stops[0]` (`can_stop_after` reaches it), or already there | Only `stops[0]` |

Why the timing in Section 3 stays exact:
the motion profile from `floor` to any allowed stop is the same as the profile actually being followed,
up to that stop's braking point. So `travel_time(floor, stop)` from `time_s` is still correct.

Example, E1 of Section 8 (left floor 0 at 8.80 toward 7, `v = 0.8`, `acc = 0.3`):

| `now` | Position | Can stop after | Nearest floor | Request 3 → 5 |
|---|---|---|---|---|
| 12.00 | 1.49 | 2.56 | 3 | Picked up on the way: plan `3, 5, 7` |
| 13.00 | 2.29 | 3.36 | 4 | Too close to brake: plan `7, 3, 5` |
| 14.00 | 3.09 | 4.16 | 5 | Already passed: plan `7, 3, 5` |

---

## 5. Cost of a Candidate

```
cost = ( D_new - t_request )
     + sum over existing passengers p of ( D'_p - D_p )
```

| Symbol | Meaning |
|---|---|
| `D_new` | Drop-off time of the new passenger in the candidate plan |
| `D_p` | Drop-off time of passenger `p` in the current plan |
| `D'_p` | Drop-off time of passenger `p` in the candidate plan |

The first term is the new passenger's total time.
The second term is the delay added to everyone already assigned to that elevator.

---

## 6. The Algorithm

```
allocate(request):
    best = None
    for elevator in eligible_elevators(request.src, request.dst):     # R1
        model = models[elevator.id]
        base = model.arrival_times(model.stops)
        for (i, j) in insertion_positions(model.stops):
            plan = model.insert(request, i, j)
            if not valid(plan):                                        # R2 - R6
                continue
            times = model.arrival_times(plan)
            c = cost(times, base, request)
            if best is None or (c, elevator.id) < (best.cost, best.id):
                best = (c, elevator.id, plan)
    if best is None:                                                   # Section 4.2
        best = cheapest append-at-end plan over the eligible elevators
    models[best.id].commit(best.plan)
    return Response(request.request_id, best.id)

update(state):
    models[state.elevator_id].sync(state)
```

| Property | Value |
|---|---|
| Ties | Lower elevator id wins, so results are deterministic |
| Assignment | Final, as required by the contract |
| Complexity per request | `O(E * n^3)`, `E` elevators, `n` planned stops |

With typical values (`E <= 8`, `n <= 20`) this is at most about 64,000 simple operations per request,
which runs in real time on the ESP32.
Measured on the board (Task 11): real time holds under normal load (max 0.39 s per request, round trip included),
but under heavy load the board reached about 4.3 s; see `docs/esp32_results.md`.

---

## 7. Synchronization with Reality

The model is a prediction. After every stop, the simulator (or a real elevator) sends an `ElevatorState`.
`sync(state)` then:

| Step | Action |
|---|---|
| 1 | Sets `floor` and `time_s` from the report |
| 2 | Removes stops already served |
| 3 | Keeps the remaining stops in the order reported in `queue` |

This corrects differences caused by random boarding times, door delays, or a full elevator.

### 7.1 Who removes a stop

| Situation | A stop is removed by |
|---|---|
| At least one report has arrived for the elevator | Reports only |
| No report yet | The prediction: `advance(now)` removes stops predicted to have ended |

Why reports only: a report is sent exactly when a stop ends.
Removing a stop by prediction loses information when reality is slower than predicted.
`queue` carries floors only, so a stop removed too early comes back from the next report
as an empty stop, without its passengers. The model then believes some passengers are inside
who are still waiting, and forgets passengers who are really inside.

Why prediction before the first report: the allocator must also work where nobody reports,
for example another group's simulator that only sends requests.
Without removal, the plan there would grow forever.

Our simulator reports every elevator at `t = 0` and at every doors-closed,
so in our runs stops are always removed by reports.

---

## 8. Worked Example – Contract Example Configuration

Values from `example.config.json`:

| | E1 | E2 |
|---|---|---|
| Floors | -2 .. 20 | 0, 10 .. 20 |
| Initial floor | 0 | 10 |
| Max speed / acceleration | 0.8 / 0.3 | 1.2 / 0.4 |
| Doors open / close | 2.0 / 2.5 | 1.8 / 2.2 |
| Boarding mean | 1.2 | 1.0 |

### 8.1 Request R1 = (3.10, 0, 7)

E2 does not serve floor 7, so E1 is the only eligible elevator.

```
E1 at floor 0, idle:   start = 3.10
doors open at 0      = 3.10 + 2.0                 =  5.10   (PICKUP)
departs              = 5.10 + 1.2 + 2.5           =  8.80
travel 0 -> 7        = 7/0.8 + 0.8/0.3            = 11.42
doors open at 7      = 8.80 + 11.42 + 2.0         = 22.22   (DROPOFF)
```

These are exactly the times in the contract's `output.csv` example (§12),
which confirms that the timing model matches the contract.

### 8.2 Request R2 = (9.85, 0, 12)

Both elevators serve floors 0 and 12.

**E1:** it left floor 0 at 8.80 and is moving up toward 7, so by R3 it cannot return to 0 first.
The best valid plan is `7 -> 0 -> 12`:

```
R1 dropoff at 7 (unchanged)  = 22.22
departs 7                    = 22.22 + 1.2 + 2.5          = 25.92
doors open at 0              = 25.92 + 11.42 + 2.0        = 39.33   (PICKUP R2)
departs 0                    = 39.33 + 1.2 + 2.5          = 43.03
travel 0 -> 12               = 12/0.8 + 0.8/0.3           = 17.67
doors open at 12             = 43.03 + 17.67 + 2.0        = 62.70   (DROPOFF R2)

cost(E1) = (62.70 - 9.85) + 0 = 52.85
```

**E2:** idle at floor 10.

```
travel 10 -> 0               = 10/1.2 + 1.2/0.4           = 11.33
doors open at 0              = 9.85 + 11.33 + 1.8         = 22.98   (PICKUP R2)
departs 0                    = 22.98 + 1.0 + 2.2          = 26.18
travel 0 -> 12               = 12/1.2 + 1.2/0.4           = 13.00
doors open at 12             = 26.18 + 13.00 + 1.8        = 40.98   (DROPOFF R2)

cost(E2) = (40.98 - 9.85) + 0 = 31.13
```

**Decision:** E2, cost 31.13 versus 52.85.

---

## 9. Possible Extensions

Not part of the base method; listed for the conclusions (Task 12).

| Extension | Idea |
|---|---|
| Idle parking | Send idle elevators to `lobby_floor` when traffic favors it (`building_type`) |
| Look-ahead | Add a small penalty for plans that leave no elevator near the lobby |
| Re-optimization | Allow re-assignment of passengers not yet picked up (would require changing the contract's "final assignment" rule) |

---

## 10. Baseline Methods – FCFS and SCAN

Two classic methods, implemented to measure how much ETD gains (Step 8.4).
They are the first two strategies in the assignment's image (FCFS, One-Way Sweep).

Each method has two parts, like ETD: how it chooses the elevator, and how the chosen elevator orders its stops
(its `RoutingPolicy`, `low_level_design.md` §3.5).
The simulator moves every elevator by the routing policy of the allocator in use,
so a baseline does not profit from ETD's routing.

| Method | Choice of elevator | Order of stops | Capacity |
|---|---|---|---|
| ETD | Least marginal cost: total time of the new passenger plus the delay to others (§5) | Best insertion (§4) | Checked (R5) |
| FCFS | Earliest planned pickup of the new passenger | Append at the end (§10.1) | Not needed: one passenger at a time |
| SCAN (LOOK) | Earliest planned pickup of the new passenger | Sweep in one direction (§10.2) | Not checked |

Both baselines choose by the new passenger's waiting time only, by their own routing policy.
Equal pickup times go to the lower elevator id.
So the comparison separates what ETD's choice adds (total time, delay to others) from what its routing adds.

### 10.1 FCFS – First Come, First Served

The passenger's pickup and dropoff are appended after every stop already planned
(the same plan as the fallback of §4.2).
The elevator therefore carries one passenger at a time, in the order of the requests.
A pickup at the floor of the last dropoff shares that stop.

Example (Section 8 configuration): R1 = (3.10, 0, 7) and R2 = (3.10, 0, 5), both on E1.
ETD boards both at 5.10. FCFS first delivers R1:

```
0 (R1 boards 5.10) -> 7 (R1 alights 22.22) -> 0 (R2 boards 39.33) -> 5 (R2 alights 53.95)
```

### 10.2 SCAN – One-Way Sweep, LOOK version

**Our SCAN is the LOOK version of the algorithm.**
Classic SCAN always travels to the top or bottom floor of the building before it reverses.
LOOK reverses at the last stop in its direction of travel, so it never runs to an empty end of the shaft.
Elevator controllers use LOOK; the term SCAN in this project means LOOK.

The plan is a path: from the elevator's floor through its stops.

| Step | Rule |
|---|---|
| Pickup | The first time the path passes `src` moving in the passenger's direction (`sign(dst - src)`) |
| Dropoff | The first time the path then reaches `dst` in the same sweep |
| `dst` beyond the floor where the sweep turns | The sweep goes on to `dst` before it turns. If the turning stop only picks passengers up, it is passed on the way to `dst` and served on the way back; otherwise it is served first |
| No part of the path passes `src` in the right direction | Pickup and dropoff are appended at the end, as in FCFS |

A passenger going the other way waits for the return sweep.
The physical rules R2 (pickup after the request) and R3 (the elevator can still brake) are kept,
so the simulated elevator can always follow the plan.
On the first leg, `src` must be strictly ahead: an elevator whose doors have just closed does not reopen them.

Examples, E1 idle at floor 0 at time 0, requests at time 0:

| Plan | New request | New plan |
|---|---|---|
| `0, 7` (R1: 0 → 7) | 3 → 5 | `0, 3, 5, 7`: on the way up |
| `0, 7` | 5 → 3 | `0, 7, 5, 3`: on the way back |
| `0, 7, 5, 0` (R1: 0 → 7, R2: 5 → 0) | 2 → 9 | `0, 2, 7, 9, 5, 0`: R1 alights at 7, then on to 9 |
| `7, 0` (R1: 7 → 0) | 2 → 9 | `2, 9, 7, 0`: 7 passed on the way up, served on the way down |

SCAN does not check capacity, as in the classic algorithm.
A passenger who does not fit is left behind and requests again (contract §9).
The metrics count that passenger's time from the original request (`low_level_design.md` §7.6).
