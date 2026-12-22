"""Routing policies: how an elevator orders its stops when it gets a new passenger.

Each allocator has its own routing policy (Allocator.routing_policy). The
simulator moves every elevator by the policy of the allocator in use, so the
allocator's estimated times match what the simulated elevator really does, and
a baseline allocator does not profit from ETD's routing.

Also runs on MicroPython: plain classes, no file access.
"""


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
