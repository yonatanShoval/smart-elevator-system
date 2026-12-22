"""AllocatorServer: runs the ETD allocator behind a TCP server (low_level_design.md 5.1).

The same file runs on the ESP32 under MicroPython and in the fake ESP under CPython
(esp32/fake_esp.py). Messages are the contract messages (docs/CONTRACT.md), one JSON
object per line. The contract has no message-type key, so a message is recognized
by its keys: the configuration first, then Request (answered with a Response) and
ElevatorState (no answer).

An invalid message is never ignored: the server logs "ERROR ...", closes the
connection, and the PC fails loudly. Then it waits for the next client, which must
send a configuration again.

On the board the files of esp32/ sit in the root of the flash, next to src/: the
MicroPython firmware has a built-in module named esp32, so the folder cannot be a
package of that name. That is why the imports below are flat.
"""

import json
import socket

import compat
from timing import AllocationStats

from src.algorithm.etd import ETDAllocator
from src.models.config import SimulationConfig
from src.models.messages import ElevatorState, Request

DEFAULT_PORT = 5050
MAX_LINE_BYTES = 16384
ACCEPT_POLL_S = 1  # accept() wakes up this often, so Ctrl+C works and the IP can be reminded
CONFIG_KEYS = ("seed", "building")


class ProtocolError(Exception):
    """A message that breaks the contract or the message order."""


class LineReader:
    """Splits the bytes of a connection into lines (JSON Lines framing)."""

    def __init__(self, conn, max_bytes=MAX_LINE_BYTES):
        self.conn = conn
        self.max_bytes = max_bytes
        self.buffer = b""

    def readline(self):
        """The next line without its newline, or None if the client closed between lines."""
        while True:
            end = self.buffer.find(b"\n")
            if end >= 0:
                line = self.buffer[:end]
                self.buffer = self.buffer[end + 1:]
                if line.endswith(b"\r"):
                    line = line[:-1]
                return line
            if len(self.buffer) > self.max_bytes:
                raise ProtocolError("line longer than {} bytes".format(self.max_bytes))
            chunk = self.conn.recv(1024)
            if not chunk:
                if self.buffer:
                    raise ProtocolError("connection closed in the middle of a message")
                return None
            self.buffer += chunk


class AllocatorServer:
    """Accepts one PC at a time and answers its messages with ETDAllocator.

    host, port -- where to listen; port 0 picks a free port (fake ESP, tests)
    log        -- where log lines go: print, so USB serial on the board, stdout on the PC
    verbose    -- also log every allocation
    remind_s   -- while waiting for the PC, repeat the address every remind_s seconds
    advertise  -- the address to show in the log (the board's IP), instead of host
    """

    def __init__(self, host="0.0.0.0", port=DEFAULT_PORT, log=print, verbose=False,
                 remind_s=None, advertise=None):
        self.host = host
        self.port = port
        self.log = log
        self.verbose = verbose
        self.remind_s = remind_s
        self.advertise = advertise or host
        self.allocator = None
        self.stats = AllocationStats()

    # ---- messages ----

    def handle(self, message):
        """Process one decoded message; return the reply (a dict) or None."""
        if not isinstance(message, dict):
            raise ProtocolError("a message must be a JSON object, got {}".format(message))
        if "building" in message or "seed" in message:
            self._configure(message)
            return None
        if self.allocator is None:
            raise ProtocolError("the configuration must come first, got keys {}".format(
                sorted(message)))
        if "queue" in message:
            state = _state(message)
            try:
                self.allocator.update(state)
            except ValueError as error:
                raise ProtocolError("ElevatorState: {}".format(error))
            return None
        if "src" in message or "dst" in message:
            request = _request(message)
            started = compat.ticks_us()
            try:
                response = self.allocator.allocate(request)
            except ValueError as error:
                raise ProtocolError("Request: {}".format(error))
            elapsed = compat.ticks_diff(compat.ticks_us(), started)
            self.stats.add(elapsed)
            if self.verbose:
                self.log("ALLOC {} -> {} {} us".format(request.request_id, response.elevator_id, elapsed))
            return response.to_dict()
        raise ProtocolError("unknown message with keys {}".format(sorted(message)))

    def _configure(self, message):
        if self.allocator is not None:
            raise ProtocolError("configuration sent twice")
        if sorted(message) != sorted(CONFIG_KEYS):
            raise ProtocolError("configuration: expected keys {}, got {}".format(
                sorted(CONFIG_KEYS), sorted(message)))
        try:
            config = SimulationConfig.from_json(message)
        except Exception as error:  # KeyError, TypeError, ConfigError, ...: all mean invalid
            raise ProtocolError("invalid configuration: {}: {}".format(type(error).__name__, error))
        self.allocator = ETDAllocator(config)
        self.log("CONFIG building={} elevators={} seed={}".format(
            config.building.name, len(config.building.elevators), config.seed))

    # ---- connections ----

    def serve_client(self, conn, peer):
        """Answer one PC until it disconnects or breaks the protocol."""
        self.allocator = None
        self.stats = AllocationStats()
        self.log("CLIENT connected from {}".format(peer))
        reader = LineReader(conn)
        try:
            while True:
                line = reader.readline()
                if line is None:
                    self.log("CLIENT disconnected")
                    break
                reply = self.handle(_decode(line))
                if reply is not None:
                    conn.sendall((json.dumps(reply) + "\n").encode("utf-8"))
        except ProtocolError as error:
            self.log("ERROR protocol: {} (closing the connection)".format(error))
        except OSError as error:
            self.log("ERROR connection: {}".format(error))
        except Exception as error:  # a bug must not stop the board: log it, serve the next PC
            self.log("ERROR internal: {}: {} (closing the connection)".format(type(error).__name__, error))
        finally:
            self.log(self.stats.summary_line())
            try:
                conn.close()
            except OSError:
                pass
            self.allocator = None

    def listen(self):
        """A listening socket; logs the address, the platform and the float precision."""
        address = socket.getaddrinfo(self.host, self.port)[0][-1]
        sock = socket.socket()
        if compat.MICROPYTHON:
            sock.setsockopt(socket.SOL_SOCKET, socket.SO_REUSEADDR, 1)  # quick restarts on the board
        sock.bind(address)
        sock.listen(1)
        sock.settimeout(ACCEPT_POLL_S)
        if self.port == 0:
            self.port = sock.getsockname()[1]
        line = "LISTENING {}:{} platform={} float={}-bit".format(
            self.advertise, self.port, compat.PLATFORM, compat.float_bits())
        memory = compat.free_memory()
        if memory is not None:
            line += " free_mem={}".format(memory)
        self.log(line)
        return sock

    def serve_forever(self, max_clients=None):
        """Serve one client after another; with max_clients, stop after that many."""
        sock = self.listen()
        served = 0
        try:
            while max_clients is None or served < max_clients:
                conn, peer = self._accept(sock)
                served += 1
                self.serve_client(conn, peer)
        finally:
            sock.close()

    def _accept(self, sock):
        waited = 0
        while True:
            try:
                conn, peer = sock.accept()
            except OSError as error:
                if not compat.is_timeout(error):
                    raise
                waited += ACCEPT_POLL_S
                if self.remind_s and waited >= self.remind_s:
                    self.log("WAITING for the PC on {}:{}".format(self.advertise, self.port))
                    waited = 0
                continue
            conn.settimeout(None)
            return conn, peer


# ---- decoding and checks (the schema check of the PC is not available on the board) ----

def _decode(line):
    try:
        return json.loads(line.decode("utf-8"))
    except Exception:
        raise ProtocolError("not JSON: {}".format(line[:200]))


def _is_int(value):
    return isinstance(value, int) and not isinstance(value, bool)


def _is_number(value):
    return isinstance(value, (int, float)) and not isinstance(value, bool)


def _request(message):
    try:
        request = Request.from_dict(message)
    except (ValueError, TypeError) as error:
        raise ProtocolError(str(error))
    if not (isinstance(request.request_id, str) and request.request_id):
        raise ProtocolError("Request: request_id must be a non-empty string")
    if not (_is_number(request.time_s) and request.time_s >= 0):
        raise ProtocolError("Request {}: time_s must be a number >= 0".format(request.request_id))
    if not (_is_int(request.src) and _is_int(request.dst)):
        raise ProtocolError("Request {}: src and dst must be integers".format(request.request_id))
    return request


def _state(message):
    try:
        state = ElevatorState.from_dict(message)
    except (ValueError, TypeError) as error:
        raise ProtocolError(str(error))
    if not isinstance(state.elevator_id, str):
        raise ProtocolError("ElevatorState: elevator_id must be a string")
    if not (_is_number(state.time_s) and state.time_s >= 0):
        raise ProtocolError("ElevatorState {}: time_s must be a number >= 0".format(state.elevator_id))
    if not _is_int(state.floor):
        raise ProtocolError("ElevatorState {}: floor must be an integer".format(state.elevator_id))
    if not (isinstance(message["queue"], list) and all(_is_int(f) for f in state.queue)):
        raise ProtocolError("ElevatorState {}: queue must be a list of integers".format(state.elevator_id))
    if state.persons is not None and not (_is_int(state.persons) and state.persons >= 0):
        raise ProtocolError("ElevatorState {}: persons must be an integer >= 0".format(state.elevator_id))
    if state.load_kg is not None and not (_is_number(state.load_kg) and state.load_kg >= 0):
        raise ProtocolError("ElevatorState {}: load_kg must be a number >= 0".format(state.elevator_id))
    return state
