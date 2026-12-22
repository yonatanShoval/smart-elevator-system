"""One elevator as it really behaves in the simulation (low_level_design.md 7.3).

The elevator follows a mirror of the allocator's model: an ElevatorModel that
gets the same inputs as the allocator's own model (advance before each
allocation, the routing policy's plan after assignment, sync after each state
report). So with a local or a remote ETD allocator, the plan the elevator
follows is the plan the allocator computed.

The simulator reports every elevator at t=0 and at every doors-closed, so the
models remove a stop only when it has really ended; plan.stops[0] is always
the stop the elevator is heading to, or serving.

Parking (step 8.7): a stop with no pickups and no dropoffs is a parking stop.
It comes only from a parking report (park_state). It is soft: at every
doors-closed, the parking stops after the current one are dropped, so the
report cancels them. The elevator reaches a parking stop only while it is
empty, and stops there with the doors closed: it parks, or turns around.
"""

import math

from src.algorithm.elevator_model import EPS, ElevatorModel
from src.models.messages import ElevatorState, OutputRow
from src.simulator.events import DOORS_CLOSED, DOORS_OPENED, ELEVATOR_ARRIVAL, Event

IDLE = "IDLE"
MOVING = "MOVING"
DOORS = "DOORS"


class ElevatorSim:
    """The simulated elevator.

    floor        -- the floor it is at, or last departed from
    status       -- IDLE, MOVING or DOORS (stopped at a floor: opening, open or closing)
    plan         -- mirror of the allocator's ElevatorModel; plan.stops is the route
    onboard      -- Requests inside, in boarding order
    waiting      -- Requests assigned here and not yet on board, by id
    departed_at  -- when it left floor (MOVING)
    target       -- the floor it is moving to (MOVING)
    opened_at    -- when the doors opened at the current stop; None before that
    version      -- elevator events with an older version are stale (lazy deletion)
    left_behind  -- Requests that found the elevator full at the current stop
    """

    def __init__(self, spec):
        self.spec = spec
        self.floor = spec.initial_floor
        self.status = IDLE
        self.plan = ElevatorModel(spec)
        self.onboard = []
        self.waiting = {}
        self.departed_at = 0.0
        self.target = None
        self.opened_at = None
        self.version = 0
        self.left_behind = []
        self._close_at = None
        self._doorless = False

    def next_stop(self):
        """The floor of the next (or current) stop, or None if there is none."""
        return self.plan.stops[0].floor if self.plan.stops else None

    # ---- parking ----

    def idle(self):
        """Stopped with no plan: no stops and nobody inside."""
        return self.status == IDLE and not self.plan.stops

    def parking(self):
        """True while the plan holds a parking stop (a stop with nobody to serve)."""
        return any(_empty(s) for s in self.plan.stops)

    def ready_at(self, lobby):
        """Idle at the lobby, or on the way to park there."""
        return (self.idle() and self.floor == lobby) or self.parking()

    def park_state(self, lobby, now):
        """The report that sends this idle elevator to park at the lobby.

        The caller sends it to the allocator and then to after_report, as any
        report; both models then hold one empty stop at the lobby.
        """
        if not self.idle() or self.onboard:
            raise RuntimeError("elevator {}: only an idle, empty elevator can park".format(
                self.spec.id))
        return ElevatorState(self.spec.id, now, self.floor, [lobby], persons=0)

    # ---- reports ----

    def to_state(self, time_s):
        """ElevatorState in contract form.

        queue is the stops after the current one; while moving, floor is the last floor passed.
        """
        floor = self.floor
        if self.status == MOVING:
            distance = abs(self.target - self.floor)
            travelled = self.spec.motion_at(distance, time_s - self.departed_at)[0]
            direction = (self.target > self.floor) - (self.target < self.floor)
            floor = self.floor + direction * int(math.floor(travelled + EPS))
        stops = self.plan.stops[1:] if self.status == DOORS else self.plan.stops
        return ElevatorState(self.spec.id, time_s, floor, [s.floor for s in stops],
                             persons=len(self.onboard))

    # ---- assignment ----

    def assign(self, request, routing, now, rng):
        """Take a request assigned to this elevator. Returns (events, rows) to record.

        The caller has advanced the plan to now, as the allocator did.
        """
        self.plan.commit(routing.route(self.plan, request))
        self.waiting[request.request_id] = request
        first = self.next_stop()
        if self.status == IDLE:
            return [self._depart(now)], []
        if self.status == MOVING and first != self.target:
            return [self._retarget(now)], []
        if self.status == DOORS and self.opened_at is None and first != self.floor:
            # Only possible at the very moment of a zero-distance arrival: nothing moved yet.
            return [self._depart(now)], []
        if self.status == DOORS and self._doorless and not _empty(self.plan.stops[0]):
            # Arrived at a parking stop at this very instant, and now someone is to be
            # served here: the doors open after all (the closing without doors is stale).
            self._doorless = False
            return [self._schedule(DOORS_OPENED, now + self.spec.door_open_s)], []
        if self.status == DOORS and self.opened_at is not None \
                and request.request_id in self.plan.stops[0].pickups:
            # Merged into the stop whose doors are open (same instant): board now.
            rows, seconds = self._board([request], now, rng)
            return [self._schedule(DOORS_CLOSED, self._close_at + seconds)], rows
        return [], []

    # ---- movement ----

    def _schedule(self, kind, time_s):
        self.version += 1
        if kind == DOORS_CLOSED:
            self._close_at = time_s
        return Event(time_s, kind, {"elevator_id": self.spec.id, "version": self.version})

    def _depart(self, now):
        self.status = MOVING
        self.departed_at = now
        self.opened_at = None
        self.target = self.next_stop()
        return self._schedule(ELEVATOR_ARRIVAL, now + self.spec.travel_time(self.floor, self.target))

    def _retarget(self, now):
        """The first stop changed while moving (rule R3 allows only floors it can still brake for)."""
        self.target = self.next_stop()
        arrival = self.departed_at + self.spec.travel_time(self.floor, self.target)
        if arrival < now - EPS:
            raise RuntimeError(
                "elevator {}: cannot stop at floor {} any more".format(self.spec.id, self.target)
            )
        return self._schedule(ELEVATOR_ARRIVAL, arrival)

    def arrive(self, now):
        """Reached the target floor; the doors start opening. Returns the next event."""
        if self.next_stop() != self.target:
            raise RuntimeError("elevator {}: arrived at {}, but the next stop is {}".format(
                self.spec.id, self.target, self.next_stop()))
        self.floor = self.target
        self.status = DOORS
        self.opened_at = None
        self.left_behind = []
        if _empty(self.plan.stops[0]):
            # A parking stop: park, or turn around. Nobody to serve, so no door cycle.
            if self.onboard:
                raise RuntimeError("elevator {}: at a parking stop with passengers inside".format(
                    self.spec.id))
            self._doorless = True
            return self._schedule(DOORS_CLOSED, now)
        self._doorless = False
        return self._schedule(DOORS_OPENED, now + self.spec.door_open_s)

    # ---- doors ----

    def open_doors(self, now, rng):
        """Passengers alight, then board. Returns (DOORS_CLOSED event, rows)."""
        stop = self.plan.stops[0]
        if stop.floor != self.floor:
            raise RuntimeError("elevator {}: doors open at {}, but the stop is at {}".format(
                self.spec.id, self.floor, stop.floor))
        self.opened_at = now
        leaving = [r for r in self.onboard if r.request_id in stop.dropoffs]
        self.onboard = [r for r in self.onboard if r.request_id not in stop.dropoffs]
        rows = [self._row(r, now, "DROPOFF") for r in leaving]
        dwell = sum(self.spec.boarding.sample(rng) for _ in leaving)
        boarding = [self.waiting[rid] for rid in stop.pickups if rid in self.waiting]
        boarded_rows, seconds = self._board(boarding, now, rng)
        rows.extend(boarded_rows)
        return self._schedule(DOORS_CLOSED, now + dwell + seconds + self.spec.door_close_s), rows

    def _board(self, requests, now, rng):
        """Board the passengers that fit; the rest are left behind. Returns (rows, seconds)."""
        rows = []
        seconds = 0.0
        for request in requests:
            del self.waiting[request.request_id]
            if len(self.onboard) >= self.spec.max_persons:
                self.left_behind.append(request)
                continue
            self.onboard.append(request)
            rows.append(self._row(request, now, "PICKUP"))
            seconds += self.spec.boarding.sample(rng)
        return rows, seconds

    def close_doors(self, now):
        """Doors closed. Returns (state report, passengers left behind).

        Left-behind passengers are removed from the plan; a later stop left with
        no passenger is dropped, so the report does not send the elevator there.
        Parking stops after this one are dropped too: the report cancels them.
        """
        self._doorless = False
        self.plan.stops = self.plan.stops[:1] + [s for s in self.plan.stops[1:] if not _empty(s)]
        left = self.left_behind
        self.left_behind = []
        gone = set(r.request_id for r in left)
        if gone:
            kept = []
            for i, stop in enumerate(self.plan.stops):
                had = stop.pickups or stop.dropoffs
                stop.pickups = [rid for rid in stop.pickups if rid not in gone]
                stop.dropoffs = [rid for rid in stop.dropoffs if rid not in gone]
                if i == 0 or not had or stop.pickups or stop.dropoffs:
                    kept.append(stop)
            self.plan.stops = kept
        return self.to_state(now), left

    def after_report(self, state, now):
        """Apply the report just sent to the allocator to the mirror, then move on.

        Returns the next events (a departure, or none if idle).
        """
        self.plan.sync(state)
        self.opened_at = None
        if self.plan.stops:
            return [self._depart(now)]
        self.status = IDLE
        self.target = None
        return []

    def _row(self, request, time_s, event):
        floor = request.dst if event == "DROPOFF" else request.src
        return OutputRow(request.request_id, time_s, request.src, request.dst,
                         self.spec.id, event, floor)


def _empty(stop):
    """A parking stop: nobody boards or alights there."""
    return not (stop.pickups or stop.dropoffs)
