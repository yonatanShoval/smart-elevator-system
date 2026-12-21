"""Contract messages (docs/CONTRACT.md section 9).

Also runs on MicroPython, so this module uses plain classes only and never
reads files.
"""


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
        if set(data) != set(cls.FIELDS):
            raise ValueError(
                "Request: expected keys {}, got {}".format(sorted(cls.FIELDS), sorted(data))
            )
        return cls(**data)

    def to_dict(self):
        return {
            "request_id": self.request_id,
            "time_s": self.time_s,
            "src": self.src,
            "dst": self.dst,
        }
