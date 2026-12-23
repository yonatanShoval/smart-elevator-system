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
        +routing_policy() RoutingPolicy
    }
    class ETDAllocator
    class RemoteAllocator
    class EarliestPickupAllocator
    class FCFSAllocator
    class ScanAllocator
    Allocator <|-- ETDAllocator
    Allocator <|-- RemoteAllocator
    Allocator <|-- EarliestPickupAllocator
    EarliestPickupAllocator <|-- FCFSAllocator
    EarliestPickupAllocator <|-- ScanAllocator
    ETDAllocator o-- ElevatorModel
    EarliestPickupAllocator o-- ElevatorModel
    ElevatorModel --> ElevatorSpec
    RemoteAllocator --> Transport

    class RoutingPolicy {
        <<interface>>
        +route(model, request) list~Stop~
    }
    class BestInsertionRouting
    class FCFSRouting
    class ScanRouting
    RoutingPolicy <|-- BestInsertionRouting
    RoutingPolicy <|-- FCFSRouting
    RoutingPolicy <|-- ScanRouting
    Allocator --> RoutingPolicy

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
    Simulator --> RoutingPolicy
    Simulator o-- ElevatorSim
    Simulator --> EventQueue
    Simulator --> SimulationListener
    Simulator --> ParkingPolicy : optional
    class ParkingPolicy {
        +observe(request) None
        +choose(elevators, now) list~ElevatorSim~
    }
    ElevatorSim --> ElevatorSpec
    ElevatorSim o-- ElevatorModel

    class SimulationListener {
        <<interface>>
        +on_event(event, snapshot) None
    }
    SimulationListener <|-- SimulationView

    class Metrics {
        +compute(rows, reissued, allocation_times_s) dict
    }
    Metrics ..> Simulator : reissued, allocation_times_s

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
| `routing_policy()` | – | `RoutingPolicy` | How the elevators this allocator assigns order their stops (§3.5). Not a contract message; used by the simulator on the PC |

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
| `reported` | bool | Set by the first report; from then on only reports remove stops |

Movement is derived, not stored, so it cannot get out of step with the data:

```
moving    = stops is not empty and time_s < now
direction = sign(stops[0].floor - floor)        # when moving
```

Before planning, the model advances to `now` (`allocation_method.md` §7.1).
Before the first report, stops whose predicted departure is not after `now` are removed,
and `floor`, `time_s` and `onboard` are updated from them.
After it, only reports remove stops, and a late first stop cannot end before `now`.

| Method | Parameters | Returns | Description |
|---|---|---|---|
| `advance(now)` | float | None | Brings the model to `now`; removes predicted stops only before the first report |
| `position(now)` | float | (float, float) | Real position (floor as a float) and speed, by the motion model |
| `nearest_stop_floor(now)` | float | int or None | Nearest floor the moving elevator can still brake for (rule R3) |
| `best_insertion(request, ignore_full)` | `Request`, bool | (float, list of `Stop`) | The valid insertion of least marginal cost, or `(INF, None)` |
| `fallback(request)` | `Request` | (float, list of `Stop`) | Cost and plan of appending the request at the end (`allocation_method.md` §4.2) |
| `append_plan(request)` | `Request` | list of `Stop` | The plan of `fallback`, without the cost; also FCFS's routing |
| `is_feasible(plan, request)` | list of `Stop`, `Request` | bool | Rules R3 and R2: the physical rules every routing policy keeps |
| `event_times(stops, now)` | list of `Stop`, float | (dict, dict) | Estimated PICKUP and DROPOFF time of every passenger on the plan |
| `plan_with(request)` | `Request` | list of `Stop` | The best insertion's plan. Does not modify the model |
| `arrival_times(stops, now)` | list of `Stop`, float | dict id → float | Estimated drop-off time of every passenger on the plan |
| `is_full_at(stops, request_id)` | list of `Stop`, str | bool | Rule R5: whether the request's boarding makes the car exceed `max_persons` |
| `commit(stops)` | list of `Stop` | None | Adopts a plan after assignment |
| `sync(state)` | `ElevatorState` | None | Updates floor, time and remaining stops from a report |

Every validity rule checks only what the insertion changes (`allocation_method.md` §4).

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
If every eligible elevator is flagged `full`, the flag is ignored.
If no eligible elevator then has a valid insertion, the cheapest `fallback` plan is used,
so every valid request gets a `Response`.

| Method | Returns |
|---|---|
| `routing_policy()` | `BestInsertionRouting()` |

### 3.5 `RoutingPolicy` – interface

How the elevator a request was assigned to orders its stops.
Each allocator has its own policy, and the simulator moves every elevator by it,
so the allocator's estimates match the simulated elevator,
and a baseline allocator (Step 8.4) does not profit from ETD's routing.

| Method | Parameters | Returns | Description |
|---|---|---|---|
| `route(model, request)` | `ElevatorModel`, `Request` | list of `Stop` | The new stop list with the request inserted. `model` is already advanced to `request.time_s`; it is not modified |

| Implementation | Allocator | Plan |
|---|---|---|
| `BestInsertionRouting` | `ETDAllocator`, `RemoteAllocator` | `best_insertion(request, ignore_full=True)`, else `fallback(request)`: the plan `ETDAllocator` commits |
| `FCFSRouting` | `FCFSAllocator` | `append_plan(request)`: one passenger at a time, in request order (`allocation_method.md` §10.1) |
| `ScanRouting` | `ScanAllocator` | One-way sweep, LOOK version: pickup where the path passes `src` in the passenger's direction, dropoff in the same sweep (`allocation_method.md` §10.2). Keeps R2 and R3; ignores capacity |

### 3.6 Baseline allocators – `src/algorithm/baselines.py`

For comparison with ETD (`allocation_method.md` §10). Also MicroPython-compatible.

| Class | Description |
|---|---|
| `EarliestPickupAllocator(Allocator)` | `__init__(config, routing)`. One `ElevatorModel` per elevator. `allocate`: for each eligible elevator, `advance`, plan with `routing.route`, estimate the new passenger's pickup; the earliest wins (ties: lower id); commit. `update`: `sync`. `routing_policy()`: `routing` |
| `FCFSAllocator` | `EarliestPickupAllocator(config, FCFSRouting())` |
| `ScanAllocator` | `EarliestPickupAllocator(config, ScanRouting())`. SCAN here means its LOOK version |

Both raise `ValueError` for a request no elevator can serve, as `ETDAllocator` does.

---

## 4. Package `src/comm` – Communication

PC only. Transport decided in Task 11: WiFi, TCP. The ESP32 is the server and the PC
connects to it as a client, so the PC needs no inbound firewall rule.
Only contract messages cross the link, one JSON object per line, with no extra keys.

### 4.1 `Transport` – interface (`src/comm/transport.py`)

| Method | Parameters | Returns | Description |
|---|---|---|---|
| `send(message)` | dict | None | Sends one JSON object, terminated by a newline |
| `receive(timeout_s)` | float | dict | Receives one JSON object; raises `CommTimeoutError` |
| `close()` | – | None | Closes the connection |

Implementation: `WifiTransport(host, port, timeout_s=5.0)`, a TCP client.

| Detail | Decision |
|---|---|
| Host and port | From the command line only (`--host`, `--port`); no IP in the code |
| Connect | `socket.create_connection` with `timeout_s`; on failure `CommError` names `host:port` and the network rules (2.4 GHz, device-to-device traffic allowed) |
| `TCP_NODELAY` | On. Otherwise a small `ElevatorState` followed by a `Request` waits for the ESP32's delayed ACK (Nagle's algorithm), up to about 200 ms per allocation |
| Framing | A receive buffer: a message split over several `recv` calls is joined, several messages in one `recv` are split. A line over `MAX_LINE_BYTES` (64 KiB) is an error |
| Errors | `CommError(OSError)`: connection refused or lost, closed by the ESP32, not JSON, not a JSON object. `CommTimeoutError(CommError, TimeoutError)`: no full message in `timeout_s` |

### 4.2 `RemoteAllocator(Allocator)` (`src/comm/remote_allocator.py`)

The Proxy of the allocator on the ESP32: the same `Allocator` interface as `ETDAllocator`,
so the simulator does not know whether the allocator is local or remote.

| Method | Parameters | Returns | Description |
|---|---|---|---|
| `__init__(transport, config_data, timeout_s=5.0)` | `Transport`, dict, float | – | Sends the configuration once, before any request (contract §4). `config_data` is the file's own content (`io.load_config_data`), checked against the schema and the contract rules before it is sent |
| `allocate(request)` | `Request` | `Response` | Sends the request, waits up to `timeout_s` for the response, and checks it: exact keys, string values, the same `request_id`, a known elevator that serves `src` and `dst` (contract §13, rule 8). Records the round-trip time |
| `update(state)` | `ElevatorState` | None | Sends the state report; the contract has no answer to it |
| `routing_policy()` | – | `RoutingPolicy` | `BestInsertionRouting()`: the ESP32 runs ETD, so the simulator runs the same insertion locally |
| `close()` | – | None | Closes the transport |

| Attribute | Type | Description |
|---|---|---|
| `round_trip_times_s` | list of float | Per `allocate`: seconds from sending the `Request` to receiving its `Response` (`time.perf_counter`), network included |

Every failure raises `CommError`; there is no fallback to a local allocator.
The command line prints the error and exits with code 1, and no `output.csv` is written.

---

## 5. Folder `esp32` – Firmware

MicroPython on the ESP32, running the unchanged `src/models` (`config.py`, `messages.py`)
and `src/algorithm`. The same server code runs under CPython on the PC as the fake ESP.

| File | On the board | Contents |
|---|---|---|
| `server.py` | Yes | `AllocatorServer`, `LineReader`, message checks |
| `compat.py` | Yes | The only place that asks which interpreter runs: `ticks_us`, `ticks_diff`, `is_timeout`, `float_bits`, `free_memory` |
| `timing.py` | Yes | `AllocationStats`: allocation times on the board and the `ALLOC SUMMARY` line |
| `wifi.py` | Yes | `connect(ssid, password)`: station mode, prints the IP, never the password |
| `main.py` | Yes, as `/main.py` | Boot program: reads `secrets.py`, joins WiFi, prints the command for the PC, serves |
| `secrets.example.py` | Template | WiFi name, password and port; the real `secrets.py` is git-ignored |
| `fake_esp.py` | No (PC only) | Runs `AllocatorServer` on `127.0.0.1` |
| `deploy.py` | No (PC only) | `python esp32/deploy.py PORT [--no-main] [--check]`: one `mpremote` session that creates the folders, copies the files above (and `src/models` without `io.py`, `src/algorithm`), then imports the code on the board and prints `CHECK OK` and the memory taken (`gc.mem_alloc` after `gc.collect`). Refuses a missing `secrets.py` or the unfilled template |

On the board, these files sit in the root of the flash next to `src/`, and they import
each other without a package name (`import compat`). The MicroPython firmware has a built-in
module named `esp32`, so the folder cannot be imported as a package of that name.

### 5.1 `AllocatorServer` (`esp32/server.py`)

| Method | Parameters | Returns | Description |
|---|---|---|---|
| `__init__(host, port, log, verbose, remind_s, advertise)` | str, int, function, bool, float, str | – | `port=0` picks a free port (fake ESP, tests); `log` is `print` (USB serial on the board); `remind_s` repeats the address while no PC is connected |
| `handle(message)` | dict | dict or None | Dispatches one decoded message (table below); raises `ProtocolError` if it is invalid |
| `serve_client(conn, peer)` | socket, address | None | Reads lines until the PC disconnects or breaks the protocol, then logs the `ALLOC SUMMARY` line and resets |
| `serve_forever(max_clients=None)` | int or None | None | Listens and serves one PC after another |

The contract has no message-type field, so messages are recognized by their keys:

| Keys present | Message | Action |
|---|---|---|
| `seed` or `building` | Configuration | Exactly the keys `seed` and `building`; `SimulationConfig.from_json` (contract rules); create `ETDAllocator(config)`. Only once per connection |
| `queue` | `ElevatorState` | Check keys and types; call `update` |
| `src` or `dst` | `Request` | Check keys and types; call `allocate`, measured with `ticks_us`; send the `Response` |

A message before the configuration, a second configuration, unknown keys, wrong types,
a line that is not JSON, or an error of the allocator is never ignored:
the server logs `ERROR ...` and closes the connection, so the PC fails loudly.
Then it waits for the next PC, which must send a configuration again.
The full schema check of the configuration is done on the PC before sending (`io.load_config_data`);
the board has no `jsonschema`.

### 5.2 Log lines (USB serial on the board, stdout in the fake ESP)

```
WIFI OK ssid=MyPhone ip=172.20.10.4
READY on the PC run: python -m src.simulator run --allocator remote --host 172.20.10.4 --port 5050
LISTENING 172.20.10.4:5050 platform=micropython float=32-bit free_mem=...
CLIENT connected from ('172.20.10.2', 52731)
CONFIG building=Ariel Tower elevators=2 seed=42
CLIENT disconnected
ALLOC SUMMARY count=58 mean_ms=... p95_ms=... max_ms=...
```

The allocation time on the board is not sent to the PC, because the contract has no key for it.
The PC measures the full round trip itself (`RemoteAllocator.round_trip_times_s`).

### 5.3 Known platform difference: 32-bit float

The usual MicroPython firmware for the ESP32 uses single-precision (32-bit) floats; CPython uses 64-bit.
The board prints which one it has (`float=32-bit` in the `LISTENING` line).
ETD compares costs in seconds, so in a near-tie the board can choose another elevator than the PC.
Decision (Task 11): the fake ESP (64-bit, the same code) must give a byte-identical `output.csv`;
on the real board the share of equal `ASSIGN` rows is measured and reported, not required to be 100%.
Measured on 2026-12-22: 100% on all four files, 227 requests (`docs/esp32_results.md` §6).
The run stays valid either way: the simulator checks every `Response` and moves the elevator by its own copy of the plan (§7.3).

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
| `data` | dict | `request` for a request; `elevator_id` and `version` for an elevator event |

When an elevator's plan changes, its pending event may no longer be valid.
Each elevator counts a `version`; an event with an older version is skipped when popped (lazy deletion).

### 7.2 `EventQueue`

| Method | Parameters | Returns | Description |
|---|---|---|---|
| `push(event)` | `Event` | None | Adds an event |
| `pop()` | – | `Event` | Removes and returns the earliest event; equal times keep insertion order |
| `is_empty()` | – | bool | – |

### 7.3 `ElevatorSim` – internal

The elevator as it really behaves in the simulation.

It follows a mirror of the allocator's model: its own `ElevatorModel`,
given the same inputs as the allocator's model gets.
So the elevator follows the plan the allocator computed, also with `RemoteAllocator`,
which returns only an `elevator_id`.

| Input | Allocator's model | Mirror |
|---|---|---|
| A request arrives | `advance(t)` of the eligible elevators, then insertion | Same `advance(t)`, then `routing.route(plan, request)` |
| Doors closed | `sync(state)` | `sync(state)` with the same report |

The mirror predicts boarding with the mean time; the simulation samples it.
Reports correct the difference, and only reports remove stops (`allocation_method.md` §7.1).

| Attribute | Type | Description |
|---|---|---|
| `spec` | `ElevatorSpec` | Static data |
| `floor` | int | The floor it is at, or last departed from |
| `status` | `IDLE`, `MOVING`, `DOORS` | Current activity; `DOORS` covers opening, open and closing |
| `plan` | `ElevatorModel` | The mirror; `plan.stops` is the route, `plan.stops[0]` the next or current stop |
| `onboard` | list of `Request` | Passengers inside |
| `waiting` | dict id → `Request` | Assigned here, not yet on board |
| `departed_at`, `target` | float, int | When it left `floor`, and where it is going (`MOVING`) |
| `opened_at` | float or None | When the doors opened at the current stop |
| `version` | int | For lazy deletion of stale events |

| Method | Parameters | Returns | Description |
|---|---|---|---|
| `assign(request, routing, now, rng)` | `Request`, `RoutingPolicy`, float, `random.Random` | (events, rows) | Commits the routing policy's plan; departs if idle, changes target if moving (R3 allows only reachable floors) |
| `arrive(now)` | float | `Event` | At the target floor; doors open after `door_open_s` |
| `open_doors(now, rng)` | float, `random.Random` | (`Event`, rows) | Drops off, then boards; one sampled boarding time per passenger; a passenger who does not fit is left behind |
| `close_doors(now)` | float | (`ElevatorState`, list of `Request`) | The report, and the passengers left behind (removed from the plan) |
| `after_report(state, now)` | `ElevatorState`, float | list of `Event` | Syncs the mirror with the report just sent; departs or becomes idle |
| `next_stop()` | – | int or None | Floor of the next or current stop |
| `to_state(time_s)` | float | `ElevatorState` | Report in contract form: `queue` is the stops after the current one; while moving, `floor` is the last floor passed; `persons` is the count inside; no `load_kg` (the contract has no passenger weight) |
| `idle()` | – | bool | Stopped, no stops planned |
| `parking()` | – | bool | The plan holds a parking stop |
| `ready_at(lobby)` | int | bool | Idle at the lobby, or on the way to park there (§7.8) |
| `park_state(lobby, now)` | int, float | `ElevatorState` | The report that sends this idle, empty elevator to park: `queue = [lobby]` |

Parking stop (§7.8): a stop with no pickups and no dropoffs.
It enters the plan only from a parking report, as an unplanned floor in `ElevatorModel.sync`.

| Situation | Behaviour |
|---|---|
| Arrival at a parking stop | No door cycle: `DOORS_CLOSED` at the arrival time, then the usual report. The elevator parks (nothing else planned) or turns around. It is always empty there; otherwise `RuntimeError` |
| A request is merged into that stop at the same instant | The closing without doors becomes stale; the doors open after `door_open_s` |
| Doors close at any stop | Parking stops after the current one are dropped before the report (soft stop) |

### 7.4 `Simulator`

| Method | Parameters | Returns | Description |
|---|---|---|---|
| `__init__(config, requests, allocator, parking=False)` | `SimulationConfig`, list of `Request`, `Allocator`, bool | – | Checks every request (below); creates one `ElevatorSim` per elevator; takes `allocator.routing_policy()`; seeds its own `random.Random` with `config.seed`. With `parking`, creates a `ParkingPolicy` (§7.8); `ValueError` if the building has no `lobby_floor` |
| `add_listener(listener)` | `SimulationListener` | None | Registers an observer |
| `run()` | – | list of `OutputRow` | Processes events until all passengers arrive. Runs once |

| Attribute | Type | Description |
|---|---|---|
| `reissued` | dict new id → original id | Requests the simulator created for passengers who found the elevator full, e.g. `{"R7-r1": "R7"}`. Used by the metrics |
| `allocation_times_s` | list of float | Wall-clock seconds of every `allocator.allocate` call (`time.perf_counter`), re-requests included. Measured, so it differs between runs; never in `output.csv`. With `RemoteAllocator` it includes the communication |
| `parking_moves` | list of (float, str) | Every parking move as `(time_s, elevator_id)`; empty without parking |

Behaviour notes:

| Situation | Behaviour |
|---|---|
| Construction | Fails with `ValueError` if any request has a duplicate id, an invalid time, `src == dst`, or no elevator serving both floors. Nothing is simulated |
| Start of `run` | Sends every elevator's state at `t = 0` (idle at `initial_floor`) to the allocator and the mirror |
| Request arrival | Calls `allocator.allocate`; checks the `Response` (same `request_id`; the elevator exists and serves both floors, contract §13 rule 8), else `ValueError`; records `ASSIGN`; assigns the elevator |
| Doors opened | Passengers alight (`DROPOFF`) and board (`PICKUP`); boarding times sampled from `BoardingTime` |
| A request merged into a stop whose doors are open | Possible only at the same instant; the passenger boards then, and the doors close later |
| Doors finish closing at a stop | Sends `allocator.update(elevator.to_state(t))`: `time_s` = free to leave, `floor` = this stop, `queue` = remaining stops |
| Elevator full at pickup | At doors closed, after the report, the passenger issues a new `Request` at that time, id `<original>-r<n>` (`R7-r1`, `R7-r2`). An id that already exists is a `ValueError`; more than 100 re-requests of one passenger is a `RuntimeError` |
| End of `run` | `RuntimeError` if any passenger was not delivered |
| Parking on, after each request and each doors-closed | Original requests (not re-requests) enter the policy's window; the elevators the policy chooses get a parking report (§7.8) |

With ETD, an elevator is never full at a pickup: rule R5 and the exact `persons` reports prevent it.
The full-elevator path is still required by the contract; tests create the case with a routing policy that ignores capacity.

### 7.5 `SimulationListener` – interface

| Method | Parameters | Returns | Description |
|---|---|---|---|
| `on_event(event, snapshot)` | `Event`, list of `ElevatorState` | None | Called after every processed event |

### 7.6 `Metrics` – `src/simulator/metrics.py` (PC only)

| Method | Parameters | Returns | Description |
|---|---|---|---|
| `compute(rows, reissued=None, allocation_times_s=None)` | list of `OutputRow`, dict or None, list of float or None | dict | Static method. The metrics below. `ValueError` if the rows are invalid or do not match `reissued` |

| Key | Value |
|---|---|
| `passengers` | Number of passengers (a passenger who re-requested counts once) |
| `full_car_events` | Number of requests that found the elevator full (rows with `ASSIGN` only) |
| `waiting_s`, `travel_s`, `total_s` | `mean`, `p50`, `p90`, `p95`, `max`; all `None` with no passengers |
| `objective_j_s` | `J`, the sum of total times |
| `allocation_ms` | `count`, `mean`, `max` of `allocation_times_s`, in milliseconds; `None` if not given |

Percentiles are nearest-rank: always one of the measured values.

Full elevator (open item 5).
With `reissued` (from `Simulator.reissued`), a passenger is timed from the `ASSIGN` of the original request
to the `PICKUP` and `DROPOFF` of the re-request that was served.
Example: `R2` assigned at 0.00, left behind; `R2-r1` assigned at 5.70, picked up at 31.23, dropped at 45.85:
waiting 31.23, travel 14.62, total 45.85.

With `reissued=None` (an `output.csv` file, whose format has no link, for example another group's),
every request is a passenger of its own, and an `ASSIGN`-only request counts as a full-car event.
The link is never guessed from the shape of an id.

### 7.7 Command line – `python -m src.simulator`

| Command | Description |
|---|---|
| `run --allocator etd\|fcfs\|scan --requests F --out O [--parking on\|off]` | One run; writes `output.csv`, prints the metrics |
| `compare --requests F` | Every allocator on the same file; writes `output_<allocator>.csv` and `comparison.md` in `--out-dir` |
| `compare --seeds N [--duration --rate --profile]` | For seeds `config.seed` to `config.seed + N - 1`: generates `requests_seed<s>.csv`, runs every allocator with that seed. The table shows the mean over the seeds, and the number of wins: runs where the allocator had the lowest mean total time (a tie counts for each) |
| `metrics O` | The metrics of any `output.csv`, without re-request links |
| `run --allocator remote --host H [--port 5050] [--timeout 5]` | The same run with ETD on the ESP32 (or the fake ESP) through `RemoteAllocator` (§4). After the metrics it prints the round-trip time on the PC (count, mean, p95, max). `remote` is not part of `compare` |

`run` and `compare` take `--parking on|off` (§7.8); the default is `off`, so earlier results are reproduced exactly.

### 7.8 Idle parking at the lobby – `src/simulator/parking.py` (step 8.7)

A simulator policy, not an allocator feature (CLAUDE.md open item 3, option A).
The contract and `output.csv` do not change. It applies equally to ETD, SCAN and FCFS.

`ParkingPolicy(lobby_floor)`:

| Method | Parameters | Returns | Description |
|---|---|---|---|
| `observe(request)` | `Request` | None | Adds an original request to the window; re-requests are not counted (same passenger) |
| `lobby_heavy(now)` | float | bool | The window `(now − WINDOW_S, now]` has at least `MIN_REQUESTS` requests and more than `LOBBY_SHARE` of them start at `lobby_floor` |
| `choose(elevators, now)` | list of `ElevatorSim`, float | list of `ElevatorSim` | If lobby-heavy: idle elevators that serve the lobby and are not there, nearest first (equal travel times keep the building order), so that at most `MAX_READY_AT_LOBBY` are ready there |

| Constant | Value | Meaning |
|---|---|---|
| `WINDOW_S` | 600 | Sliding window: the last 10 minutes of requests |
| `LOBBY_SHARE` | 0.5 | "Most": strictly more than half start at the lobby |
| `MIN_REQUESTS` | 10 | Fewer requests in the window: no decision, no parking |
| `MAX_READY_AT_LOBBY` | 1 | Elevators idle at the lobby or on the way to park there |

When: after every request arrival, and after every doors-closed (an elevator may have just become idle).

How the allocator learns about it: the simulator sends `park_state`, an ordinary `ElevatorState`
with `queue = [lobby_floor]`, to the allocator and to the mirror.
Both models hold the same empty stop, so they stay equal.

Soft stop, cancelled late:
if the parking elevator gets a request, both models plan around the parking stop.
At the next doors-closed, the simulator drops every parking stop after the current one,
and that report cancels it for the allocator as well.
Example: E1 leaves floor 5 to park at 0, and a call from 3 to 9 comes.
The plan is `[3, 9, 0]`; at the doors-closed at 3 the report is `queue = [9]`, and E1 never goes to 0.

Rules that hold (tested):

- The elevator reaches a parking stop only while empty: a passenger boards at a stop whose doors-closed cancels it.
- At a parking stop the doors stay closed: it parks, or it turns around.
  A turn-around happens when a call comes from behind while the elevator is going down to park:
  it cannot reverse in mid-shaft (rule R3), so it stops at the lobby, doors closed, and comes back.
- Only elevators that serve `lobby_floor` park.

Known limitation (possible future improvement).
The contract allows reports while moving (`floor` = last floor passed),
but `ElevatorModel.sync` reads every report as "doors closed, free to leave `floor` at `time_s`".
A report sent while moving would make the model restart the trip from rest.
So the cancel waits for the next doors-closed, and until then the allocator's estimates include one
door cycle at the parking stop, which does not happen.
An in-motion `sync` (the model continues the current trip from the reported position)
would allow an immediate cancel and a turn-around at the nearest floor where the elevator can still stop.
It is not done, so the allocator, which also runs on the ESP32, stays unchanged.

---

## 8. Package `src/gui`

PC only; uses `pygame-ce` (only APIs that also exist in `pygame`).
pygame is imported only inside `src/gui`, and only by the drawing modules,
so the simulator, the allocators and all non-GUI tests run without it.

Approach: record, then replay.
`Simulator.run()` takes well under a second, so the view records the whole run as an observer,
then plays the recording on its own clock. Nothing in `src/simulator` knows about the GUI.
Every frame is a pure function of the simulated time `t`, so the animation is the same at every speed and on every run.

| Module | Contents | pygame |
|---|---|---|
| `constants.py` | Colors, sizes, fonts, named thresholds | No |
| `trace.py` | `MotionTrace`, `TraceRecorder`, `build_replay_traces` | No |
| `view_model.py` | `ViewModel`, `Frame`: what is visible at `t` | No |
| `layout.py` | `BuildingLayout`, `landing_doors`: geometry from the configuration | No |
| `view.py` | `SimulationView`, `run_live`, `check_replay_inputs` | Only when drawing |
| `draw_building.py`, `draw_elevator.py`, `draw_people.py`, `hud.py`, `text.py`, `sprites.py` | Drawing | Yes |
| `app.py`, `__main__.py` | Window, clock, keys; command line | Yes |

### 8.1 `SimulationView(SimulationListener)`

| Method | Parameters | Returns | Description |
|---|---|---|---|
| `__init__(building, algorithm="replay")` | `Building`, str | – | One building on screen; its name and color come from the algorithm |
| `watch_rows(rows)` | the simulator's list of `OutputRow` | None | Its length is read after every event, so each row is tied to the event that wrote it |
| `on_event(event, snapshot)` | `Event`, list of `ElevatorState` | None | Hands the event to its `TraceRecorder`; notes the rows written so far |
| `finish(rows, reissued)` | list of `OutputRow`, dict | None | After `Simulator.run`: builds the `ViewModel` from the recording |
| `replay(rows)` | list of `OutputRow` | int | Builds the `ViewModel` from `output.csv` rows alone; returns the timing conflicts |
| `frame(t, step=None)` | float, int or None | `Frame` | What to draw at the cursor `(t, step)` (§8.3) |

`run_live(config, requests, algorithm, parking=False, allocator=None)` runs a `Simulator` with a `SimulationView`
as its listener (and `watch_rows(simulator.rows)`) and returns the finished view.
`allocator` replaces the local allocator of `algorithm`; the remote option below passes a `RemoteAllocator`.

Remote allocator (Task 11), single mode only:

```
python -m src.gui --mode single --allocator remote --host H [--port 5050] [--timeout 5]
```

`__main__.run_remote` builds the same `WifiTransport` and `RemoteAllocator` as `python -m src.simulator run
--allocator remote` (§4, §7.7), with the configuration file's content (`io.load_config_data`), and calls `run_live`.
The whole run is simulated first, every decision made by the ESP32, and the window then animates it.
The panel is named "ETD on ESP32", in ETD's color. After the run it prints the round-trip line of the command line.
`--allocator remote` in race or replay mode, or without `--host`, is a usage error; a `CommError` is reported
as `error: ...` with exit code 1, like any other error of the GUI command.

### 8.2 `MotionTrace`, `TraceRecorder(SimulationListener)`, `build_replay_traces`

A `MotionTrace` is one elevator's history as segments:

| Segment | Attributes | Position |
|---|---|---|
| `Move` | `from_floor`, `t_depart`, `targets` (time, floor), `t_end` | `from + direction * spec.motion_at(distance, t - t_depart)`; a retarget keeps `t_depart`, as `ElevatorSim._retarget` does |
| `DoorStop` | `floor`, `t_arrive`, `t_opened`, `t_close_start`, `t_closed` | At `floor`; doors open over `door_open_s`, close over `door_close_s`, eased |

Between segments the elevator is idle, doors closed.
Queries: `position(t)`, `display_floor(t)` (last floor passed, as `ElevatorState.floor`), `direction(t)`, `moving(t)`, `openness(t)`, `find_stop(floor, t)`.

`TraceRecorder` builds the traces from events and the contract fields of the snapshots only:

| Input | Effect |
|---|---|
| Stopped elevator, `queue` not empty | Departs to `queue[0]` |
| Moving elevator, `queue[0]` changed | Retarget |
| `ELEVATOR_ARRIVAL` | Arrives at the snapshot's `floor` |
| `DOORS_OPENED`, `DOORS_CLOSED` | Door times; closing starts `door_close_s` before closed |

So every move the simulator makes is drawn, also one with no `output.csv` row (step 8.7, parking).
A stop whose doors closed without opening (a parking stop, §7.8) is drawn with the doors closed;
it has no rows, so `find_stop` skips it.
`run_live(config, requests, algorithm, parking=False)` and `python -m src.gui --parking on`
draw parking in race and single modes; replay shows an `output.csv` as it is.

`build_replay_traces(building, rows)` returns `(traces, conflicts)`.
Each elevator's stops are the distinct `(time, floor)` of its `PICKUP` and `DROPOFF` rows.
Working backwards from each door opening with the configuration's motion model:
arrival = opened − `door_open_s`, departure = arrival − `travel_time`.
A file made with another motion model can need a departure before the previous doors opened:
it is clamped, counted, printed, and shown in the top bar. A row for an unknown elevator, or a floor the elevator does not serve, is a `ValueError`.

### 8.3 `ViewModel`

| Method | Parameters | Returns | Description |
|---|---|---|---|
| `__init__(building, traces, rows, reissued, events)` | – | – | `reissued=None` when links are unknown (an `output.csv` file); `events`: live only, `(time_s, rows written so far)` after every simulator event, `None` in replay |
| `frame(t, step=None)` | float, int or None | `Frame` | Elevators, waiting and walking passengers, keypads, delivered and mean times so far, at the cursor `(t, step)` |
| `final_metrics()` | – | dict | `Metrics.compute(rows, reissued)` |
| `next_step(t, step=None)` | float, int or None | `(t, step)` or None | The cursor one event later, for stepping when paused |

The cursor `(t, step)`: several simulator events can happen at one instant (a request that arrives
exactly when doors open), each leaving its own state. `step=None` is the state after every event at `t`
(playing); `step=j` is the state after event `j` only (stepping, one event per press; in race mode,
every view whose next event is the earliest one moves). Each row belongs to the event that wrote it,
and the row-based details below count rows with `(time, event) ≤ cursor`. Replay has no events:
each distinct time of a row or a trace segment is one step.

Every visible detail maps to the model:

| Detail | Source |
|---|---|
| Car position, pulley angle, counterweight | `MotionTrace.position`; pulley angle = position × `PULLEY_RAD_PER_FLOOR`; counterweight fraction = 1 − car fraction |
| Floor display | `display_floor(t)` and direction |
| Car and landing doors | `openness(t)`; landing doors are drawn only on floors the elevator serves (`landing_doors`) |
| Persons in the car | Rows with `PICKUP ≤ cursor < DROPOFF`; equals the snapshot's `persons` at every event, also between events at one instant (tested) |
| Keypad screen | The latest `ASSIGN` at that floor, for `KEYPAD_SHOW_S` |
| Walking in and out | Inside the stop's real boarding window (doors open to start of closing), split equally between passengers leaving (first) and boarding |
| Delivered | `DROPOFF` rows ≤ cursor |

Named thresholds (`constants.py`): bubble amber from `WAIT_AMBER_S` = 30 s, red from `WAIT_RED_S` = 60 s;
simplified drawing below `LOD_FLOOR_PX` = 40 px per floor (no mirror, handrail or highlight stripes;
floor displays only at the lobby and at the car's current floor); scrolling below `MIN_FLOOR_PX` = 22 px.
A standing person is `PERSON_FLOOR_FRACTION` = 0.7 of the floor height; no text is smaller than `FONT_MIN` = 12 px.

### 8.4 Window, zoom and controls (`app.py`, `layout.py`)

| Feature | Behaviour |
|---|---|
| Window size | `fit_window`: 90% of the screen's width and height after the taskbar, never larger than the screen; `--width` / `--height` override |
| Zoom | Z / X or Ctrl + wheel: floor height × or ÷ 1.25, from the fit (zoom 1) up to 8×; the floor in the middle stays in place |
| Scroll | Wheel; Shift + wheel sideways. Many elevators shrink the shafts to `SHAFT_MIN_W`, then the building scrolls sideways |
| Race mode | All buildings share one zoom and one scroll |
| Start | The lobby floor (from the configuration) is centered in view |
| Follow (F) | Scrolls smoothly towards the mean floor of moving cars (weighted by riders) and waiting people; scrolling by hand turns it off |
| Buttons | Bottom bar, never over a building: Pause/Play, Slower, Faster, Step (when paused), Restart; the speed label |
| Speeds | x0.1, x0.25, x0.5, x1, x2, x4, x8, x16; starting speed x1 with `--demo`, x4 otherwise |

The demo building (`config/demo.config.json`, `data/requests_demo.csv`, `--demo`) is for visualization only;
all metrics and conclusions use `config/example.config.json`.

### 8.5 Sprites

Kenney "Toon Characters" (CC0), the 4 human characters, poses `idle` and `walk0..walk7` from `PNG/Poses`.
A passenger's character is `sum(bytes(request_id)) mod 4`, the same in every replay.
Images are loaded and scaled once; a missing file is drawn as a vector person.

---

## 9. Design Patterns Summary

| Pattern | Where |
|---|---|
| Strategy | `Allocator` with `ETDAllocator`, `RemoteAllocator`, `FCFSAllocator` and `ScanAllocator`; `RoutingPolicy` with `BestInsertionRouting`, `FCFSRouting` and `ScanRouting` |
| Template method | `EarliestPickupAllocator` fixes the choice of elevator; each subclass supplies its routing policy |
| Proxy | `RemoteAllocator` represents the allocator on the ESP32 |
| Observer | `SimulationListener` and `SimulationView` |
| Dependency Inversion | `Simulator` depends on `Allocator`, not on an implementation |
| Factory method | `from_json` and `from_dict` class methods |
