"""The PC side of Task 11: WifiTransport and RemoteAllocator (low_level_design.md 4).

Real TCP sockets on 127.0.0.1 with a scripted server thread, and an in-memory
transport for the allocator logic. Every failure must raise CommError; nothing
falls back to a local allocator.
"""

import socket
import threading
import time
from pathlib import Path

import pytest

from src.algorithm.routing import BestInsertionRouting
from src.comm.remote_allocator import RemoteAllocator
from src.comm.transport import (
    MAX_LINE_BYTES, CommError, CommTimeoutError, Transport, WifiTransport,
)
from src.models.config import ConfigError
from src.models.io import load_config_data
from src.models.messages import ElevatorState, Request
from src.simulator.__main__ import main

ROOT = Path(__file__).resolve().parents[1]
EXAMPLE = ROOT / "config" / "example.config.json"


class ScriptedServer:
    """A one-client TCP server on 127.0.0.1; handler(conn) runs in a thread."""

    def __init__(self, handler):
        self.sock = socket.socket()
        self.sock.bind(("127.0.0.1", 0))
        self.sock.listen(1)
        self.port = self.sock.getsockname()[1]
        self.received = []
        self.thread = threading.Thread(target=self._run, args=(handler,), daemon=True)
        self.thread.start()

    def _run(self, handler):
        conn, _ = self.sock.accept()
        try:
            handler(self, conn)
        except OSError:
            pass  # the client may close first
        finally:
            conn.close()
            self.sock.close()

    def join(self):
        self.thread.join(5)


def free_port():
    """A port with nothing listening on it."""
    sock = socket.socket()
    sock.bind(("127.0.0.1", 0))
    port = sock.getsockname()[1]
    sock.close()
    return port


def read_lines(server, conn, count):
    reader = conn.makefile("rb")
    for _ in range(count):
        server.received.append(reader.readline())


# ---- WifiTransport ----

def test_send_writes_one_compact_json_line():
    server = ScriptedServer(lambda s, c: read_lines(s, c, 1))
    transport = WifiTransport("127.0.0.1", server.port)
    transport.send({"request_id": "R1", "time_s": 3.1, "src": 0, "dst": 7})
    server.join()
    transport.close()
    assert server.received == [b'{"request_id":"R1","time_s":3.1,"src":0,"dst":7}\n']


def test_receive_joins_a_split_message_and_splits_joined_ones():
    def handler(server, conn):
        conn.sendall(b'{"a":1}\n{"b"')
        time.sleep(0.05)
        conn.sendall(b':2}\n')
        time.sleep(0.2)

    server = ScriptedServer(handler)
    transport = WifiTransport("127.0.0.1", server.port)
    assert transport.receive(2.0) == {"a": 1}
    assert transport.receive(2.0) == {"b": 2}
    transport.close()
    server.join()


def test_nagle_is_off():
    server = ScriptedServer(lambda s, c: None)
    transport = WifiTransport("127.0.0.1", server.port)
    assert transport._sock.getsockopt(socket.IPPROTO_TCP, socket.TCP_NODELAY) != 0
    transport.close()


def test_receive_times_out_loudly():
    done = threading.Event()
    server = ScriptedServer(lambda s, c: done.wait(5))
    transport = WifiTransport("127.0.0.1", server.port)
    with pytest.raises(CommTimeoutError, match="within 0.2 s") as info:
        transport.receive(0.2)
    assert isinstance(info.value, TimeoutError)
    done.set()
    transport.close()
    server.join()


def test_connection_closed_by_the_server():
    server = ScriptedServer(lambda s, c: None)
    transport = WifiTransport("127.0.0.1", server.port)
    server.join()
    with pytest.raises(CommError, match="connection closed by 127.0.0.1"):
        transport.receive(2.0)
    transport.close()


@pytest.mark.parametrize("line", [b"not json\n", b"[1, 2]\n", b"\xff\xfe\n"],
                         ids=["not-json", "not-object", "not-utf8"])
def test_invalid_message_is_an_error(line):
    server = ScriptedServer(lambda s, c: (c.sendall(line), time.sleep(0.2)))
    transport = WifiTransport("127.0.0.1", server.port)
    with pytest.raises(CommError, match="invalid message"):
        transport.receive(2.0)
    transport.close()
    server.join()


def test_line_without_newline_too_long():
    server = ScriptedServer(lambda s, c: (c.sendall(b"x" * (MAX_LINE_BYTES + 10)), time.sleep(0.3)))
    transport = WifiTransport("127.0.0.1", server.port)
    with pytest.raises(CommError, match="longer than"):
        transport.receive(2.0)
    transport.close()
    server.join()


def test_cannot_connect_names_the_address_and_the_network_rules():
    port = free_port()
    with pytest.raises(CommError) as info:
        WifiTransport("127.0.0.1", port, timeout_s=1.0)
    message = str(info.value)
    assert "cannot connect to 127.0.0.1:{}".format(port) in message
    assert "2.4 GHz" in message and "device-to-device" in message
    assert isinstance(info.value, OSError)  # the command line reports it as "error: ..."


def test_transport_interface_is_not_implemented():
    for call in (lambda t: t.send({}), lambda t: t.receive(1.0), lambda t: t.close()):
        with pytest.raises(NotImplementedError):
            call(Transport())


# ---- RemoteAllocator ----

class FakeTransport(Transport):
    """In memory: records what is sent; replies are dicts or exceptions, in order."""

    def __init__(self, replies=()):
        self.sent = []
        self.replies = list(replies)
        self.closed = False

    def send(self, message):
        self.sent.append(message)

    def receive(self, timeout_s):
        if not self.replies:
            raise CommTimeoutError("no message from fake within {} s".format(timeout_s))
        reply = self.replies.pop(0)
        if isinstance(reply, Exception):
            raise reply
        return reply

    def close(self):
        self.closed = True


def remote(replies=()):
    transport = FakeTransport(replies)
    return RemoteAllocator(transport, load_config_data(EXAMPLE), timeout_s=0.5), transport


def test_configuration_is_sent_first_exactly_as_loaded():
    allocator, transport = remote()
    assert transport.sent == [load_config_data(EXAMPLE)]
    assert isinstance(allocator.routing_policy(), BestInsertionRouting)


def test_allocate_sends_the_request_and_returns_the_response():
    allocator, transport = remote([{"request_id": "R1", "elevator_id": "E1"}])
    response = allocator.allocate(Request("R1", 3.1, 0, 7))
    assert transport.sent[1] == {"request_id": "R1", "time_s": 3.1, "src": 0, "dst": 7}
    assert (response.request_id, response.elevator_id) == ("R1", "E1")
    assert len(allocator.round_trip_times_s) == 1 and allocator.round_trip_times_s[0] >= 0


def test_update_sends_the_state_and_waits_for_nothing():
    allocator, transport = remote()
    allocator.update(ElevatorState("E1", 0.0, 0, [], persons=0))
    assert transport.sent[1] == {"elevator_id": "E1", "time_s": 0.0, "floor": 0, "queue": [],
                                 "persons": 0}
    allocator.close()
    assert transport.closed


@pytest.mark.parametrize("reply, reason", [
    ({"request_id": "R1", "elevator_id": "E1", "eta_s": 4.0}, "expected keys"),
    ({"request_id": "R1"}, "expected keys"),
    ({"request_id": "R2", "elevator_id": "E1"}, "answers request R2"),
    ({"request_id": "R1", "elevator_id": "E9"}, "unknown elevator E9"),
    ({"request_id": "R1", "elevator_id": "E2"}, "does not serve both floor 0 and floor 7"),
    ({"request_id": "R1", "elevator_id": 1}, "elevator_id is not a string"),
], ids=["extra-key", "missing-key", "wrong-id", "unknown-elevator", "rule-8", "not-string"])
def test_invalid_response_fails_loudly(reply, reason):
    allocator, _ = remote([reply])
    with pytest.raises(CommError, match="request R1: invalid Response") as info:
        allocator.allocate(Request("R1", 3.1, 0, 7))
    assert reason in str(info.value)


def test_timeout_fails_loudly_without_a_local_fallback():
    allocator, transport = remote([])
    with pytest.raises(CommTimeoutError, match="request R1: no Response"):
        allocator.allocate(Request("R1", 3.1, 0, 7))
    assert allocator.round_trip_times_s == []
    assert len(transport.sent) == 2  # the configuration and the request, nothing else


def test_lost_connection_keeps_its_type():
    allocator, _ = remote([CommError("connection closed by fake")])
    with pytest.raises(CommError, match="request R1: no Response: connection closed"):
        allocator.allocate(Request("R1", 3.1, 0, 7))


def test_invalid_configuration_is_rejected_before_sending():
    data = load_config_data(EXAMPLE)
    data["building"]["elevators"][0]["initial_floor"] = 99
    transport = FakeTransport()
    with pytest.raises(ConfigError):
        RemoteAllocator(transport, data)
    assert transport.sent == []


# ---- command line ----

def test_remote_needs_a_host(capsys):
    with pytest.raises(SystemExit):
        main(["run", "--allocator", "remote"])
    assert "--host" in capsys.readouterr().err


@pytest.mark.slow
def test_cli_cannot_connect(tmp_path, capsys):
    out = tmp_path / "out.csv"
    port = free_port()
    code = main(["run", "--allocator", "remote", "--host", "127.0.0.1", "--port", str(port),
                 "--timeout", "1", "--out", str(out)])
    assert code == 1
    assert "cannot connect to 127.0.0.1:{}".format(port) in capsys.readouterr().err
    assert not out.exists()


@pytest.mark.slow
def test_cli_connection_lost_in_the_middle(tmp_path, capsys):
    out = tmp_path / "out.csv"
    server = ScriptedServer(lambda s, c: read_lines(s, c, 4))  # configuration and 3 messages
    code = main(["run", "--allocator", "remote", "--host", "127.0.0.1", "--port", str(server.port),
                 "--out", str(out)])
    server.join()
    assert code == 1
    assert "connection" in capsys.readouterr().err
    assert not out.exists()  # no partial output.csv


@pytest.mark.slow
def test_cli_timeout(tmp_path, capsys):
    out = tmp_path / "out.csv"
    done = threading.Event()
    server = ScriptedServer(lambda s, c: done.wait(5))  # reads nothing, answers nothing
    code = main(["run", "--allocator", "remote", "--host", "127.0.0.1", "--port", str(server.port),
                 "--timeout", "0.3", "--out", str(out)])
    done.set()
    server.join()
    assert code == 1
    assert "no Response: no message from 127.0.0.1:{} within 0.3 s".format(server.port) \
        in capsys.readouterr().err
    assert not out.exists()
