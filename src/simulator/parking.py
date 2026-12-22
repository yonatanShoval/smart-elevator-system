"""Idle parking at the lobby: a simulator policy (low_level_design.md 7.8; CLAUDE.md open item 3).

Not an allocator feature: the contract and output.csv do not change, and the
policy applies equally to every allocator, so comparisons stay fair.

When most recent requests start at the lobby (up-peak traffic), an idle
elevator drives to the lobby, so the next lobby passenger finds it there.
The allocator learns about the move from an ordinary ElevatorState whose
queue holds lobby_floor; to the allocator's model it is an empty stop.
"""

from collections import deque

# Sliding window: only requests of the last WINDOW_S seconds count.
WINDOW_S = 600.0
# "Most requests start at the lobby": strictly more than this share of the window.
LOBBY_SHARE = 0.5
# With fewer requests in the window there is no decision, so no parking.
MIN_REQUESTS = 10
# At most this many elevators are ready at the lobby: idle there, or on the way to park.
MAX_READY_AT_LOBBY = 1


class ParkingPolicy:
    """Decides which idle elevators drive to the lobby to park."""

    def __init__(self, lobby_floor):
        self.lobby_floor = lobby_floor
        self._window = deque()  # (time_s, starts at the lobby), oldest first
        self._from_lobby = 0

    def observe(self, request):
        """Count an original request (never a re-request: it is the same passenger)."""
        at_lobby = request.src == self.lobby_floor
        self._window.append((request.time_s, at_lobby))
        self._from_lobby += at_lobby
        self._drop_before(request.time_s)

    def _drop_before(self, now):
        while self._window and self._window[0][0] <= now - WINDOW_S:
            _, at_lobby = self._window.popleft()
            self._from_lobby -= at_lobby

    def lobby_heavy(self, now):
        """True if the window (now - WINDOW_S, now] has enough requests, mostly from the lobby."""
        self._drop_before(now)
        n = len(self._window)
        return n >= MIN_REQUESTS and self._from_lobby > LOBBY_SHARE * n

    def choose(self, elevators, now):
        """The idle elevators to send to the lobby now, nearest first.

        Only elevators that serve the lobby; never more than MAX_READY_AT_LOBBY
        ready there. Equal travel times keep the building's elevator order.
        """
        if not self.lobby_heavy(now):
            return []
        lobby = self.lobby_floor
        ready = sum(1 for e in elevators if e.ready_at(lobby))
        free = MAX_READY_AT_LOBBY - ready
        if free <= 0:
            return []
        candidates = [e for e in elevators
                      if e.idle() and e.floor != lobby and e.spec.serves(lobby)]
        candidates.sort(key=lambda e: e.spec.travel_time(e.floor, lobby))  # stable
        return candidates[:free]
