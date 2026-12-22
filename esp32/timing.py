"""Allocation time measured on the board (time.ticks_us), and its summary line.

The contract has no key for the time, so it is not sent to the PC: the server prints
the summary to its log (USB serial on the board, stdout in the fake ESP).
"""


def percentile(values, p):
    """Nearest-rank percentile, the same definition as src/simulator/metrics.py."""
    ordered = sorted(values)
    rank = (p * len(ordered) + 99) // 100
    return ordered[rank - 1]


class AllocationStats:
    """The time of every allocate call of one client, in microseconds."""

    def __init__(self):
        self.times_us = []

    def add(self, microseconds):
        self.times_us.append(microseconds)

    def summary_line(self):
        """ALLOC SUMMARY count=58 mean_ms=4.210 p95_ms=6.950 max_ms=9.100"""
        times = self.times_us
        if not times:
            return "ALLOC SUMMARY count=0"
        return "ALLOC SUMMARY count={} mean_ms={:.3f} p95_ms={:.3f} max_ms={:.3f}".format(
            len(times), sum(times) / len(times) / 1000.0,
            percentile(times, 95) / 1000.0, max(times) / 1000.0)
