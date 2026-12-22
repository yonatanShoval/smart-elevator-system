"""Routing policies: how an elevator orders its stops when it gets a new passenger.

Each allocator has its own routing policy (Allocator.routing_policy). The
simulator moves every elevator by the policy of the allocator in use, so the
allocator's estimated times match what the simulated elevator really does, and
a baseline allocator does not profit from ETD's routing.

Also runs on MicroPython: plain classes, no file access.
"""

from src.algorithm.elevator_model import Stop, merge_adjacent


def _sign(x):
    return (x > 0) - (x < 0)


class RoutingPolicy:
    """Decides the stop plan of the elevator a request was assigned to."""

    def route(self, model, request):
        """The new stop list of model, with request's pickup and dropoff inserted.

        model is an ElevatorModel already advanced to request.time_s.
        Does not change model; the caller commits the returned plan.
        """
        raise NotImplementedError


class BestInsertionRouting(RoutingPolicy):
    """ETD's routing: the valid insertion of least marginal cost (allocation_method.md sections 4-6).

    The full flag is ignored: the elevator is already chosen and must serve the request.
    With no valid insertion, the passenger is appended at the end, as ETDAllocator does.
    """

    def route(self, model, request):
        plan = model.best_insertion(request, ignore_full=True)[1]
        if plan is None:
            plan = model.fallback(request)[1]
        return plan


class FCFSRouting(RoutingPolicy):
    """First come, first served: the passenger goes to the end of the queue.

    Pickup, then dropoff, after every stop already planned (ElevatorModel.append_plan).
    So the elevator carries one passenger at a time, in the order of the requests;
    a pickup at the floor of the last dropoff shares that stop.
    """

    def route(self, model, request):
        return model.append_plan(request)


class ScanRouting(RoutingPolicy):
    """One-way sweep, in its LOOK version (allocation_method.md section 10.2).

    The plan is a path: from the elevator's floor through its stops. The
    passenger is picked up the first time the path passes src moving in the
    passenger's direction, and dropped off the first time it then reaches dst
    in the same sweep. If dst is beyond the floor where the sweep turns, the
    sweep goes on to dst before it turns (LOOK: the elevator turns at the last
    stop in its direction, not at the end of the building). If no part of the
    path passes src in the right direction, the passenger is appended at the end.

    Capacity is not checked: a passenger who does not fit is left behind and
    requests again. The physical rules R2 and R3 are kept, so the elevator can
    always follow the plan.
    """

    def route(self, model, request):
        direction = _sign(request.dst - request.src)
        floors = [model.floor] + [stop.floor for stop in model.stops]
        for i in range(len(model.stops)):
            a, b = floors[i], floors[i + 1]
            if _sign(b - a) != direction:
                continue
            ahead = (request.src - a) * direction
            # On the first leg src must be strictly ahead: the elevator has left
            # its floor, or its doors there are about to close.
            if ahead < 0 or (ahead == 0 and i == 0) or (b - request.src) * direction < 0:
                continue
            plan = self._plan(model, request, i, direction)
            if model.is_feasible(plan, request):
                return plan
        return model.append_plan(request)

    def _plan(self, model, request, i, direction):
        """The plan with the pickup before stop i and the dropoff in the same sweep."""
        rid = request.request_id
        plan = [stop.copy() for stop in model.stops]
        plan.insert(i, Stop(request.src, pickups=[rid]))
        j = _dropoff_index(plan, i, request.dst, direction)
        plan.insert(j, Stop(request.dst, dropoffs=[rid]))
        return merge_adjacent(plan, rid)


def _dropoff_index(plan, pickup, dst, direction):
    """Where the dropoff goes: the first leg after pickup that reaches dst.

    The search stops where the sweep turns. There, dst is beyond the turning
    stop: if that stop only picks passengers up, the elevator passes it on the
    way to dst and serves it on the way back (dropoff before it); otherwise it
    serves it first (dropoff after it).
    """
    for k in range(pickup + 1, len(plan)):
        a, b = plan[k - 1].floor, plan[k].floor
        step = _sign(b - a)
        if step == 0:
            continue
        if step != direction:
            turn = k - 1
            if turn > pickup and not plan[turn].dropoffs:
                return turn
            return k
        if (dst - a) * direction > 0 and (b - dst) * direction >= 0:
            return k
    return len(plan)
