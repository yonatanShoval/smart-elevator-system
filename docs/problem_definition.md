# Optimization Problem Definition – Destination Dispatch Elevator Allocation

This document addresses Task 2 of the assignment.
It defines the problem that the allocation algorithm solves, in four parts: input, decision variables, objective function and constraints.
All names and units follow the shared class contract in `CONTRACT.md`.

---

## 1. Input

The input is everything the algorithm knows but does not control.

### 1.1 The building – fixed for the entire run

| Symbol | Meaning | Contract field |
|---|---|---|
| `F` | Set of floors in the building | `building.floors` |
| `E` | Set of elevators | `building.elevators` |
| `F_e` | Floors served by elevator `e` | `elevator.floors` |
| `cap_e` | Maximum number of passengers | `max_persons` |
| `W_e` | Maximum load, in kg | `max_weight_kg` |
| `v_e` | Maximum speed, in floors per second | `max_speed_floors_per_s` |
| `acc_e` | Acceleration, equal to deceleration | `acceleration_floors_per_s2` |
| `open_e` | Door opening time | `door_open_s` |
| `close_e` | Door closing time | `door_close_s` |
| `board_e` | Boarding or alighting time of one passenger (random variable) | `boarding_time_s` |
| `f0_e` | Floor where the elevator is at the start of the run | `initial_floor` |

### 1.2 Requests – arrive one after another during the run

Each request represents a single passenger:

```
r_i = (id_i, t_i, src_i, dst_i)
src_i != dst_i
```

| Symbol | Meaning | Contract field |
|---|---|---|
| `id_i` | Request identifier | `request_id` |
| `t_i` | Request time, in seconds from the start of the run | `time_s` |
| `src_i` | Floor where the passenger is waiting | `src` |
| `dst_i` | Destination floor | `dst` |

Example:

```
r_1 = ("R1", 3.10, 0, 7)
```

---

## 2. Decision Variables

For each request, the algorithm chooses one elevator from the set of elevators that can serve it:

```
E_i = { e in E : src_i in F_e  and  dst_i in F_e }

x(i) in E_i
```

The assignment also determines the stop queue of the chosen elevator:
the passenger's origin stop and destination stop are inserted into it.

Two times per passenger follow from these decisions:

| Symbol | Meaning | Output event |
|---|---|---|
| `P_i` | Doors open at the origin floor and the passenger boards | `PICKUP` |
| `D_i` | Doors open at the destination floor and the passenger alights | `DROPOFF` |

---

## 3. Objective Function

Minimize the sum of the total times of all passengers, from request until arrival at the destination:

```
minimize   J = sum over all i of ( D_i - t_i )
```

The total time of each passenger consists of two parts:

```
D_i - t_i  =  ( P_i - t_i )  +  ( D_i - P_i )
              waiting time      travel time
```

Therefore, a decision must account for both waiting time and travel time.
In addition, assigning a new passenger to an elevator may add stops and delay passengers already assigned to it. This delay is also part of the sum.

---

## 4. Constraints

| Constraint | Description |
|---|---|
| Eligibility | The assigned elevator serves both the origin floor and the destination floor |
| Capacity | At any time, the number of passengers does not exceed `cap_e`, and the load does not exceed `W_e` |
| Irrevocability | Once an assignment is made, it does not change |
| Online | A request is assigned when it arrives, using only information known at that moment |
| Precedence | A passenger alights only after boarding |
| Single elevator | Each passenger rides one elevator only, with no transfers |
| Motion | Travel and stop times follow the motion model defined in the contract |

Precedence, formally:

```
t_i <= P_i < D_i
```

Online, formally:

```
x(i) depends only on: building data, r_1 .. r_i, elevator states up to time t_i
```

### 4.1 Motion model

Travel time over `d` floors, with constant acceleration, cruising at constant speed, and constant deceleration:

```
if d >= v*v / acc:     t = d / v + v / acc
else:                  t = 2 * sqrt(d / acc)
```

Stop (dwell) time at a floor where `k` passengers board or alight:

```
dwell = open + k * board + close
```

### 4.2 Full elevator

If the assigned elevator arrives full, the passenger sends a new request with a new identifier, as defined in the contract.

---

## 5. Why the Problem Is Hard

The main difficulty is the online constraint: every decision is made without knowing which requests will arrive later.
A decision that looks good when it is made may turn out to be poor once the next request arrives.

Even if all requests were known in advance, finding the optimal solution would be computationally hard.
The problem is closely related to a well-known on-demand transportation problem:

```
Dial-a-Ride Problem (NP-hard)
```

The assignment requires allocation in real time, so a fully optimal solution is not attainable.
The goal is the best decision for each request, based on all information known when it arrives, including the delay it causes to other passengers.

---

## 6. Small Example

Simplifying assumptions: one floor per second, and each stop adds five seconds.

| Elevator | Current floor | State |
|---|---|---|
| E1 | 2 | Moving up, with four passengers going to floor 10 |
| E2 | 0 | Idle |

New request:

```
r = (t = 0, src = 3, dst = 10)
```

| Assignment | New passenger's time | Delay to existing passengers | Added to objective |
|---|---|---|---|
| E1 | 13 | 4 x 5 = 20 | 33 |
| E2 | 15 | 0 | 15 |

By the objective function, E2 is the better assignment, even though E1 is closer to the passenger.
