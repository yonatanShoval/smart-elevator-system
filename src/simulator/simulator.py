"""The discrete-event simulation of a building (low_level_design.md 7.4-7.5)."""

import math
import random
import time

from src.models.messages import OutputRow, Request
from src.simulator.elevator_sim import ElevatorSim
from src.simulator.events import (
    DOORS_CLOSED,
    DOORS_OPENED,
    ELEVATOR_ARRIVAL,
    REQUEST_ARRIVAL,
    Event,
    EventQueue,
)
from src.simulator.parking import ParkingPolicy

# A passenger who finds the elevator full this many times in a row stops the run.
MAX_REISSUES = 100


class SimulationListener:
    """Observer of a running simulation, such as the GUI."""

    def on_event(self, event, snapshot):
        """Called after every processed event; snapshot is a list of ElevatorState."""
        raise NotImplementedError


class Simulator:
    """Runs requests through an allocator and simulated elevators; returns output.csv rows.

    reissued maps the id of every request the simulator created (the passenger
    found the elevator full) to the id of the original request, for example
    {"R7-r1": "R7"}.

    allocation_times_s holds the wall-clock seconds of every allocator.allocate
    call, in call order (re-requests included). It is measured, so it differs
    between runs; it never affects the simulation or output.csv.

    With parking=True, idle elevators park at the lobby under up-peak traffic
    (src/simulator/parking.py). parking_moves lists every parking move as
    (time_s, elevator_id).
    """

    def __init__(self, config, requests, allocator, parking=False):
        self.building = config.building
        self.allocator = allocator
        self.routing = allocator.routing_policy()
        self.parking = None
        if parking:
            lobby = self.building.metadata.lobby_floor
            if lobby is None:
                raise ValueError("parking needs lobby_floor in the building metadata")
            self.parking = ParkingPolicy(lobby)
        self.parking_moves = []
        self.rng = random.Random(config.seed)
        self.elevators = {}
        for spec in self.building.elevators:
            self.elevators[spec.id] = ElevatorSim(spec)
        self.requests = list(requests)
        self._check_requests()
        self.reissued = {}
        self.allocation_times_s = []
        self.rows = []
        self._listeners = []
        self._ids = set(r.request_id for r in self.requests)
        self._ran = False

    def _check_requests(self):
        """Fail before the run if any request is invalid or no elevator can serve it."""
        seen = set()
        for r in self.requests:
            if r.request_id in seen:
                raise ValueError("duplicate request_id: {}".format(r.request_id))
            seen.add(r.request_id)
            if not (math.isfinite(r.time_s) and r.time_s >= 0):
                raise ValueError("request {}: invalid time_s {}".format(r.request_id, r.time_s))
            if r.src == r.dst:
                raise ValueError("request {}: src equals dst".format(r.request_id))
            if not self.building.eligible_elevators(r.src, r.dst):
                raise ValueError("request {}: no elevator serves both floor {} and floor {}".format(
                    r.request_id, r.src, r.dst))

    def add_listener(self, listener):
        self._listeners.append(listener)

    def run(self):
        """Process all events; return the output rows in the order they happened."""
        if self._ran:
            raise RuntimeError("a Simulator runs only once")
        self._ran = True
        # The starting state (contract section 7: idle at initial_floor, doors closed).
        # From this report on, the models remove a stop only when a report says it ended.
        for elevator in self.elevators.values():
            state = elevator.to_state(0.0)
            self.allocator.update(state)
            elevator.after_report(state, 0.0)
        queue = EventQueue()
        for r in self.requests:
            queue.push(Event(r.time_s, REQUEST_ARRIVAL, {"request": r}))
        while not queue.is_empty():
            event = queue.pop()
            if event.kind != REQUEST_ARRIVAL:
                elevator = self.elevators[event.data["elevator_id"]]
                if event.data["version"] != elevator.version:
                    continue  # stale: the elevator's plan changed after it was scheduled
            for new_event in self._handle(event):
                queue.push(new_event)
            snapshot = [e.to_state(event.time_s) for e in self.elevators.values()]
            for listener in self._listeners:
                listener.on_event(event, snapshot)
        self._check_finished()
        return self.rows

    def _handle(self, event):
        t = event.time_s
        if event.kind == REQUEST_ARRIVAL:
            return self._on_request(event.data["request"], t)
        elevator = self.elevators[event.data["elevator_id"]]
        if event.kind == ELEVATOR_ARRIVAL:
            return [elevator.arrive(t)]
        if event.kind == DOORS_OPENED:
            closed, rows = elevator.open_doors(t, self.rng)
            self.rows.extend(rows)
            return [closed]
        if event.kind == DOORS_CLOSED:
            return self._on_doors_closed(elevator, t)
        raise ValueError("unknown event kind: {}".format(event.kind))

    def _on_request(self, request, t):
        started = time.perf_counter()
        response = self.allocator.allocate(request)
        self.allocation_times_s.append(time.perf_counter() - started)
        elevator = self._checked_elevator(request, response)
        self.rows.append(OutputRow(request.request_id, t, request.src, request.dst,
                                   elevator.spec.id, "ASSIGN", request.src))
        for spec in self.building.eligible_elevators(request.src, request.dst):
            self.elevators[spec.id].plan.advance(t)  # as ETDAllocator.allocate does
        events, rows = elevator.assign(request, self.routing, t, self.rng)
        self.rows.extend(rows)
        if self.parking is not None:
            if request.request_id not in self.reissued:
                self.parking.observe(request)
            events.extend(self._park_idle(t))
        return events

    def _checked_elevator(self, request, response):
        """The elevator of a Response, after checking it (contract section 13, rule 8)."""
        if response.request_id != request.request_id:
            raise ValueError("response for {} answers request {}".format(
                response.request_id, request.request_id))
        elevator = self.elevators.get(response.elevator_id)
        if elevator is None:
            raise ValueError("request {}: unknown elevator {}".format(
                request.request_id, response.elevator_id))
        if not (elevator.spec.serves(request.src) and elevator.spec.serves(request.dst)):
            raise ValueError("request {}: elevator {} does not serve both floor {} and floor {}".format(
                request.request_id, response.elevator_id, request.src, request.dst))
        return elevator

    def _on_doors_closed(self, elevator, t):
        """Report the state, move on, and re-request for passengers left behind."""
        state, left_behind = elevator.close_doors(t)
        self.allocator.update(state)
        events = elevator.after_report(state, t)
        for request in left_behind:
            events.append(Event(t, REQUEST_ARRIVAL, {"request": self._reissue(request, t)}))
        if self.parking is not None:
            events.extend(self._park_idle(t))
        return events

    def _park_idle(self, t):
        """Send idle elevators to park, if the policy says so. Returns their events.

        The parking report goes to the allocator and to the mirror, like any report.
        """
        events = []
        for elevator in self.parking.choose(list(self.elevators.values()), t):
            state = elevator.park_state(self.parking.lobby_floor, t)
            self.allocator.update(state)
            events.extend(elevator.after_report(state, t))
            self.parking_moves.append((t, elevator.spec.id))
        return events

    def _reissue(self, request, t):
        """The new request of a passenger who found the elevator full."""
        original = self.reissued.get(request.request_id, request.request_id)
        count = sum(1 for o in self.reissued.values() if o == original) + 1
        if count > MAX_REISSUES:
            raise RuntimeError("request {}: elevator full {} times".format(original, MAX_REISSUES))
        new_id = "{}-r{}".format(original, count)
        if new_id in self._ids:
            raise ValueError("cannot reissue {}: request_id {} already exists".format(original, new_id))
        self._ids.add(new_id)
        self.reissued[new_id] = original
        return Request(new_id, t, request.src, request.dst)

    def _check_finished(self):
        """Every passenger must have arrived; anything else is a simulator fault."""
        for elevator in self.elevators.values():
            if elevator.onboard or elevator.waiting:
                raise RuntimeError("elevator {}: passengers not delivered: {}".format(
                    elevator.spec.id,
                    [r.request_id for r in elevator.onboard] + list(elevator.waiting)))
