# High-Level Design – Smart Elevator Allocation System

This document addresses Task 3 of the assignment.
It defines the main software components, their responsibilities, and how they connect,
both when the whole system runs on a PC (simulation) and when the allocation algorithm runs on an ESP32 microcontroller.

The problem itself is defined in `problem_definition.md`.
All data formats follow the shared class contract in `CONTRACT.md`.

---

## 1. Design Goals

| Goal | How the design achieves it |
|---|---|
| Same algorithm in simulation and on hardware | One `Allocator` interface with two implementations (Section 4) |
| Compatibility with the rest of the class | Every file and message follows `CONTRACT.md` |
| Fair, repeatable comparisons | All randomness is drawn from the `seed` in the configuration |
| Separation of concerns | Each component has one responsibility and its own package |
| Accurate and efficient simulation | Discrete-event simulation (Section 6) |

---

## 2. Components

| Component | Package | Responsibility | Input | Output |
|---|---|---|---|---|
| Config Loader | `src/models` | Read the configuration and validate it against the contract (schema + rules in contract §13) | `config.json` | `Building` object |
| Request Generator | `src/generator` | Generate a time-ordered list of passenger requests, using the seed | Configuration | `requests.csv` |
| Simulation Engine | `src/simulator` | Advance time, move elevators, board and drop off passengers, report elevator states, record events | Configuration, `requests.csv`, an `Allocator` | Events, `output.csv` |
| Allocator | `src/algorithm` | Decide which elevator serves each request (ETD algorithm) | `Request`, `ElevatorState` | `Response` |
| Communication Layer | `src/comm` | Carry `Request`, `Response` and `ElevatorState` messages between the PC and the ESP32 | Messages | Messages |
| ESP32 Firmware | `esp32` | Receive messages, run the allocator on the controller, send responses | Messages | Messages |
| GUI | `src/gui` | Display the building, elevators and passengers during the run | Simulation events | Visual display |
| Results Analysis | `src/simulator` | Compute waiting, travel and total times from the output | `output.csv` | Metrics |

---

## 3. End-to-End Data Flow

```mermaid
flowchart LR
    CFG[config.json] --> GEN[Request Generator]
    GEN --> REQ[requests.csv]
    CFG --> SIM[Simulation Engine]
    REQ --> SIM
    SIM -- Request / ElevatorState --> ALLOC[Allocator]
    ALLOC -- Response --> SIM
    SIM --> OUT[output.csv]
    SIM --> GUI[GUI]
    OUT --> ANA[Results Analysis]
```

---

## 4. The Allocator Interface

The simulation engine never depends on where the algorithm runs.
It depends only on one interface with two operations, matching the contract messages:

```
allocate(request: Request) -> Response
update(state: ElevatorState) -> None
```

There are two implementations of this interface:

| Implementation | Where the algorithm runs | What it does |
|---|---|---|
| `LocalAllocator` | PC | Runs the ETD algorithm directly |
| `RemoteAllocator` | ESP32 | Sends the message through the communication layer and returns the ESP32's response |

Switching between them changes only which object is created at startup.
The rest of the system is unchanged.

The same interface also holds two baseline allocators, FCFS and SCAN (in its LOOK version),
used only to measure how much ETD gains (`allocation_method.md` §10).

Each allocator also names its routing policy (`routing_policy()`): how an assigned elevator orders its stops.
This is not a message; the simulator uses it on the PC to move each elevator along the plan the allocator computed
(`low_level_design.md` §3.5).

Design patterns used:

```
Strategy Pattern   - interchangeable allocation implementations
Proxy Pattern      - RemoteAllocator stands in for the allocator on the ESP32
Dependency Inversion - the simulator depends on the interface, not on an implementation
```

---

## 5. Deployment Modes

### 5.1 Mode A – Simulation only (PC)

```mermaid
flowchart LR
    subgraph PC
        SIM[Simulation Engine] --> LA[LocalAllocator]
        LA --> SIM
        SIM --> GUI[GUI]
    end
```

Used to develop, test and compare the algorithm on many scenarios.

### 5.2 Mode B – Hardware in the loop (PC + ESP32)

```mermaid
flowchart LR
    subgraph PC
        SIM[Simulation Engine] --> RA[RemoteAllocator]
        RA --> COMM[Communication Layer]
        SIM --> GUI[GUI]
    end
    subgraph ESP32
        FW[Firmware] --> ALG[Allocator - ETD]
        ALG --> FW
    end
    COMM -- Request / ElevatorState --> FW
    FW -- Response --> COMM
    COMM --> RA
    RA --> SIM
```

The PC plays the role of the building; the ESP32 plays the role of the building's dispatch controller.

### 5.3 Verifying the hardware

Running the same configuration and the same `requests.csv` in Mode A and in Mode B
must produce the same assignments in `output.csv`.
Any difference indicates a fault in the ESP32 implementation or in the communication.

---

## 6. Simulation Approach – Discrete-Event Simulation

The simulation engine does not advance time in fixed steps.
It keeps a queue of future events ordered by time, and always jumps directly to the next event.

Main event types:

| Event | Meaning |
|---|---|
| Request arrival | A passenger makes a request; the allocator is called |
| Elevator arrival | An elevator reaches a stop in its queue |
| Doors opened | Passengers alight and board (`PICKUP` / `DROPOFF` recorded) |
| Doors closed | The elevator departs toward its next stop |

Advantages over fixed time steps: exact event times, and no wasted computation while nothing happens.

---

## 7. Communication

| Topic | Decision |
|---|---|
| Messages | `Request`, `Response`, `ElevatorState`, exactly as defined in the contract |
| Encoding | One JSON object per line (JSON Lines) |
| Transport | WiFi, TCP (decided in Task 11). The ESP32 is the server; the PC simulator connects to it as a client. Details: `docs/low_level_design.md` §4–§5 |

Example exchange:

```
PC    -> ESP32 : {"request_id": "R1", "time_s": 3.10, "src": 0, "dst": 7}
ESP32 -> PC    : {"request_id": "R1", "elevator_id": "E1"}
```

---

## 8. Implementation Language

| Part | Language |
|---|---|
| PC components | Python |
| ESP32 firmware | MicroPython |

Using MicroPython on the ESP32 allows the allocation algorithm module to be shared between the PC and the controller,
so both deployment modes run the same algorithm code.

---

## 9. Repository Mapping

```
smart-elevator-system/
├── docs/            design documents and the class contract
├── config/          configuration files
├── data/            requests.csv and output.csv
├── src/
│   ├── models/      domain classes and config loading
│   ├── algorithm/   Allocator interface, LocalAllocator, ETD
│   ├── generator/   request generator
│   ├── simulator/   discrete-event simulation engine, results analysis
│   ├── gui/         graphical display
│   └── comm/        RemoteAllocator and transport
├── esp32/           MicroPython firmware
└── tests/           tests
```
