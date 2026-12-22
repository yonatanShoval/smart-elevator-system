"""What the GUI shows at simulated time t. Pure: no pygame, so it is unit-tested.

ViewModel(building, traces, rows, reissued, events) combines:

    traces    -- every elevator's MotionTrace (trace.py): position, doors, display
    rows      -- the output rows: who waits, rides and arrives, and when
    reissued  -- Simulator.reissued (re-request id -> original id), or None when
                 the links are unknown (an output.csv file)
    events    -- live only: (time_s, rows written so far) after every simulator
                 event, in the order processed; None for an output.csv file

frame(t, step) returns a Frame. Several events can happen at one instant (a
request that arrives exactly when doors open), each leaving its own state.
A position of the GUI clock is a cursor (t, step):

    step=None  -- after every event at t (playing: an instant has no duration)
    step=j     -- after event j only (stepping: one event per click)

Each row belongs to the event that wrote it, so every row-based detail below
counts rows with (time, event) <= cursor, and at every event it equals the
simulator's own state at that event. Replay has no events: each distinct time
is one step.

Each visible detail maps to the model:

    car position, speed  -- MotionTrace.position (spec.motion_at)
    car display          -- MotionTrace.display_floor (ElevatorState.floor)
    door openness        -- the DoorStop's door_open_s / door_close_s phases
    persons in the car   -- PICKUP <= cursor < DROPOFF rows (the simulator's onboard)
    waiting passengers   -- ASSIGN <= cursor < start of their boarding walk
    keypad screen        -- the latest ASSIGN row at that floor, KEYPAD_SHOW_S long
    delivered            -- DROPOFF rows <= cursor

Walking is drawn inside the real boarding window of the stop: from the doors
fully open to the start of door closing. The simulator samples one boarding
time per passenger but does not expose it, so the window is split equally
between the passengers who leave (first, as the simulator does) and those who
board. The window's length is real; only the split inside it is estimated.
"""

import bisect

from src.gui.constants import EXIT_FADE_S, KEYPAD_SHOW_S, PULLEY_RAD_PER_FLOOR
from src.simulator.metrics import Metrics

WAITING = "waiting"
BOARDING = "boarding"
RIDING = "riding"
ALIGHTING = "alighting"
EXITING = "exiting"

# The step of a cursor after every event at its time.
AFTER_ALL = float("inf")


def cursor(t, step=None):
    """The cursor (t, step) as a comparable key; step None means after every event at t."""
    return (t, AFTER_ALL if step is None else step)


def character_of(request_id, count=4):
    """The character (0..count-1) of a passenger: deterministic, same in every replay."""
    return sum(request_id.encode("utf-8")) % count


class Passenger:
    """One passenger: a request, or with reissued a chain of re-requests.

    assignments -- [(time, elevator_id, request_id, key)] of every ASSIGN row, in time order
    k_request, k_pickup, k_dropoff -- the (time, step) keys of the first row, PICKUP, DROPOFF
    board       -- (start, end) of the walk into the car, or None if never picked up
    alight      -- (start, end) of the walk out of the car
    vanish_at   -- replay only: a request that was never picked up (the car was full)
                   disappears when that stop's doors closed; None otherwise
    """

    def __init__(self, pid, src, dst, t_request, k_request):
        self.pid = pid
        self.character = character_of(pid)
        self.src = src
        self.dst = dst
        self.t_request = t_request
        self.k_request = k_request
        self.assignments = []
        self.elevator_id = None
        self.t_pickup = None
        self.t_dropoff = None
        self.k_pickup = None
        self.k_dropoff = None
        self.board = None
        self.alight = None
        self.vanish_at = None

    def assigned_at(self, key):
        """The elevator assigned at cursor key (the latest assignment), or None."""
        current = None
        for _, elevator_id, _, k in self.assignments:
            if k <= key:
                current = elevator_id
        return current


class ElevatorFrame:
    """One elevator at time t."""

    def __init__(self, elevator_id, position, speed, display_floor, direction, openness,
                 stop_floor, moving, persons, capacity, riders, pulley_angle, car_fraction):
        self.elevator_id = elevator_id
        self.position = position
        self.speed = speed
        self.display_floor = display_floor
        self.direction = direction
        self.openness = openness
        self.stop_floor = stop_floor
        self.moving = moving
        self.persons = persons
        self.capacity = capacity
        self.riders = riders
        self.pulley_angle = pulley_angle
        self.car_fraction = car_fraction
        # The counterweight hangs over the pulley on the other side: it goes down
        # exactly as far as the car goes up.
        self.counterweight_fraction = 1.0 - car_fraction


class Walker:
    """A passenger walking into or out of a car."""

    def __init__(self, passenger, kind, elevator_id, floor, progress):
        self.passenger = passenger
        self.kind = kind
        self.elevator_id = elevator_id
        self.floor = floor
        self.progress = progress


class Frame:
    """Everything visible at time t."""

    def __init__(self, t):
        self.t = t
        self.elevators = {}
        self.waiting = {}      # floor -> [(Passenger, wait_s, elevator_id assigned)]
        self.walkers = []
        self.keypads = {}      # floor -> (elevator_id, dst)
        self.full_marks = {}   # floor -> number of passengers just left behind (replay)
        self.delivered = 0
        self.passengers = 0
        self.mean_wait = None
        self.mean_total = None
        self.finished = False


class ViewModel:
    """The pure state of one building over time."""

    def __init__(self, building, traces, rows, reissued=None, events=None):
        self.building = building
        self.traces = traces
        self.rows = list(rows)
        self.reissued = reissued
        self._lowest = building.floors.lowest()
        self._span = max(1, building.floors.highest() - self._lowest)
        self.steps, self._keys = self._build_steps(events)
        self.event_times = sorted(set(t for t, _ in self.steps))
        self.passengers = self._build_passengers()
        self._index_times()
        self.end_time = max([trace.end_time for trace in traces.values()]
                            + [row.time_s for row in self.rows] + [0.0])
        self._metrics = None

    # ---- construction ----

    def _build_steps(self, events):
        """(steps, row keys): every cursor the step button stops at, sorted, and each row's key.

        Live: one step per simulator event; a row's key is the event that wrote it.
        Replay: one step per distinct time of a row or a trace segment.
        """
        if events is None:
            times = set(r.time_s for r in self.rows)
            for trace in self.traces.values():
                for segment in trace.segments:
                    times.update(x for x in (segment.start, segment.end) if x != float("inf"))
            steps = [(t, j) for j, t in enumerate(sorted(times))]
            index = dict(steps)
            return steps, [(r.time_s, index[r.time_s]) for r in self.rows]
        steps = [(t, j) for j, (t, _) in enumerate(events)]
        for (t0, _), (t1, _) in zip(steps, steps[1:]):
            if t1 < t0:
                raise RuntimeError("events are not in time order at {}".format(t1))
        keys = []
        for j, (t, written) in enumerate(events):
            for row in self.rows[len(keys):written]:
                if row.time_s != t:
                    raise RuntimeError("row of {} at {} was written by an event at {}".format(
                        row.request_id, row.time_s, t))
                keys.append((t, j))
        if len(keys) != len(self.rows):
            raise RuntimeError("{} rows, but the events wrote {}".format(len(self.rows), len(keys)))
        return steps, keys

    def _build_passengers(self):
        by_id = {}
        for key, row in sorted(zip(self._keys, self.rows), key=lambda kr: (kr[0], kr[1].request_id)):
            if self.reissued is not None:
                pid = self.reissued.get(row.request_id, row.request_id)
            else:
                pid = row.request_id
            passenger = by_id.get(pid)
            if passenger is None:
                passenger = Passenger(pid, row.src, row.dst, row.time_s, key)
                by_id[pid] = passenger
            if row.event == "ASSIGN":
                passenger.assignments.append((row.time_s, row.elevator_id, row.request_id, key))
            elif row.event == "PICKUP":
                passenger.t_pickup = row.time_s
                passenger.k_pickup = key
                passenger.elevator_id = row.elevator_id
            else:
                passenger.t_dropoff = row.time_s
                passenger.k_dropoff = key
        passengers = sorted(by_id.values(), key=lambda p: (p.t_request, p.pid))
        self._assign_walks(passengers)
        return passengers

    def _assign_walks(self, passengers):
        """Split each stop's boarding window between the passengers leaving and boarding."""
        at_stop = {}
        for p in passengers:
            if p.t_pickup is None:
                self._vanish(p)
                continue
            trace = self.traces[p.elevator_id]
            board = trace.find_stop(p.src, p.t_pickup)
            alight = trace.find_stop(p.dst, p.t_dropoff) if p.t_dropoff is not None else None
            if board is None or (p.t_dropoff is not None and alight is None):
                raise RuntimeError("passenger {}: no stop of elevator {} matches its rows".format(
                    p.pid, p.elevator_id))
            at_stop.setdefault(id(board), (board, [], []))[2].append(p)
            if alight is not None:
                at_stop.setdefault(id(alight), (alight, [], []))[1].append(p)
        for stop, leaving, boarding in at_stop.values():
            leaving.sort(key=lambda p: (p.t_dropoff, p.pid))
            boarding.sort(key=lambda p: (p.t_pickup, p.pid))
            start = stop.t_opened
            slot = max(0.0, stop.t_close_start - start) / (len(leaving) + len(boarding))
            for k, p in enumerate(leaving):
                p.alight = (start + k * slot, start + (k + 1) * slot)
            for k, p in enumerate(boarding, len(leaving)):
                p.board = (max(start + k * slot, p.t_pickup), max(start + (k + 1) * slot, p.t_pickup))

    def _vanish(self, p):
        """Replay: a request never picked up (left behind) leaves when that stop closes."""
        if not p.assignments:
            return
        t_assign, elevator_id, _, _ = p.assignments[-1]
        for stop in self.traces[elevator_id].stops():
            event = stop.t_event if stop.t_event is not None else stop.t_opened
            if stop.floor == p.src and event >= t_assign:
                p.vanish_at = stop.t_closed
                return

    def _index_times(self):
        """Sorted (time, step) keys for O(log n) counts per frame."""
        served = [p for p in self.passengers if p.t_pickup is not None]
        self._pickups = dict((spec.id, []) for spec in self.building.elevators)
        self._dropoffs = dict((spec.id, []) for spec in self.building.elevators)
        for p in served:
            self._pickups[p.elevator_id].append(p.k_pickup)
            if p.t_dropoff is not None:
                self._dropoffs[p.elevator_id].append(p.k_dropoff)
        for keys in list(self._pickups.values()) + list(self._dropoffs.values()):
            keys.sort()
        by_pickup = sorted(served, key=lambda p: p.k_pickup)
        self._pickup_keys = [p.k_pickup for p in by_pickup]
        self._wait_sums = _prefix([p.t_pickup - p.t_request for p in by_pickup])
        delivered = sorted([p for p in served if p.t_dropoff is not None], key=lambda p: p.k_dropoff)
        self._dropoff_keys = [p.k_dropoff for p in delivered]
        self._total_sums = _prefix([p.t_dropoff - p.t_request for p in delivered])
        self.passenger_count = len(served)

    # ---- queries ----

    def final_metrics(self):
        """Metrics.compute on all rows, with the re-request links when known."""
        if self._metrics is None:
            self._metrics = Metrics.compute(self.rows, self.reissued)
        return self._metrics

    def next_step(self, t, step=None):
        """The cursor (t, step) one event after cursor (t, step), or None after the last one."""
        i = bisect.bisect_right(self.steps, cursor(t, step))
        return self.steps[i] if i < len(self.steps) else None

    def persons(self, elevator_id, t, step=None):
        """Passengers inside at the cursor: PICKUP <= cursor < DROPOFF (the simulator's onboard)."""
        key = cursor(t, step)
        return (bisect.bisect_right(self._pickups[elevator_id], key)
                - bisect.bisect_right(self._dropoffs[elevator_id], key))

    def passenger_state(self, p, t, step=None):
        """(state, progress) of a passenger at the cursor, or (None, 0) when not visible."""
        key = cursor(t, step)
        if key < p.k_request:
            return None, 0.0
        if p.board is None:
            if p.vanish_at is not None and t >= p.vanish_at:
                return None, 0.0
            return WAITING, 0.0
        b0, b1 = p.board
        if t < b0 or key < p.k_pickup:
            return WAITING, 0.0
        if t < b1:
            return BOARDING, _progress(t, b0, b1)
        if p.alight is None:
            return RIDING, 0.0
        a0, a1 = p.alight
        if t < a0 or key < p.k_dropoff:
            return RIDING, 0.0
        if t < a1:
            return ALIGHTING, _progress(t, a0, a1)
        if t < a1 + EXIT_FADE_S:
            return EXITING, (t - a1) / EXIT_FADE_S
        return None, 0.0

    def frame(self, t, step=None):
        """What is visible at cursor (t, step); step None means after every event at t."""
        key = cursor(t, step)
        frame = Frame(t)
        riders = dict((spec.id, []) for spec in self.building.elevators)
        for p in self.passengers:
            state, progress = self.passenger_state(p, t, step)
            if state is None:
                continue
            if state == WAITING:
                frame.waiting.setdefault(p.src, []).append((p, t - p.t_request, p.assigned_at(key)))
            elif state == RIDING:
                riders[p.elevator_id].append(p)
            elif state == BOARDING:
                frame.walkers.append(Walker(p, BOARDING, p.elevator_id, p.src, progress))
            else:
                frame.walkers.append(Walker(p, state, p.elevator_id, p.dst, progress))
            if p.vanish_at is not None and p.vanish_at - 2.0 <= t < p.vanish_at:
                frame.full_marks[p.src] = frame.full_marks.get(p.src, 0) + 1
        for p in self.passengers:
            for time_s, elevator_id, _, k in p.assignments:
                if k <= key and t < time_s + KEYPAD_SHOW_S:
                    shown = frame.keypads.get(p.src)
                    if shown is None or shown[0] <= time_s:
                        frame.keypads[p.src] = (time_s, elevator_id, p.dst)
        frame.keypads = dict((floor, (e, dst)) for floor, (_, e, dst) in frame.keypads.items())
        for spec in self.building.elevators:
            frame.elevators[spec.id] = self._elevator_frame(spec, t, step, riders[spec.id])
        n = bisect.bisect_right(self._pickup_keys, key)
        frame.mean_wait = self._wait_sums[n] / n if n else None
        d = bisect.bisect_right(self._dropoff_keys, key)
        frame.mean_total = self._total_sums[d] / d if d else None
        frame.delivered = d
        frame.passengers = self.passenger_count
        frame.finished = t >= self.end_time
        return frame

    def _elevator_frame(self, spec, t, step, riders):
        trace = self.traces[spec.id]
        position, speed = trace.position(t)
        stop = trace.stop_at(t)
        return ElevatorFrame(
            spec.id, position, speed, trace.display_floor(t), trace.direction(t),
            trace.openness(t), stop.floor if stop is not None else None, trace.moving(t),
            self.persons(spec.id, t, step), spec.max_persons, riders,
            position * PULLEY_RAD_PER_FLOOR, (position - self._lowest) / self._span)


def _prefix(values):
    sums = [0.0]
    for v in values:
        sums.append(sums[-1] + v)
    return sums


def _progress(t, start, end):
    return 1.0 if end <= start else (t - start) / (end - start)
