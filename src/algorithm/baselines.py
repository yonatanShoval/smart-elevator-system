"""Baseline allocators, to compare against ETD (allocation_method.md section 10).

Both choose the elevator that picks the passenger up the earliest, as planned
by their own routing policy. They differ from ETD in two ways: the choice looks
only at the new passenger's waiting time (not at the total time, nor at the
delay to others), and the routing is not a best insertion.

Also runs on MicroPython: plain classes, no file access.
"""

from src.algorithm.allocator import Allocator
from src.algorithm.elevator_model import EPS, ElevatorModel
from src.algorithm.routing import FCFSRouting, ScanRouting
from src.models.messages import Response


class EarliestPickupAllocator(Allocator):
    """Assigns each request to the eligible elevator with the earliest planned pickup.

    The plan of every elevator comes from routing; equal pickup times go to the
    lower elevator id. Capacity is not checked: the routing policy decides
    whether it is (neither baseline does).
    """

    def __init__(self, config, routing):
        self.building = config.building
        self.routing = routing
        self.models = {}
        for spec in self.building.elevators:
            self.models[spec.id] = ElevatorModel(spec)

    def allocate(self, request):
        """Choose, commit and answer. Raises ValueError for a request no elevator can serve."""
        if request.src == request.dst:
            raise ValueError("request {}: src equals dst".format(request.request_id))
        eligible = self.building.eligible_elevators(request.src, request.dst)
        if not eligible:
            raise ValueError(
                "request {}: no elevator serves both floor {} and floor {}".format(
                    request.request_id, request.src, request.dst
                )
            )
        best = None
        best_key = None
        for spec in eligible:
            model = self.models[spec.id]
            model.advance(request.time_s)
            plan = self.routing.route(model, request)
            pickup = model.event_times(plan, request.time_s)[0][request.request_id]
            if best is None or _earlier(pickup, spec.id, best_key):
                best = (model, plan)
                best_key = (pickup, spec.id)
        model, plan = best
        model.commit(plan)
        return Response(request.request_id, model.spec.id)

    def update(self, state):
        """Correct the model of the reporting elevator."""
        if state.elevator_id not in self.models:
            raise ValueError("state report from unknown elevator {}".format(state.elevator_id))
        self.models[state.elevator_id].sync(state)

    def routing_policy(self):
        return self.routing


class FCFSAllocator(EarliestPickupAllocator):
    """First come, first served: every elevator serves its passengers one at a time, in order."""

    def __init__(self, config):
        super().__init__(config, FCFSRouting())


class ScanAllocator(EarliestPickupAllocator):
    """One-way sweep (SCAN, in its LOOK version): elevators collect passengers on the way."""

    def __init__(self, config):
        super().__init__(config, ScanRouting())


def _earlier(pickup, elevator_id, best_key):
    best_pickup, best_id = best_key
    if pickup < best_pickup - EPS:
        return True
    return abs(pickup - best_pickup) <= EPS and elevator_id < best_id
