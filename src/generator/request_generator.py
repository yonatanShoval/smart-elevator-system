"""Random passenger requests for a building (docs/low_level_design.md section 6)."""

import math
import random

from src.models.io import TIME_DECIMALS, request_order, write_requests_csv
from src.models.messages import Request

# Trip mixes in percent: (from lobby, to lobby, between other floors).
# ASSUMPTION: these percentages are our own modelling assumptions, chosen to
# give each building type a plausible pattern. They are not measured data.
NORMAL_MIX = {
    "office": (45, 35, 20),
    "residential": (45, 45, 10),
    "hotel": (40, 40, 20),
    "hospital": (30, 30, 40),
    "mixed": (40, 40, 20),
}
DEFAULT_BUILDING_TYPE = "mixed"  # used when building_type is absent
PEAK_MIX = {
    "up_peak": (85, 5, 10),
    "down_peak": (5, 85, 10),
}
PROFILES = ("normal",) + tuple(PEAK_MIX)


class RequestGenerator:
    """Generates requests with Poisson arrivals, reproducible from config.seed.

    Arrival times and trips are drawn from two separate random streams, both
    derived from config.seed. So the profile changes only the trips: with the
    same seed, duration and rate, every profile has the same arrival times.
    """

    def __init__(self, config):
        self.config = config
        # Two independent streams. Seeding both with config.seed itself would
        # give the same number sequence to both, so their seeds are derived.
        master = random.Random(config.seed)
        self.arrival_rng = random.Random(master.getrandbits(32))
        self.trip_rng = random.Random(master.getrandbits(32))

    def generate(self, duration_s, arrivals_per_minute, profile="normal"):
        """Return the requests of one run, in requests.csv order.

        The profile sets the trip mix of the entire run. Calling generate again
        on the same object continues the random sequence, so it gives a
        different list; create a new generator to repeat a run.
        """
        for name, value in (("duration_s", duration_s),
                            ("arrivals_per_minute", arrivals_per_minute)):
            if not 0 < value < math.inf:
                raise ValueError("{} must be positive and finite, got {}".format(name, value))
        groups, weights = self._trip_groups(profile)

        requests = []
        time_s = self._next_gap(arrivals_per_minute)
        while time_s < duration_s:
            pairs = self.trip_rng.choices(groups, weights)[0]
            src, dst = self.trip_rng.choice(pairs)
            request_id = "R{}".format(len(requests) + 1)
            requests.append(Request(request_id, round(time_s, TIME_DECIMALS), src, dst))
            time_s += self._next_gap(arrivals_per_minute)
        # Rounding can make times equal; use the same tie order as the file.
        requests.sort(key=request_order)
        return requests

    def save(self, path, requests):
        write_requests_csv(path, requests)

    def _next_gap(self, arrivals_per_minute):
        """Seconds until the next arrival: exponential, as in a Poisson process."""
        return self.arrival_rng.expovariate(arrivals_per_minute / 60)

    def _trip_groups(self, profile):
        """Return (groups, weights): lists of (src, dst) pairs and their weights."""
        if profile not in PROFILES:
            raise ValueError("unknown profile: {} (use one of {})".format(profile, PROFILES))
        building = self.config.building
        floors = building.floors.values
        pairs = [
            (src, dst) for src in floors for dst in floors
            if src != dst and building.eligible_elevators(src, dst)
        ]
        if not pairs:
            raise ValueError("no elevator connects any two floors")

        lobby = building.metadata.lobby_floor
        if lobby is None:
            if profile != "normal":
                raise ValueError("profile {} requires lobby_floor".format(profile))
            return [pairs], [1]

        if profile == "normal":
            mix = NORMAL_MIX[building.metadata.building_type or DEFAULT_BUILDING_TYPE]
        else:
            mix = PEAK_MIX[profile]
        groups = (
            [p for p in pairs if p[0] == lobby],
            [p for p in pairs if p[1] == lobby],
            [p for p in pairs if lobby not in p],
        )
        # A kind of trip that no elevator can serve is skipped.
        available = [(group, weight) for group, weight in zip(groups, mix) if group]
        return [group for group, _ in available], [weight for _, weight in available]
