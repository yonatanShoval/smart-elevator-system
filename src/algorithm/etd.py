"""ETD allocation with best insertion (allocation_method.md).

Also runs on MicroPython: plain classes, no file access.
"""

from src.algorithm.allocator import Allocator
from src.algorithm.elevator_model import EPS, ElevatorModel
from src.algorithm.routing import BestInsertionRouting
from src.models.messages import Response


class ETDAllocator(Allocator):
    """Assigns each request to the elevator whose plan grows the least in total time."""

    def __init__(self, config):
        self.building = config.building
        self.models = {}
        for spec in self.building.elevators:
            self.models[spec.id] = ElevatorModel(spec)

    def allocate(self, request):
        """Choose the eligible elevator of least marginal cost, commit its plan, answer.

        Raises ValueError if src equals dst or no elevator serves both floors.
        """
        if request.src == request.dst:
            raise ValueError("request {}: src equals dst".format(request.request_id))
        eligible = self.building.eligible_elevators(request.src, request.dst)  # R1
        if not eligible:
            raise ValueError(
                "request {}: no elevator serves both floor {} and floor {}".format(
                    request.request_id, request.src, request.dst
                )
            )
        models = [self.models[spec.id] for spec in eligible]
        for model in models:
            model.advance(request.time_s)
        best = self._choose(models, request, ignore_full=False)
        if best is None:
            # Every eligible elevator reported full: a Response is still required.
            best = self._choose(models, request, ignore_full=True)
        if best is None:
            # No valid insertion anywhere (the models are out of step with reality):
            # append the passenger at the end of the cheapest queue. Always possible.
            best = self._fallback(models, request)
        model, plan = best
        model.commit(plan)
        return Response(request.request_id, model.spec.id)

    def _choose(self, models, request, ignore_full):
        """(model, plan) of least cost; equal cost goes to the lower elevator id."""
        best = None
        best_key = None
        for model in models:
            cost, plan = model.best_insertion(request, ignore_full)
            if plan is None:
                continue
            if best is None or _better(cost, model.spec.id, best_key):
                best = (model, plan)
                best_key = (cost, model.spec.id)
        return best

    def _fallback(self, models, request):
        """(model, append plan) of least cost; equal cost goes to the lower elevator id."""
        best = None
        best_key = None
        for model in models:
            cost, plan = model.fallback(request)
            if best is None or _better(cost, model.spec.id, best_key):
                best = (model, plan)
                best_key = (cost, model.spec.id)
        return best

    def update(self, state):
        """Correct the model of the reporting elevator."""
        if state.elevator_id not in self.models:
            raise ValueError("state report from unknown elevator {}".format(state.elevator_id))
        self.models[state.elevator_id].sync(state)

    def routing_policy(self):
        """Best insertion: the same plan this allocator commits to its own model."""
        return BestInsertionRouting()

    def cost(self, model, request):
        """Marginal cost of the best plan of this elevator; INF if there is none."""
        model.advance(request.time_s)
        return model.best_insertion(request)[0]


def _better(cost, elevator_id, best_key):
    best_cost, best_id = best_key
    if cost < best_cost - EPS:
        return True
    return abs(cost - best_cost) <= EPS and elevator_id < best_id
