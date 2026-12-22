"""The Allocator interface (high_level_design.md section 4).

Also runs on MicroPython, so the interface is a plain class whose methods
raise NotImplementedError (no abc module).
"""


class Allocator:
    """Decides which elevator serves each request."""

    def allocate(self, request):
        """Choose an elevator for a Request and return a Response. The choice is final."""
        raise NotImplementedError

    def update(self, state):
        """Correct the internal model from an ElevatorState report."""
        raise NotImplementedError
