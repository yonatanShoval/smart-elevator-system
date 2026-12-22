"""Events and the event queue of the discrete-event simulation (low_level_design.md 7.1-7.2)."""

import heapq

REQUEST_ARRIVAL = "REQUEST_ARRIVAL"
ELEVATOR_ARRIVAL = "ELEVATOR_ARRIVAL"
DOORS_OPENED = "DOORS_OPENED"
DOORS_CLOSED = "DOORS_CLOSED"

KINDS = (REQUEST_ARRIVAL, ELEVATOR_ARRIVAL, DOORS_OPENED, DOORS_CLOSED)


class Event:
    """Something that happens at time_s.

    data holds the details: "request" for REQUEST_ARRIVAL; "elevator_id" and
    "version" for the elevator events (an event whose version is older than the
    elevator's current one is stale and ignored).
    """

    def __init__(self, time_s, kind, data):
        if kind not in KINDS:
            raise ValueError("unknown event kind: {}".format(kind))
        self.time_s = time_s
        self.kind = kind
        self.data = data

    def __repr__(self):
        return "Event({:.2f}, {}, {})".format(self.time_s, self.kind, self.data)


class EventQueue:
    """Events by time; equal times keep insertion order (a binary heap with a counter)."""

    def __init__(self):
        self._heap = []
        self._count = 0

    def push(self, event):
        heapq.heappush(self._heap, (event.time_s, self._count, event))
        self._count += 1

    def pop(self):
        """Remove and return the earliest event. Raises IndexError if empty."""
        return heapq.heappop(self._heap)[2]

    def is_empty(self):
        return not self._heap

    def __len__(self):
        return len(self._heap)
