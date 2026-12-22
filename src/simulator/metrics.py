"""Results analysis: the metrics of one run (low_level_design.md 7.6). PC only.

Times per passenger, as defined in CONTRACT.md section 12:

    waiting = PICKUP - ASSIGN
    travel  = DROPOFF - PICKUP
    total   = DROPOFF - ASSIGN        (J is the sum of total over all passengers)

A passenger who found the elevator full requests again under a new id
(open item 5). With the simulator's map of re-requests, the passenger's times
are counted from the ASSIGN of the original request to the PICKUP and DROPOFF
of the re-request that was served, and the passenger is counted once.
"""

from src.models.io import check_output_rows

PERCENTILES = (50, 90, 95)
STATISTICS = ("mean",) + tuple("p{}".format(p) for p in PERCENTILES) + ("max",)


def percentile(values, p):
    """Nearest-rank percentile: the smallest value with at least p% of the values at or below it.

    Always one of the values. Integer arithmetic, so 95% of 20 values is rank 19 exactly.
    """
    if not values:
        raise ValueError("percentile of no values")
    if not 0 < p <= 100:
        raise ValueError("percentile must be in (0, 100], got {}".format(p))
    ordered = sorted(values)
    rank = (p * len(ordered) + 99) // 100
    return ordered[rank - 1]


def summary(values):
    """{"mean", "p50", "p90", "p95", "max"} of the values; every entry None if there are none."""
    if not values:
        return dict((name, None) for name in STATISTICS)
    result = {"mean": sum(values) / len(values)}
    for p in PERCENTILES:
        result["p{}".format(p)] = percentile(values, p)
    result["max"] = max(values)
    return result


class Metrics:
    """Computes the metrics of a run from its output rows."""

    @staticmethod
    def compute(rows, reissued=None, allocation_times_s=None):
        """The metrics of one run, as a dict.

        rows               -- OutputRow list of the run (from the simulator or read_output_csv)
        reissued           -- re-request id -> original id (Simulator.reissued). None when
                              the links are unknown, for example an output.csv of another
                              group: then every request is a passenger of its own, and a
                              request with only an ASSIGN row counts as a full-car event
        allocation_times_s -- seconds of each allocate call (Simulator.allocation_times_s)

        Keys: passengers, full_car_events, waiting_s, travel_s, total_s (each a summary),
        objective_j_s, allocation_ms ({"count", "mean", "max"}, or None if not given).
        Raises ValueError if the rows are invalid or do not match reissued.
        """
        check_output_rows(rows)
        events = {}
        for row in rows:
            events.setdefault(row.request_id, {})[row.event] = row
        chains = _chains(events, reissued)

        waiting, travel, total = [], [], []
        full_car = 0
        for original, ids in chains:
            served = [rid for rid in ids if "PICKUP" in events[rid]]
            full_car += len(ids) - len(served)
            if not served:
                if reissued is not None:
                    raise ValueError("request {}: never picked up, and no re-request".format(original))
                continue  # links unknown: the passenger's re-request is counted on its own
            if len(served) > 1:
                raise ValueError("request {}: picked up more than once: {}".format(original, served))
            assign = events[original]["ASSIGN"].time_s
            pickup = events[served[0]]["PICKUP"].time_s
            dropoff = events[served[0]]["DROPOFF"].time_s
            waiting.append(pickup - assign)
            travel.append(dropoff - pickup)
            total.append(dropoff - assign)

        return {
            "passengers": len(total),
            "full_car_events": full_car,
            "waiting_s": summary(waiting),
            "travel_s": summary(travel),
            "total_s": summary(total),
            "objective_j_s": sum(total),
            "allocation_ms": _allocation_ms(allocation_times_s),
        }


def _chains(events, reissued):
    """[(original id, [original id, re-request ids in order])], in order of first appearance."""
    links = reissued or {}
    for new_id, original in links.items():
        for rid in (new_id, original):
            if rid not in events:
                raise ValueError("re-request {} of {}: request {} has no rows".format(
                    new_id, original, rid))
        if original in links:
            raise ValueError("re-request {}: {} is itself a re-request".format(new_id, original))
        first, again = events[original]["ASSIGN"], events[new_id]["ASSIGN"]
        if (first.src, first.dst) != (again.src, again.dst):
            raise ValueError("re-request {}: src or dst differs from {}".format(new_id, original))
        if again.time_s < first.time_s:
            raise ValueError("re-request {}: assigned before {}".format(new_id, original))
    followers = {}
    for new_id, original in links.items():
        followers.setdefault(original, []).append(new_id)
    return [(rid, [rid] + followers.get(rid, [])) for rid in events if rid not in links]


def _allocation_ms(times_s):
    if times_s is None:
        return None
    if not times_s:
        return {"count": 0, "mean": None, "max": None}
    ms = [t * 1000.0 for t in times_s]
    return {"count": len(ms), "mean": sum(ms) / len(ms), "max": max(ms)}
