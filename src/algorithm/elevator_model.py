"""What the allocator believes about one elevator (allocation_method.md sections 2-5).

Also runs on MicroPython: plain classes, no file access, no imports beyond
the standard modules json, math and random.
"""

import math

INF = float("inf")

# Costs closer than this are treated as equal, so that ties are decided by the
# tie rules and not by floating-point rounding.
EPS = 1e-9


class Stop:
    """A planned stop: the floor, and the requests that board or alight there."""

    def __init__(self, floor, pickups=None, dropoffs=None):
        self.floor = floor
        self.pickups = list(pickups) if pickups else []
        self.dropoffs = list(dropoffs) if dropoffs else []

    def copy(self):
        return Stop(self.floor, self.pickups, self.dropoffs)

    def __repr__(self):
        return "Stop({}, pickups={}, dropoffs={})".format(self.floor, self.pickups, self.dropoffs)


def _sign(x):
    return (x > 0) - (x < 0)


def merge_adjacent(plan, new_id):
    """Merge neighbouring stops at the same floor: one door cycle instead of two.

    In a merged stop, passengers already assigned stay before the new one.
    Only a stop created for new_id is merged into its neighbour: two existing
    stops at the same floor (from append_plan, doors opening again) stay apart.
    """
    merged = []
    for stop in plan:
        if merged and merged[-1].floor == stop.floor and (
                _only(merged[-1], new_id) or _only(stop, new_id)):
            merged[-1].pickups.extend(stop.pickups)
            merged[-1].dropoffs.extend(stop.dropoffs)
        else:
            merged.append(stop)
    for stop in merged:
        stop.pickups = _new_last(stop.pickups, new_id)
        stop.dropoffs = _new_last(stop.dropoffs, new_id)
    return merged


def _only(stop, request_id):
    """True for a stop created for request_id: it holds that request and nothing else."""
    return stop.pickups + stop.dropoffs == [request_id]


def _new_last(request_ids, new_id):
    """The same ids, with new_id moved to the end (no sort: MicroPython's is not stable)."""
    return [r for r in request_ids if r != new_id] + [r for r in request_ids if r == new_id]


class ElevatorModel:
    """The allocator's prediction of one elevator.

    floor   -- the floor the elevator is at, or last departed from
    time_s  -- when the elevator is free to leave floor (doors closed)
    stops   -- planned stops, in order
    onboard -- passengers inside
    full    -- a report showed load_kg >= max_weight_kg; cleared by the next report
    reported -- at least one state report has arrived for this elevator

    Movement is derived, not stored: the elevator has started its plan when
    stops is not empty and time_s < now (see started()).

    Once reports arrive, only a report removes a stop: a report is sent when a
    stop really ends, so a prediction never deletes a stop (and its passengers)
    that the elevator has not served. Before the first report, stops are removed
    by prediction, so the model still moves on when nobody reports.
    """

    def __init__(self, spec):
        self.spec = spec
        self.floor = spec.initial_floor
        self.time_s = 0.0
        self.stops = []
        self.onboard = 0
        self.full = False
        self.reported = False

    # ---- state over time ----

    def started(self, now):
        """True if the elevator has already set off toward stops[0] (or is serving it)."""
        return bool(self.stops) and self.time_s < now

    def advance(self, now):
        """Bring the model to now.

        Before the first report: remove the stops predicted to be done by now,
        and move floor, time_s and onboard on. After it: remove nothing; reports do.
        An idle elevator is free to leave at now, so time_s becomes at least now.
        """
        while self.stops and not self.reported:
            stop = self.stops[0]
            opened = self.time_s + self.spec.travel_time(self.floor, stop.floor) + self.spec.door_open_s
            departs = opened + self._dwell_after_open(stop)
            if departs > now:
                break
            self.stops.pop(0)
            self.floor = stop.floor
            self.time_s = departs
            self.onboard = max(0, self.onboard + len(stop.pickups) - len(stop.dropoffs))
        if not self.stops:
            self.time_s = max(self.time_s, now)

    def sync(self, state):
        """Correct the model from an ElevatorState sent when the doors closed at a stop.

        The reported queue gives the remaining stops. Each queue floor is matched
        to the planned stop at that floor, from the end, because served stops are
        always at the front. Planned stops left unmatched are treated as served.
        """
        remaining = self._match_queue(state.queue)
        if state.persons is None:
            for stop in self.stops:
                if not any(stop is kept for kept in remaining):
                    self.onboard += len(stop.pickups) - len(stop.dropoffs)
            self.onboard = max(0, self.onboard)
        else:
            self.onboard = state.persons
        self.floor = state.floor
        self.time_s = state.time_s
        self.stops = remaining
        self.full = state.load_kg is not None and state.load_kg >= self.spec.max_weight_kg
        self.reported = True

    def _match_queue(self, queue):
        matched = [None] * len(queue)
        k = len(self.stops) - 1
        for q in range(len(queue) - 1, -1, -1):
            j = k
            while j >= 0 and self.stops[j].floor != queue[q]:
                j -= 1
            if j >= 0:
                matched[q] = self.stops[j]
                k = j - 1
            else:
                # A stop the model did not plan; keep it so the timing is right.
                matched[q] = Stop(queue[q])
        return matched

    def commit(self, stops):
        """Adopt a plan after the request was assigned to this elevator."""
        self.stops = stops

    # ---- timing (allocation_method.md section 3) ----

    def _dwell_after_open(self, stop):
        """Seconds from doors open until doors closed, with the expected boarding time."""
        n = len(stop.pickups) + len(stop.dropoffs)
        return n * self.spec.boarding.mean + self.spec.door_close_s

    def _start(self, now):
        """When the plan starts: the time it already started, or now if idle."""
        return self.time_s if self.stops else max(self.time_s, now)

    def event_times(self, stops, now):
        """Predicted PICKUP and DROPOFF times (doors open) of every request in a plan.

        Returns two dicts, request id -> time.

        An elevator that has started cannot leave its first stop before now: if
        the predicted departure has passed, the stop has not been reported as
        ended yet, so the elevator is still there.
        """
        pickups = {}
        dropoffs = {}
        t = self._start(now)
        f = self.floor
        started = self.started(now)
        for k, stop in enumerate(stops):
            opened = t + self.spec.travel_time(f, stop.floor) + self.spec.door_open_s
            for request_id in stop.pickups:
                pickups[request_id] = opened
            for request_id in stop.dropoffs:
                dropoffs[request_id] = opened
            t = opened + self._dwell_after_open(stop)
            if k == 0 and started:
                t = max(t, now)
            f = stop.floor
        return pickups, dropoffs

    def arrival_times(self, stops, now):
        """Predicted DROPOFF time of every passenger in a plan: request id -> time."""
        return self.event_times(stops, now)[1]

    # ---- validity (allocation_method.md section 4) ----

    def is_full_at(self, stops, request_id):
        """Rule R5: True if request_id's boarding makes the elevator exceed max_persons.

        Only an excess the new passenger creates counts: where the others alone
        already exceed max_persons (the model is out of step with reality), that
        problem was there before and does not reject the plan.
        """
        count = self.onboard
        inside = False
        for stop in stops:
            count -= len(stop.dropoffs)
            if request_id in stop.dropoffs:
                return False
            count += len(stop.pickups)
            if request_id in stop.pickups:
                inside = True
            if inside and count - 1 <= self.spec.max_persons < count:
                return True
        return False

    def position(self, now):
        """Where the elevator really is at now, as (floor as a float, speed).

        Uses the motion model from floor (left at time_s) toward stops[0].
        An elevator that has not started is at floor, at rest.
        """
        if not self.started(now):
            return float(self.floor), 0.0
        direction = _sign(self.stops[0].floor - self.floor)
        distance = abs(self.stops[0].floor - self.floor)
        travelled, speed = self.spec.motion_at(distance, now - self.time_s)
        return self.floor + direction * travelled, speed

    def nearest_stop_floor(self, now):
        """The nearest floor ahead where the elevator can still stop, given its braking distance.

        Once the elevator is braking for stops[0] (or is there), that is the only
        such floor. Returns None if the elevator has not started.
        """
        if not self.started(now):
            return None
        target = self.stops[0].floor
        direction = _sign(target - self.floor)
        distance = abs(target - self.floor)
        travelled, speed = self.spec.motion_at(distance, now - self.time_s)
        can_stop_after = travelled + self.spec.braking_distance(speed)
        if can_stop_after >= distance - EPS:
            return target
        return self.floor + direction * int(math.ceil(can_stop_after - EPS))

    def _first_stop_allowed(self, plan, now):
        """Rule R3: once started, the first stop is one the elevator can still brake for.

        Allowed: the nearest stoppable floor or any floor beyond it in the
        direction of travel. Once braking for stops[0], only stops[0]'s floor.
        In both cases the trip from floor keeps the same motion profile up to the
        new braking point, so travel_time from floor at time_s stays exact.
        """
        if not self.started(now):
            return True
        target = self.stops[0].floor
        nearest = self.nearest_stop_floor(now)
        if nearest == target:
            return plan[0].floor == target
        direction = _sign(target - self.floor)
        return (plan[0].floor - nearest) * direction >= 0

    def _carried_away(self, plan):
        """Request ids that the plan moves away from (or past) their destination while inside.

        Rule R4 compares this set before and after an insertion.
        """
        away = set()
        destination = {}
        picked_up = set()
        for stop in plan:
            for request_id in stop.dropoffs:
                destination[request_id] = stop.floor
            picked_up.update(stop.pickups)
        # Passengers whose pickup is not in the plan are already inside.
        inside = set(destination) - picked_up
        f = self.floor
        for stop in plan:
            g = stop.floor
            if g != f:
                for request_id in inside:
                    d = destination[request_id]
                    if (g - f) * (d - f) <= 0 or abs(g - f) > abs(d - f):
                        away.add(request_id)
            inside.difference_update(stop.dropoffs)
            inside.update(stop.pickups)
            f = g
        return away

    def is_feasible(self, plan, request):
        """Rules R3 and R2: the elevator can still make the plan's first stop,
        and the doors open for request's pickup no earlier than the request.

        These two rules are physical: every routing policy must keep them, or
        the simulated elevator cannot follow the plan. Call advance first.
        """
        now = request.time_s
        if not self._first_stop_allowed(plan, now):  # R3
            return False
        pickups, _ = self.event_times(plan, now)
        return pickups[request.request_id] >= request.time_s  # R2

    def _valid(self, plan, request, now, away_before):
        """Rules R2 - R5. R1 (eligibility) is checked by the allocator; R6 by construction.

        Every rule checks only what the insertion changes, so a problem already
        in the current plan never rejects every candidate.
        away_before is _carried_away(self.stops). now is request.time_s.
        """
        if not self.is_feasible(plan, request):  # R3, R2
            return False
        # R4: nobody, the new passenger included, is carried away who was not before.
        if not self._carried_away(plan) <= away_before:
            return False
        return not self.is_full_at(plan, request.request_id)  # R5

    # ---- best insertion (allocation_method.md sections 4-6) ----

    def candidates(self, request):
        """Every plan with the pickup inserted before stop i and the dropoff before stop j.

        i <= j, and existing stops keep their order (R6). Yields (i, j, plan),
        in increasing (i, j); validity is not checked here.
        """
        n = len(self.stops)
        for i in range(n + 1):
            for j in range(i, n + 1):
                plan = [s.copy() for s in self.stops]
                plan.insert(j, Stop(request.dst, dropoffs=[request.request_id]))
                plan.insert(i, Stop(request.src, pickups=[request.request_id]))
                yield i, j, merge_adjacent(plan, request.request_id)

    def marginal_cost(self, plan, request):
        """The new passenger's total time plus the delay added to everyone else (section 5)."""
        now = request.time_s
        before = self.arrival_times(self.stops, now)
        after = self.arrival_times(plan, now)
        cost = after[request.request_id] - request.time_s
        for request_id, dropoff in before.items():
            cost += after[request_id] - dropoff
        return cost

    def best_insertion(self, request, ignore_full=False):
        """The valid plan of least marginal cost, as (cost, plan), or (INF, None).

        Call advance(request.time_s) first. Equal costs: the earliest (i, j) wins.
        An elevator flagged full gets no pickups unless ignore_full is set.
        """
        if self.full and not ignore_full:
            return INF, None
        away_before = self._carried_away(self.stops)
        best_cost, best_plan = INF, None
        for _, _, plan in self.candidates(request):
            if not self._valid(plan, request, request.time_s, away_before):
                continue
            cost = self.marginal_cost(plan, request)
            if cost < best_cost - EPS:
                best_cost, best_plan = cost, plan
        return best_cost, best_plan

    def append_plan(self, request):
        """The fallback plan: the pickup and the dropoff after every existing stop.

        Always possible: no existing stop moves (R3, R4 and R6 hold for everyone
        already planned), and the new passenger rides straight from src to dst.
        If merging the pickup into the last stop would board the passenger before
        the request (its doors already opened), the pickup is a new stop at the
        same floor: the doors open again.
        """
        stops = [s.copy() for s in self.stops]
        pickup = Stop(request.src, pickups=[request.request_id])
        dropoff = Stop(request.dst, dropoffs=[request.request_id])
        merged = merge_adjacent(stops + [pickup, dropoff], request.request_id)
        if self.event_times(merged, request.time_s)[0][request.request_id] >= request.time_s:
            return merged
        return [s.copy() for s in self.stops] + [pickup, dropoff]

    def fallback(self, request):
        """(cost, plan) of append_plan. Call advance(request.time_s) first."""
        plan = self.append_plan(request)
        return self.marginal_cost(plan, request), plan

    def plan_with(self, request):
        """The best plan with the request inserted, or None. Does not change the model."""
        return self.best_insertion(request)[1]
