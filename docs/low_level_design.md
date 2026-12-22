# Low-Level Design – Smart Elevator Allocation System

This document addresses Task 4 of the assignment.
It defines the main classes of each component, their attributes, and their public methods with parameters.
Components are defined in `high_level_design.md`.

Rule used throughout:
classes that cross a component boundary (files and messages) match `CONTRACT.md` exactly;
internal classes are free to hold any additional state.

---

## 0. Cross-Cutting Constraint – MicroPython Compatibility

The packages `src/models` and `src/algorithm` also run on the ESP32 under MicroPython.
Therefore, code in these two packages:

| Rule | Reason |
|---|---|
| Uses plain classes only, no `dataclasses` | Not available in MicroPython |
| Defines interfaces with methods that raise `NotImplementedError`, not with `abc` | `abc` is not available in MicroPython |
| Uses only `json`, `math` and `random` from the standard library | Available on both platforms |
| Does not read files directly | The ESP32 receives data as messages, not files |

File reading and writing live in `src/models/io.py`, which runs on the PC only.

---

## 1. Class Diagram

```mermaid
classDiagram
    class Allocator {
        <<interface>>
        +allocate(request) Response
        +update(state) None
    }
    class ETDAllocator
    class RemoteAllocator
    Allocator <|-- ETDAllocator
    Allocator <|-- RemoteAllocator
    ETDAllocator o-- ElevatorModel
    ElevatorModel --> ElevatorSpec
    RemoteAllocator --> Transport

    class Transport {
        <<interface>>
        +send(message) None
        +receive(timeout_s) dict
    }

    class SimulationConfig
    class Building
    class ElevatorSpec
    class Floors
    class BoardingTime
    SimulationConfig --> Building
    Building o-- ElevatorSpec
    Building --> Floors
    ElevatorSpec --> Floors
    ElevatorSpec --> BoardingTime

    class Simulator {
        +run() list~OutputRow~
        +add_listener(listener) None
    }
    Simulator --> Allocator
    Simulator o-- ElevatorSim
    Simulator --> EventQueue
    Simulator --> SimulationListener
    ElevatorSim --> ElevatorSpec

    class SimulationListener {
        <<interface>>
        +on_event(event, snapshot) None
    }
    SimulationListener <|-- SimulationView

    class RequestGenerator
    RequestGenerator --> SimulationConfig
```

---

## 2. Package `src/models` – Contract Data

### 2.1 `Floors`

A set of floors, written in the contract either as a range or as an array.

| Attribute | Type | Description |
|---|---|---|
| `values` | sorted list of int | All floors in the set |

| Method | Parameters | Returns | Description |
|---|---|---|---|
| `from_json(data)` | dict `{"min","max"}` or list of int | `Floors` | Class method. Builds from either contract form |
| `contains(floor)` | int | bool | Whether the floor is in the set |
| `lowest()` / `highest()` | – | int | Lowest / highest floor |

### 2.2 `BoardingTime`

| Attribute | Type | Contract field |
|---|---|---|
| `mean`, `std`, `min` | float | `boarding_time_s.mean/std/min` |

| Method | Parameters | Returns | Description |
|---|---|---|---|
| `sample(rng)` | `random.Random` | float | Draws from a normal distribution, clipped to `min` |

### 2.3 `ElevatorSpec` – static elevator data

| Attribute | Type | Contract field |
|---|---|---|
| `id` | str | `id` |
| `floors` | `Floors` | `floors` |
| `initial_floor` | int | `initial_floor` |
| `max_weight_kg` | float | `max_weight_kg` |
| `max_persons` | int | `max_persons` |
| `door_open_s`, `door_close_s` | float | `door_open_s`, `door_close_s` |
| `max_speed` | float | `max_speed_floors_per_s` |
| `acceleration` | float | `acceleration_floors_per_s2` |
| `boarding` | `BoardingTime` | `boarding_time_s` |

| Method | Parameters | Returns | Description |
|---|---|---|---|
| `from_json(data)` | dict | `ElevatorSpec` | Class method |
| `serves(floor)` | int | bool | Whether the elevator stops at this floor |
| `travel_time(from_floor, to_floor)` | int, int | float | Time between two floors, by the motion model |
| `motion_at(distance, elapsed)` | float, float | (float, float) | Floors travelled and speed, `elapsed` seconds into a trip of `distance` floors |
| `braking_distance(speed)` | float | float | Floors needed to stop from `speed` |
| `expected_dwell_time(n_passengers)` | int | float | `door_open + n * boarding.mean + door_close` |

### 2.4 `BuildingMetadata`

| Attribute | Type | Description |
|---|---|---|
| `building_type`, `lobby_floor`, `occupants`, `timezone`, `notes` | optional | As in the contract; `None` when absent |

### 2.5 `Building`

| Attribute | Type | Contract field |
|---|---|---|
| `name` | str | `name` |
| `address` | str or None | `address` |
| `floors` | `Floors` | `floors` |
| `metadata` | `BuildingMetadata` | `metadata` |
| `elevators` | list of `ElevatorSpec` | `elevators` |

| Method | Parameters | Returns | Description |
|---|---|---|---|
| `from_json(data)` | dict | `Building` | Class method |
| `get_elevator(elevator_id)` | str | `ElevatorSpec` | Lookup by id |
| `eligible_elevators(src, dst)` | int, int | list of `ElevatorSpec` | Elevators serving both floors |

### 2.6 `SimulationConfig`

| Attribute | Type | Contract field |
|---|---|---|
| `seed` | int | `seed` |
| `building` | `Building` | `building` |

| Method | Parameters | Returns | Description |
|---|---|---|---|
| `from_json(data)` | dict | `SimulationConfig` | Class method. Builds and calls `validate()` |
| `validate()` | – | None | Checks the rules of contract §13; raises `ConfigError` |

### 2.7 Messages: `Request`, `Response`, `ElevatorState`

Attributes are exactly the contract fields. No other attributes.

| Class | Attributes |
|---|---|
| `Request` | `request_id: str`, `time_s: float`, `src: int`, `dst: int` |
| `Response` | `request_id: str`, `elevator_id: str` |
| `ElevatorState` | `elevator_id: str`, `time_s: float`, `floor: int`, `queue: list of int`, `persons: int or None`, `load_kg: float or None` |

Common methods:

| Method | Parameters | Returns | Description |
|---|---|---|---|
| `from_dict(data)` | dict | instance | Class method. Rejects missing or extra keys |
| `to_dict()` | – | dict | Contract form; optional fields omitted when `None` |

### 2.8 `OutputRow`

| Attribute | Type |
|---|---|
| `request_id`, `time_s`, `src`, `dst`, `elevator_id`, `event`, `floor` | As in contract §12; `event` is one of `ASSIGN`, `PICKUP`, `DROPOFF` |

### 2.9 Module `io.py` – PC only

| Function | Parameters | Returns |
|---|---|---|
| `load_config(path)` | str | `SimulationConfig` |
| `read_requests_csv(path)` | str | list of `Request` |
| `write_requests_csv(path, requests)` | str, list of `Request` | None |
| `read_output_csv(path)` | str | list of `OutputRow` |
| `write_output_csv(path, rows)` | str, list of `OutputRow` | None |

---

## 3. Package `src/algorithm` – Allocation

### 3.1 `Allocator` – interface

| Method | Parameters | Returns | Description |
|---|---|---|---|
| `allocate(request)` | `Request` | `Response` | Chooses an elevator. The assignment is final |
| `update(state)` | `ElevatorState` | None | Corrects the internal model from a real state report |

### 3.2 `Stop` – internal

| Attribute | Type | Description |
|---|---|---|
| `floor` | int | Stop floor |
| `pickups` | list of str | Request ids boarding here |
| `dropoffs` | list of str | Request ids alighting here |

### 3.3 `ElevatorModel` – internal

What the allocator believes about one elevator.

| Attribute | Type | Description |
|---|---|---|
| `spec` | `ElevatorSpec` | Static data |
| `floor` | int | Floor the elevator is at, or last departed from |
| `time_s` | float | Time the elevator is free to leave `floor` (doors closed) |
| `stops` | list of `Stop` | Planned stops, in order |
| `onboard` | int | Passengers currently inside |
| `full` | bool | Set when a report shows `load_kg >= max_weight_kg`; cleared by the next report |

Movement is derived, not stored, so it cannot get out of step with the data:

```
moving    = stops is not empty and time_s < now
direction = sign(stops[0].floor - floor)        # when moving
```

Before planning, the model advances its own prediction to `now`:
stops whose predicted departure is not after `now` are removed,
and `floor`, `time_s` and `onboard` are updated from them.

| Method | Parameters | Returns | Description |
|---|---|---|---|
| `advance(now)` | float | None | Removes the stops predicted to be done by `now` |
| `position(now)` | float | (float, float) | Real position (floor as a float) and speed, by the motion model |
| `nearest_stop_floor(now)` | float | int or None | Nearest floor the moving elevator can still brake for (rule R3) |
| `plan_with(request)` | `Request` | list of `Stop` | Tentative stop list with the request inserted, keeping SCAN order. Does not modify the model |
| `arrival_times(stops, now)` | list of `Stop`, float | dict id → float | Estimated drop-off time of every passenger on the plan |
| `is_full_at(stops, request_id)` | list of `Stop`, str | bool | Whether capacity would be exceeded at the request's pickup |
| `commit(stops)` | list of `Stop` | None | Adopts a plan after assignment |
| `sync(state)` | `ElevatorState` | None | Updates floor, time and remaining stops from a report |

### 3.4 `ETDAllocator(Allocator)` – the local implementation

| Attribute | Type | Description |
|---|---|---|
| `building` | `Building` | Static building data |
| `models` | dict id → `ElevatorModel` | One model per elevator |

| Method | Parameters | Returns | Description |
|---|---|---|---|
| `__init__(config)` | `SimulationConfig` | – | Creates one model per elevator at its `initial_floor` |
| `allocate(request)` | `Request` | `Response` | For each eligible elevator: build plan, compute cost, choose the minimum, commit |
| `update(state)` | `ElevatorState` | None | Calls `sync` on the matching model |
| `cost(model, request)` | `ElevatorModel`, `Request` | float | New passenger's total time plus added delay to existing passengers. Infinite if capacity is exceeded |

Tie-breaking, so results are deterministic:

| Tie | Winner |
|---|---|
| Between elevators | The lower elevator id |
| Between plans of one elevator | The earliest insertion: the smallest `(i, j)` |

An elevator flagged `full` gets no new pickups.
If every eligible elevator is flagged `full`, the flag is ignored, so every request gets a `Response`.

---

## 4. Package `src/comm` – Communication

### 4.1 `Transport` – interface

| Method | Parameters | Returns | Description |
|---|---|---|---|
| `send(message)` | dict | None | Sends one JSON object, terminated by a newline |
| `receive(timeout_s)` | float | dict | Receives one JSON object; raises `TimeoutError` |
| `close()` | – | None | Closes the connection |

Implementations: `WifiTransport` or `BleTransport`, chosen in Task 11.

### 4.2 `RemoteAllocator(Allocator)`

| Method | Parameters | Returns | Description |
|---|---|---|---|
| `__init__(transport, config)` | `Transport`, dict | – | Sends the configuration once, before any request (contract §4) |
| `allocate(request)` | `Request` | `Response` | Sends the request, waits for the response, checks that `request_id` matches |
| `update(state)` | `ElevatorState` | None | Sends the state report |

---

## 5. Folder `esp32` – Firmware

### 5.1 `AllocatorServer`

| Method | Parameters | Returns | Description |
|---|---|---|---|
| `__init__(transport)` | `Transport` | – | – |
| `serve_forever()` | – | – | Receives messages and dispatches them |

The contract has no message-type field, so messages are recognized by their keys:

| Keys present | Message | Action |
|---|---|---|
| `seed`, `building` | Configuration | Create `ETDAllocator(config)` |
| `src`, `dst` | `Request` | Call `allocate`, send the `Response` |
| `queue` | `ElevatorState` | Call `update` |

---

## 6. Package `src/generator`

### 6.1 `RequestGenerator`

| Attribute | Type | Description |
|---|---|---|
| `config` | `SimulationConfig` | Building data |
| `arrival_rng` | `random.Random` | Draws arrival times. Seed derived from `config.seed` |
| `trip_rng` | `random.Random` | Draws origin and destination. Seed derived from `config.seed` |

The two seeds are drawn from `random.Random(config.seed)`, so the streams are independent and fully reproducible.
Because the profile uses only `trip_rng`, all profiles with the same seed, duration and rate have the same arrival times.

| Method | Parameters | Returns | Description |
|---|---|---|---|
| `generate(duration_s, arrivals_per_minute, profile="normal")` | float, float, str | list of `Request` | Poisson arrivals over the duration; origin and destination drawn so that every request has at least one eligible elevator. If `lobby_floor` is set, trips favor the lobby according to `profile` |
| `save(path, requests)` | str, list of `Request` | None | Writes `requests.csv`, sorted by time then id |

The profile selects the trip mix for the entire run. It does not affect the arrival rate.

| `profile` | Building type | From lobby | To lobby | Between floors |
|---|---|---|---|---|
| `normal` (default) | `office` | 45% | 35% | 20% |
| `normal` | `residential` | 45% | 45% | 10% |
| `normal` | `hotel` | 40% | 40% | 20% |
| `normal` | `hospital` | 30% | 30% | 40% |
| `normal` | `mixed` or absent | 40% | 40% | 20% |
| `up_peak` | any | 85% | 5% | 10% |
| `down_peak` | any | 5% | 85% | 10% |

The percentages are modelling assumptions, not measured data.

Special cases:

| Situation | Behaviour |
|---|---|
| No `lobby_floor`, profile `normal` | All eligible floor pairs are equally likely |
| No `lobby_floor`, peak profile | `ValueError`, because a peak is defined relative to the lobby |
| A trip kind has no eligible floor pair | It is skipped, and the other kinds keep their relative weights |

---

## 7. Package `src/simulator` – Discrete-Event Simulation

### 7.1 `Event`

| Attribute | Type | Description |
|---|---|---|
| `time_s` | float | Event time |
| `kind` | `REQUEST_ARRIVAL`, `ELEVATOR_ARRIVAL`, `DOORS_OPENED`, `DOORS_CLOSED` | Event type |
| `data` | dict | Event details, such as request or elevator id |

### 7.2 `EventQueue`

| Method | Parameters | Returns | Description |
|---|---|---|---|
| `push(event)` | `Event` | None | Adds an event |
| `pop()` | – | `Event` | Removes and returns the earliest event; equal times keep insertion order |
| `is_empty()` | – | bool | – |

### 7.3 `ElevatorSim` – internal

The elevator as it really behaves in the simulation.

| Attribute | Type | Description |
|---|---|---|
| `spec` | `ElevatorSpec` | Static data |
| `floor` | int | Current or last passed floor |
| `status` | `IDLE`, `MOVING`, `DOORS` | Current activity |
| `stops` | list of `Stop` | Remaining stops |
| `onboard` | list of `Request` | Passengers inside |

| Method | Parameters | Returns | Description |
|---|---|---|---|
| `assign(request)` | `Request` | None | Adds the request's stops in SCAN order |
| `next_stop()` | – | `Stop` or None | The next stop to travel to |
| `to_state(time_s)` | float | `ElevatorState` | Report in contract form |

### 7.4 `Simulator`

| Method | Parameters | Returns | Description |
|---|---|---|---|
| `__init__(config, requests, allocator)` | `SimulationConfig`, list of `Request`, `Allocator` | – | Creates one `ElevatorSim` per elevator; seeds its own `random.Random` with `config.seed` |
| `add_listener(listener)` | `SimulationListener` | None | Registers an observer |
| `run()` | – | list of `OutputRow` | Processes events until all passengers arrive |

Behaviour notes:

| Situation | Behaviour |
|---|---|
| Request arrival | Calls `allocator.allocate`, records `ASSIGN` |
| Doors opened | Passengers alight (`DROPOFF`) and board (`PICKUP`); boarding times sampled from `BoardingTime` |
| Doors finish closing at a stop | Sends `allocator.update(elevator.to_state(t))`: `time_s` = free to leave, `floor` = this stop, `queue` = remaining stops |
| Elevator full at pickup | The passenger issues a new `Request` with a new id, as defined in the contract |

### 7.5 `SimulationListener` – interface

| Method | Parameters | Returns | Description |
|---|---|---|---|
| `on_event(event, snapshot)` | `Event`, list of `ElevatorState` | None | Called after every processed event |

### 7.6 `Metrics`

| Method | Parameters | Returns | Description |
|---|---|---|---|
| `compute(rows)` | list of `OutputRow` | dict | Count, average and maximum of waiting, travel and total time, and the objective `J` |

---

## 8. Package `src/gui`

### 8.1 `SimulationView(SimulationListener)`

| Method | Parameters | Returns | Description |
|---|---|---|---|
| `__init__(building)` | `Building` | – | Draws floors and elevator shafts |
| `on_event(event, snapshot)` | `Event`, list of `ElevatorState` | None | Updates the display |
| `replay(rows)` | list of `OutputRow` | None | Replays a finished run from `output.csv` |

---

## 9. Design Patterns Summary

| Pattern | Where |
|---|---|
| Strategy | `Allocator` with `ETDAllocator` and `RemoteAllocator` |
| Proxy | `RemoteAllocator` represents the allocator on the ESP32 |
| Observer | `SimulationListener` and `SimulationView` |
| Dependency Inversion | `Simulator` depends on `Allocator`, not on an implementation |
| Factory method | `from_json` and `from_dict` class methods |
