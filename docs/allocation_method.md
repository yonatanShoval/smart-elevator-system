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

The plan starts at:

```
start_time = time_s              if moving
start_time = max(time_s, now)    otherwise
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
| R4 – Direction consistency | While any passenger is inside, the elevator only moves toward that passenger's destination |
| R5 – Capacity | The number of passengers inside never exceeds `max_persons` |
| R6 – Existing order | Existing stops keep their relative order |

Rule R4 prevents zig-zag routes: a passenger is never carried away from their destination.
Together with trying all positions, it produces SCAN-like routes (sweep in one direction, then reverse).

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
