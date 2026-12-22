"""Contract messages (docs/CONTRACT.md sections 8-10 and 12).

Also runs on MicroPython, so this module uses plain classes only and never
reads files. from_dict checks only the keys; types are checked against the
JSON schema in io.py, on the PC.
"""


def _check_keys(name, data, required, optional=()):
    """Raise ValueError if a required key is missing or an unknown key is present."""
    keys = set(data)
    if not set(required) <= keys <= set(required) | set(optional):
        raise ValueError(
            "{}: expected keys {} (optional {}), got {}".format(
                name, sorted(required), sorted(optional), sorted(keys)
            )
        )


class Request:
    """A call by one passenger: at time_s, from floor src to floor dst."""

    FIELDS = ("request_id", "time_s", "src", "dst")

    def __init__(self, request_id, time_s, src, dst):
        self.request_id = request_id
        self.time_s = time_s
        self.src = src
        self.dst = dst

    @classmethod
    def from_dict(cls, data):
        """Build from the contract form. Missing or extra keys are an error."""
        _check_keys("Request", data, cls.FIELDS)
        return cls(**data)

    def to_dict(self):
        return {
            "request_id": self.request_id,
            "time_s": self.time_s,
            "src": self.src,
            "dst": self.dst,
        }


class Response:
    """The allocator's answer: which elevator serves the request. Final."""

    FIELDS = ("request_id", "elevator_id")

    def __init__(self, request_id, elevator_id):
        self.request_id = request_id
        self.elevator_id = elevator_id

    @classmethod
    def from_dict(cls, data):
        """Build from the contract form. Missing or extra keys are an error."""
        _check_keys("Response", data, cls.FIELDS)
        return cls(**data)

    def to_dict(self):
        return {"request_id": self.request_id, "elevator_id": self.elevator_id}


class ElevatorState:
    """A state report of one elevator, sent to the allocator.

    queue lists the planned stop floors in order; empty means the elevator is idle.
    persons and load_kg come from sensors and may be None (absent).
    """

    REQUIRED = ("elevator_id", "time_s", "floor", "queue")
    OPTIONAL = ("persons", "load_kg")

    def __init__(self, elevator_id, time_s, floor, queue, persons=None, load_kg=None):
        self.elevator_id = elevator_id
        self.time_s = time_s
        self.floor = floor
        self.queue = list(queue)
        self.persons = persons
        self.load_kg = load_kg

    @classmethod
    def from_dict(cls, data):
        """Build from the contract form. The two sensor keys may be absent."""
        _check_keys("ElevatorState", data, cls.REQUIRED, cls.OPTIONAL)
        return cls(**data)

    def to_dict(self):
        """Contract form. Sensor fields that are None are left out."""
        data = {
            "elevator_id": self.elevator_id,
            "time_s": self.time_s,
            "floor": self.floor,
            "queue": list(self.queue),
        }
        if self.persons is not None:
            data["persons"] = self.persons
        if self.load_kg is not None:
            data["load_kg"] = self.load_kg
        return data


class OutputRow:
    """One row of output.csv: one passenger at one event (contract section 12).

    ASSIGN:  time_s is the request time,           floor is src.
    PICKUP:  time_s is when the doors opened at src, floor is src.
    DROPOFF: time_s is when the doors opened at dst, floor is dst.
    """

    FIELDS = ("request_id", "time_s", "src", "dst", "elevator_id", "event", "floor")
    EVENTS = ("ASSIGN", "PICKUP", "DROPOFF")

    def __init__(self, request_id, time_s, src, dst, elevator_id, event, floor):
        self.request_id = request_id
        self.time_s = time_s
        self.src = src
        self.dst = dst
        self.elevator_id = elevator_id
        self.event = event
        self.floor = floor

    @classmethod
    def from_dict(cls, data):
        """Build from the contract form. Missing or extra keys are an error."""
        _check_keys("OutputRow", data, cls.FIELDS)
        return cls(**data)

    def to_dict(self):
        return {
            "request_id": self.request_id,
            "time_s": self.time_s,
            "src": self.src,
            "dst": self.dst,
            "elevator_id": self.elevator_id,
            "event": self.event,
            "floor": self.floor,
        }
