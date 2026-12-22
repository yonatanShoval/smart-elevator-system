"""Motion timelines of the elevators, for the GUI. Pure: no pygame.

A MotionTrace is the history of one elevator as segments:

    Move      -- from a floor towards a target, departing at t_depart. A retarget
                 keeps t_depart and changes the target, exactly as
                 ElevatorSim._retarget does, so the position is always
                 from + direction * spec.motion_at(distance, t - t_depart).
    DoorStop  -- stopped at a floor: doors opening (t_arrive..t_opened), open,
                 closing (t_close_start..t_closed).

Between segments the elevator is idle at the last floor, doors closed.

Two sources build traces:

    TraceRecorder       -- a SimulationListener: builds them from the simulator's
                           events and snapshots (contract ElevatorState fields only),
                           so every move the simulator makes is drawn, also a move
                           with no output.csv row.
    build_replay_traces -- from output.csv rows only, using the configuration's
                           motion model backwards from each door opening.
"""

import bisect
import math

from src.algorithm.elevator_model import EPS
from src.gui.constants import REPLAY_TOLERANCE_S
from src.simulator.events import DOORS_CLOSED, DOORS_OPENED, ELEVATOR_ARRIVAL, REQUEST_ARRIVAL
from src.simulator.simulator import SimulationListener

INF = float("inf")


def ease(x):
    """Smooth start and stop (smoothstep) of x in [0, 1]."""
    x = min(max(x, 0.0), 1.0)
    return x * x * (3.0 - 2.0 * x)


def _sign(x):
    return (x > 0) - (x < 0)


class Move:
    """A trip from from_floor; targets is [(time the target was set, target floor)]."""

    kind = "move"

    def __init__(self, from_floor, target, t_depart):
        self.from_floor = from_floor
        self.t_depart = t_depart
        self.targets = [(t_depart, target)]
        self.t_end = INF  # arrival time, set when known

    @property
    def start(self):
        return self.t_depart

    @property
    def end(self):
        return self.t_end

    @property
    def target(self):
        """The current (last) target."""
        return self.targets[-1][1]

    def retarget(self, t, target):
        self.targets.append((t, target))

    def target_at(self, t):
        target = self.targets[0][1]
        for since, floor in self.targets:
            if since <= t:
                target = floor
        return target


class DoorStop:
    """A stop at a floor. t_event is the time output rows refer to (doors opened).

    doorless: the doors never opened (a parking stop: park, or turn around).
    Such a stop has no output rows, so find_stop skips it.
    """

    kind = "doors"

    def __init__(self, floor, t_arrive):
        self.floor = floor
        self.t_arrive = t_arrive
        self.t_opened = INF
        self.t_close_start = INF
        self.t_closed = INF
        self.t_event = None
        self.doorless = False

    @property
    def start(self):
        return self.t_arrive

    @property
    def end(self):
        return self.t_closed

    def openness(self, t):
        """0 closed .. 1 fully open, eased."""
        if t < self.t_arrive or t > self.t_closed:
            return 0.0
        if t < self.t_opened:
            duration = self.t_opened - self.t_arrive
            return 1.0 if duration <= 0 else ease((t - self.t_arrive) / duration)
        if t < self.t_close_start:
            return 1.0
        duration = self.t_closed - self.t_close_start
        return 0.0 if duration <= 0 else 1.0 - ease((t - self.t_close_start) / duration)


class MotionTrace:
    """The segments of one elevator, in time order."""

    def __init__(self, spec):
        self.spec = spec
        self.segments = []
        self._starts = []
        self._stops = []
        self._stop_starts = []

    def add(self, segment):
        self.segments.append(segment)

    def remove(self, segment):
        self.segments.remove(segment)

    def finish(self):
        """Index the segments; call once after the last add."""
        self.segments.sort(key=lambda s: s.start)  # stable: equal starts keep their order
        self._starts = [s.start for s in self.segments]
        self._stops = [s for s in self.segments if s.kind == "doors" and not s.doorless]
        # A clamped replay stop can arrive after its row time: index by the earlier one.
        self._stop_starts = [_stop_low(s) for s in self._stops]

    @property
    def end_time(self):
        ends = [s.end for s in self.segments if s.end != INF]
        return max(ends) if ends else 0.0

    def stops(self):
        return list(self._stops)

    # ---- queries at time t ----

    def segment_at(self, t):
        """(segment active at t or None, last segment started at or before t or None)."""
        i = bisect.bisect_right(self._starts, t) - 1
        if i < 0:
            return None, None
        segment = self.segments[i]
        if t <= segment.end:
            return segment, segment
        return None, segment

    def _resting_floor(self, previous):
        if previous is None:
            return self.spec.initial_floor
        return previous.floor if previous.kind == "doors" else previous.target

    def _trip(self, move, t):
        """(floors travelled, speed, direction, distance) of a move at t."""
        target = move.target_at(t)
        distance = abs(target - move.from_floor)
        travelled, speed = self.spec.motion_at(distance, t - move.t_depart)
        return travelled, speed, _sign(target - move.from_floor), distance

    def position(self, t):
        """(floor as a float, signed speed in floors per second)."""
        segment, previous = self.segment_at(t)
        if segment is None or segment.kind == "doors":
            floor = segment.floor if segment is not None else self._resting_floor(previous)
            return float(floor), 0.0
        travelled, speed, direction, _ = self._trip(segment, t)
        return segment.from_floor + direction * travelled, direction * speed

    def display_floor(self, t):
        """The floor a car display shows: the last floor passed, as ElevatorState.floor."""
        segment, previous = self.segment_at(t)
        if segment is None or segment.kind == "doors":
            return segment.floor if segment is not None else self._resting_floor(previous)
        travelled, _, direction, _ = self._trip(segment, t)
        return segment.from_floor + direction * int(math.floor(travelled + EPS))

    def direction(self, t):
        """+1 up, -1 down, 0 stopped."""
        segment, _ = self.segment_at(t)
        if segment is None or segment.kind == "doors":
            return 0
        return _sign(segment.target_at(t) - segment.from_floor)

    def moving(self, t):
        """True strictly inside a trip of non-zero length."""
        segment, _ = self.segment_at(t)
        if segment is None or segment.kind == "doors":
            return False
        _, _, _, distance = self._trip(segment, t)
        return distance > 0 and segment.t_depart < t < segment.t_end

    def stop_at(self, t):
        """The DoorStop active at t, or None."""
        segment, _ = self.segment_at(t)
        return segment if segment is not None and segment.kind == "doors" else None

    def openness(self, t):
        stop = self.stop_at(t)
        return stop.openness(t) if stop is not None else 0.0

    def find_stop(self, floor, t):
        """The DoorStop at floor whose time span (or row time) contains t; None if none."""
        tol = REPLAY_TOLERANCE_S
        i = bisect.bisect_right(self._stop_starts, t + tol)
        for stop in reversed(self._stops[max(0, i - 50):i]):
            if stop.floor != floor:
                continue
            high = max(stop.t_closed, stop.t_event if stop.t_event is not None else stop.t_closed)
            if _stop_low(stop) - tol <= t <= high + tol:
                return stop
        return None


def _stop_low(stop):
    """The earliest time a stop covers: its arrival, or its row time if that is earlier."""
    return min(stop.t_arrive, stop.t_event if stop.t_event is not None else stop.t_arrive)


# ---- live: from simulator events ----

IDLE = "IDLE"
MOVING = "MOVING"
OPENING = "OPENING"
OPEN = "OPEN"


class TraceRecorder(SimulationListener):
    """Builds every elevator's MotionTrace from the simulator's events and snapshots.

    Uses only the event kind, its elevator_id, and the contract fields of the
    snapshot (floor, queue, persons): a stopped elevator departs when its queue
    is not empty; a moving one is retargeted when queue[0] changes; it arrives
    at the snapshot's floor.

    events holds (time_s, kind, elevator_id or None, {elevator_id: (floor, persons)}).
    """

    def __init__(self, building):
        self.building = building
        self.traces = dict((spec.id, MotionTrace(spec)) for spec in building.elevators)
        self.events = []
        self._state = dict((spec.id, IDLE) for spec in building.elevators)
        self._floor = dict((spec.id, spec.initial_floor) for spec in building.elevators)
        self._move = {}
        self._stop = {}
        self._finished = False

    def on_event(self, event, snapshot):
        t = event.time_s
        states = dict((s.elevator_id, s) for s in snapshot)
        elevator_id = None
        if event.kind != REQUEST_ARRIVAL:
            elevator_id = event.data["elevator_id"]
            state = states[elevator_id]
            if event.kind == ELEVATOR_ARRIVAL:
                self._arrive(elevator_id, t, state.floor)
            elif event.kind == DOORS_OPENED:
                self._opened(elevator_id, t)
            elif event.kind == DOORS_CLOSED:
                self._closed(elevator_id, t)
        for spec in self.building.elevators:
            self._follow_queue(spec.id, t, states[spec.id])
        self.events.append((t, event.kind, elevator_id,
                            dict((s.elevator_id, (s.floor, s.persons)) for s in snapshot)))

    def _follow_queue(self, elevator_id, t, state):
        status = self._state[elevator_id]
        if status == IDLE and state.queue:
            move = Move(self._floor[elevator_id], state.queue[0], t)
            self.traces[elevator_id].add(move)
            self._move[elevator_id] = move
            self._state[elevator_id] = MOVING
        elif status == MOVING and state.queue and state.queue[0] != self._move[elevator_id].target:
            self._move[elevator_id].retarget(t, state.queue[0])

    def _arrive(self, elevator_id, t, floor):
        status = self._state[elevator_id]
        trace = self.traces[elevator_id]
        if status == OPENING:
            # A zero-distance arrival left again at the same instant, before its doors
            # opened (ElevatorSim.assign); that DOORS_OPENED became stale.
            abandoned = self._stop[elevator_id]
            trace.remove(abandoned)
            move = Move(abandoned.floor, floor, abandoned.t_arrive)
            trace.add(move)
        elif status == MOVING:
            move = self._move[elevator_id]
        else:
            raise RuntimeError("elevator {}: arrival at {} while {}".format(elevator_id, t, status))
        if move.target != floor:
            raise RuntimeError("elevator {}: arrived at floor {}, but was going to {}".format(
                elevator_id, floor, move.target))
        move.t_end = t
        self._floor[elevator_id] = floor
        stop = DoorStop(floor, t)
        trace.add(stop)
        self._stop[elevator_id] = stop
        self._state[elevator_id] = OPENING

    def _opened(self, elevator_id, t):
        if self._state[elevator_id] != OPENING:
            raise RuntimeError("elevator {}: doors opened at {} while {}".format(
                elevator_id, t, self._state[elevator_id]))
        stop = self._stop[elevator_id]
        stop.t_opened = t
        stop.t_event = t
        self._state[elevator_id] = OPEN

    def _closed(self, elevator_id, t):
        stop = self._stop[elevator_id]
        if self._state[elevator_id] == OPENING:
            # A parking stop (park or turn around): the doors stay closed.
            stop.doorless = True
            stop.t_opened = stop.t_close_start = stop.t_closed = t
            self._state[elevator_id] = IDLE
            return
        if self._state[elevator_id] != OPEN:
            raise RuntimeError("elevator {}: doors closed at {} while {}".format(
                elevator_id, t, self._state[elevator_id]))
        spec = self.traces[elevator_id].spec
        stop.t_closed = t
        stop.t_close_start = max(stop.t_opened, t - spec.door_close_s)
        self._state[elevator_id] = IDLE

    def finish(self):
        """Call after Simulator.run: every elevator must be idle. Returns the traces."""
        if not self._finished:
            for elevator_id, status in self._state.items():
                if status != IDLE:
                    raise RuntimeError("elevator {}: run ended while {}".format(elevator_id, status))
            for trace in self.traces.values():
                trace.finish()
            self._finished = True
        return self.traces

    def event_times(self):
        return sorted(set(e[0] for e in self.events))


# ---- replay: from output.csv rows ----

def build_replay_traces(building, rows):
    """(traces, conflicts) rebuilt from output rows with the configuration's motion model.

    Each elevator's stops are the distinct (time, floor) of its PICKUP and DROPOFF
    rows: the doors opened then. Working backwards: arrival = opened - door_open_s,
    departure = arrival - travel_time(previous floor, floor). The previous stop's
    doors close at the expected dwell (door_open_s is already over; n passengers
    times boarding mean, plus door_close_s), or at the departure if that is earlier.

    A file made with another motion model can need a departure before the previous
    doors opened. That is clamped (depart when they opened; the doors then open on
    arrival) and counted in conflicts, never silently.
    Raises ValueError for a row whose elevator is unknown or does not serve its floor.
    """
    stops_of = dict((spec.id, {}) for spec in building.elevators)
    for row in rows:
        if row.elevator_id not in stops_of:
            raise ValueError("request {}: unknown elevator {}".format(row.request_id, row.elevator_id))
        spec = building.get_elevator(row.elevator_id)
        for floor in (row.src, row.dst):
            if not spec.serves(floor):
                raise ValueError("request {}: elevator {} does not serve floor {}".format(
                    row.request_id, row.elevator_id, floor))
        if row.event in ("PICKUP", "DROPOFF"):
            key = (row.time_s, row.floor)
            stops_of[row.elevator_id][key] = stops_of[row.elevator_id].get(key, 0) + 1
    traces = {}
    conflicts = 0
    for spec in building.elevators:
        trace = MotionTrace(spec)
        floor = spec.initial_floor
        previous = None  # the previous DoorStop and its passenger count
        for (t_open, stop_floor), count in sorted(stops_of[spec.id].items()):
            travel = spec.travel_time(floor, stop_floor)
            depart = t_open - spec.door_open_s - travel
            earliest = previous[0].t_opened if previous is not None else 0.0
            if depart < earliest - REPLAY_TOLERANCE_S:
                conflicts += 1
                depart = earliest
            depart = max(depart, earliest)
            if previous is not None:
                _close(previous[0], previous[1], spec, depart)
            arrive = depart + travel
            if stop_floor != floor:
                move = Move(floor, stop_floor, depart)
                move.t_end = arrive
                trace.add(move)
            stop = DoorStop(stop_floor, arrive)
            stop.t_opened = max(t_open, arrive)
            stop.t_event = t_open
            trace.add(stop)
            previous = (stop, count)
            floor = stop_floor
        if previous is not None:
            _close(previous[0], previous[1], spec, INF)
        trace.finish()
        traces[spec.id] = trace
    return traces, conflicts


def _close(stop, passengers, spec, latest):
    """Close a replayed stop at its expected dwell, or at latest if that is earlier."""
    expected = stop.t_opened + passengers * spec.boarding.mean + spec.door_close_s
    stop.t_closed = max(stop.t_opened, min(expected, latest))
    stop.t_close_start = max(stop.t_opened, stop.t_closed - spec.door_close_s)
