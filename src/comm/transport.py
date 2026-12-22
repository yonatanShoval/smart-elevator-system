"""Transport of contract messages between the PC and the ESP32 (low_level_design.md 4.1).

One JSON object per line (JSON Lines), over TCP. The ESP32 is the server and the
PC connects to it, so the PC needs no inbound firewall rule. PC only.

Every failure raises CommError (a subclass of OSError) with a clear message;
nothing here retries or falls back to a local allocator.
"""

import json
import socket
import time

# A line longer than this is not a contract message; the other side is broken.
MAX_LINE_BYTES = 64 * 1024

NETWORK_HINT = ("Check: the ESP printed this IP after 'WIFI OK'; the PC and the ESP are on the same "
                "2.4 GHz network; the network allows device-to-device traffic "
                "(no guest network or client isolation).")


class CommError(OSError):
    """The connection to the remote allocator failed, or it sent an invalid message."""


class CommTimeoutError(CommError, TimeoutError):
    """No complete message arrived in time."""


class Transport:
    """Carries contract messages (dicts) to the remote allocator and back."""

    def send(self, message):
        """Send one JSON object, terminated by a newline."""
        raise NotImplementedError

    def receive(self, timeout_s):
        """Receive one JSON object; raise CommTimeoutError after timeout_s seconds."""
        raise NotImplementedError

    def close(self):
        """Close the connection."""
        raise NotImplementedError


class WifiTransport(Transport):
    """A TCP client connection to the allocator server on the ESP32 (or the fake ESP)."""

    def __init__(self, host, port, timeout_s=5.0):
        self.host = host
        self.port = port
        self.address = "{}:{}".format(host, port)
        try:
            self._sock = socket.create_connection((host, port), timeout=timeout_s)
        except (OSError, ValueError) as error:
            raise CommError("cannot connect to {} within {} s ({}). {}".format(
                self.address, timeout_s, _reason(error), NETWORK_HINT)) from error
        # Without this, a small ElevatorState followed by a Request waits for the
        # ESP's delayed ACK (Nagle's algorithm): up to about 200 ms per allocation.
        self._sock.setsockopt(socket.IPPROTO_TCP, socket.TCP_NODELAY, 1)
        self._buffer = b""

    def send(self, message):
        line = (json.dumps(message, separators=(",", ":")) + "\n").encode("utf-8")
        try:
            self._sock.settimeout(None)
            self._sock.sendall(line)
        except OSError as error:
            raise CommError("connection to {} lost while sending: {}".format(
                self.address, _reason(error))) from error

    def receive(self, timeout_s):
        deadline = time.monotonic() + timeout_s
        while b"\n" not in self._buffer:
            if len(self._buffer) > MAX_LINE_BYTES:
                raise CommError("message from {} is longer than {} bytes without a newline".format(
                    self.address, MAX_LINE_BYTES))
            remaining = deadline - time.monotonic()
            if remaining <= 0:
                raise CommTimeoutError("no message from {} within {} s".format(self.address, timeout_s))
            try:
                self._sock.settimeout(remaining)
                chunk = self._sock.recv(4096)
            except socket.timeout as error:
                raise CommTimeoutError("no message from {} within {} s".format(
                    self.address, timeout_s)) from error
            except OSError as error:
                raise CommError("connection to {} lost while receiving: {}".format(
                    self.address, _reason(error))) from error
            if not chunk:
                raise CommError("connection closed by {} (the ESP log shows why)".format(self.address))
            self._buffer += chunk
        line, self._buffer = self._buffer.split(b"\n", 1)
        return decode_line(line, self.address)

    def close(self):
        try:
            self._sock.close()
        except OSError:
            pass  # closing is best effort; the run's result is already decided


def decode_line(line, source):
    """The JSON object of one line (bytes, without the newline); CommError if it is not one."""
    try:
        message = json.loads(line.decode("utf-8"))
    except (UnicodeDecodeError, ValueError) as error:
        raise CommError("invalid message from {}: not JSON: {!r}".format(source, line[:200])) from error
    if not isinstance(message, dict):
        raise CommError("invalid message from {}: not a JSON object: {!r}".format(source, line[:200]))
    return message


def _reason(error):
    return str(error) or type(error).__name__
