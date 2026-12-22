"""RemoteAllocator: the Proxy of the allocator that runs on the ESP32 (low_level_design.md 4.2).

It implements the same Allocator interface as ETDAllocator, so the simulator does
not know whether the allocator is local or remote. Only contract messages cross
the link (docs/CONTRACT.md): the configuration once, then Request and ElevatorState
from the PC, and Response from the ESP32. PC only.

Any failure (timeout, lost connection, invalid Response) raises CommError.
There is no silent fallback to a local allocator.
"""

import time

from src.algorithm.allocator import Allocator
from src.algorithm.routing import BestInsertionRouting
from src.comm.transport import CommError
from src.models.config import SimulationConfig
from src.models.messages import Response


class RemoteAllocator(Allocator):
    """Sends each message to the remote allocator and returns its answers.

    round_trip_times_s holds, for every allocate call, the seconds from sending the
    Request to receiving its Response (time.perf_counter), including the network.
    The time the board itself spent is in the ESP log ("ALLOC SUMMARY"), because the
    contract has no key for it.
    """

    def __init__(self, transport, config_data, timeout_s=5.0):
        """config_data: the configuration as a contract dict (io.load_config_data)."""
        self.transport = transport
        self.timeout_s = timeout_s
        self.building = SimulationConfig.from_json(config_data).building
        self.round_trip_times_s = []
        transport.send(config_data)  # contract section 4: once, before any request

    def allocate(self, request):
        started = time.perf_counter()
        self.transport.send(request.to_dict())
        try:
            data = self.transport.receive(self.timeout_s)
        except CommError as error:
            raise type(error)("request {}: no Response: {}".format(request.request_id, error)) from error
        self.round_trip_times_s.append(time.perf_counter() - started)
        return self._checked(request, data)

    def update(self, state):
        self.transport.send(state.to_dict())

    def routing_policy(self):
        """The ESP32 runs ETD, so the simulator runs the same best insertion locally."""
        return BestInsertionRouting()

    def close(self):
        self.transport.close()

    def _checked(self, request, data):
        """The Response in data, after checking it against the contract; CommError if invalid."""
        where = "request {}: invalid Response {}".format(request.request_id, data)
        try:
            response = Response.from_dict(data)
        except (ValueError, TypeError) as error:
            raise CommError("{}: {}".format(where, error)) from error
        for key in Response.FIELDS:
            if not isinstance(getattr(response, key), str):
                raise CommError("{}: {} is not a string".format(where, key))
        if response.request_id != request.request_id:
            raise CommError("{}: answers request {}".format(where, response.request_id))
        try:
            spec = self.building.get_elevator(response.elevator_id)
        except KeyError:
            raise CommError("{}: unknown elevator {}".format(where, response.elevator_id)) from None
        if not (spec.serves(request.src) and spec.serves(request.dst)):  # contract section 13, rule 8
            raise CommError("{}: elevator {} does not serve both floor {} and floor {}".format(
                where, response.elevator_id, request.src, request.dst))
        return response
