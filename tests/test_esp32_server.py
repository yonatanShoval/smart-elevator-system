"""The ESP32 firmware (esp32/), run under CPython: the same files the board runs.

Covers the message dispatch, the checks of every message, the line framing, the
on-board timing, a real TCP session, the WiFi step with a fake network module,
the secrets rules, and the MicroPython rules of the firmware files.
"""

import ast
import json
import socket
import sys
import threading
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parents[1]
ESP32 = ROOT / "esp32"
if str(ESP32) not in sys.path:
    sys.path.append(str(ESP32))  # last, as on the board: the files sit next to src/

import compat  # noqa: E402
import fake_esp  # noqa: E402
import main as board_main  # noqa: E402
import server  # noqa: E402
import timing  # noqa: E402
import wifi  # noqa: E402

from src.algorithm.etd import ETDAllocator  # noqa: E402
from src.models.io import load_config, load_config_data  # noqa: E402
from src.models.messages import ElevatorState, Request  # noqa: E402

EXAMPLE = ROOT / "config" / "example.config.json"


def configured():
    s = server.AllocatorServer(log=lambda line: None)
    s.handle(load_config_data(EXAMPLE))
    return s


# ---- dispatch ----

def test_same_answers_as_the_local_allocator():
    s = configured()
    local = ETDAllocator(load_config(EXAMPLE))
    messages = [ElevatorState("E1", 0.0, 0, []), ElevatorState("E2", 0.0, 10, []),
                Request("R1", 3.1, 0, 7), Request("R2", 9.85, 0, 12), Request("R3", 10.0, 12, 0)]
    for message in messages:
        wire = json.loads(json.dumps(message.to_dict()))  # what arrives over the link
        if isinstance(message, Request):
            assert s.handle(wire) == local.allocate(message).to_dict()
        else:
            assert s.handle(wire) is None
            local.update(message)
    assert len(s.stats.times_us) == 3


REQUEST = {"request_id": "R1", "time_s": 3.1, "src": 0, "dst": 7}
STATE = {"elevator_id": "E1", "time_s": 0.0, "floor": 0, "queue": []}


@pytest.mark.parametrize("message, reason", [
    (dict(REQUEST, extra=1), "expected keys"),
    (dict(REQUEST, src="0"), "src and dst must be integers"),
    (dict(REQUEST, dst=True), "src and dst must be integers"),
    (dict(REQUEST, time_s=-1), "time_s must be a number >= 0"),
    (dict(REQUEST, request_id=""), "non-empty string"),
    (dict(REQUEST, dst=0), "src equals dst"),
    (dict(REQUEST, src=-2, dst=25), "no elevator serves both"),
    (dict(STATE, elevator_id="E9"), "unknown elevator E9"),
    (dict(STATE, queue="12"), "queue must be a list of integers"),
    (dict(STATE, queue=[1.5]), "queue must be a list of integers"),
    (dict(STATE, floor=1.0), "floor must be an integer"),
    (dict(STATE, persons=-1), "persons must be an integer >= 0"),
    (dict(STATE, load_kg="heavy"), "load_kg must be a number >= 0"),
    (dict(STATE, time_s=None), "time_s must be a number >= 0"),
    ({"hello": 1}, "unknown message"),
    ([1, 2], "must be a JSON object"),
], ids=["req-extra-key", "req-src-string", "req-dst-bool", "req-negative-time", "req-empty-id",
        "req-src-equals-dst", "req-no-elevator", "state-unknown-elevator", "state-queue-string",
        "state-queue-float", "state-floor-float", "state-persons-negative", "state-load-string",
        "state-time-null", "unknown", "not-object"])
def test_invalid_message_is_a_protocol_error(message, reason):
    with pytest.raises(server.ProtocolError, match=reason):
        configured().handle(message)


def test_configuration_must_come_first():
    with pytest.raises(server.ProtocolError, match="configuration must come first"):
        server.AllocatorServer(log=lambda line: None).handle(REQUEST)


def test_configuration_only_once():
    with pytest.raises(server.ProtocolError, match="sent twice"):
        configured().handle(load_config_data(EXAMPLE))


@pytest.mark.parametrize("change, reason", [
    (lambda d: d.update(extra=1), "expected keys"),
    (lambda d: d["building"]["elevators"][0].update(initial_floor=99), "initial_floor 99 is not served"),
    (lambda d: d["building"].pop("name"), "KeyError"),
], ids=["extra-root-key", "rule-3", "missing-key"])
def test_invalid_configuration(change, reason):
    data = load_config_data(EXAMPLE)
    change(data)
    with pytest.raises(server.ProtocolError, match=reason):
        server.AllocatorServer(log=lambda line: None).handle(data)


# ---- framing ----

class Chunks:
    """A connection whose recv returns the given chunks, then b"" (closed)."""

    def __init__(self, *chunks):
        self.chunks = list(chunks)

    def recv(self, size):
        return self.chunks.pop(0) if self.chunks else b""


def test_line_reader_splits_and_joins():
    reader = server.LineReader(Chunks(b'{"a"', b':1}\r\n{"b":2}\n'))
    assert [reader.readline(), reader.readline(), reader.readline()] == [b'{"a":1}', b'{"b":2}', None]


def test_line_reader_closed_mid_message():
    with pytest.raises(server.ProtocolError, match="middle of a message"):
        server.LineReader(Chunks(b'{"a":')).readline()


def test_line_reader_too_long():
    with pytest.raises(server.ProtocolError, match="longer than 8 bytes"):
        server.LineReader(Chunks(b"x" * 20), max_bytes=8).readline()


# ---- timing and compat ----

def test_summary_line():
    stats = timing.AllocationStats()
    for us in (1000, 2000, 3000, 4000):
        stats.add(us)
    assert stats.summary_line() == "ALLOC SUMMARY count=4 mean_ms=2.500 p95_ms=4.000 max_ms=4.000"
    assert timing.AllocationStats().summary_line() == "ALLOC SUMMARY count=0"


def test_compat_on_cpython():
    start = compat.ticks_us()
    assert compat.ticks_diff(compat.ticks_us(), start) >= 0
    assert compat.PLATFORM == "cpython" and not compat.MICROPYTHON
    assert compat.float_bits() == 64
    assert compat.free_memory() is None
    assert compat.is_timeout(TimeoutError()) and not compat.is_timeout(OSError(104, "reset"))


# ---- a real TCP session ----

def start_server(max_clients):
    lines = []
    listening = threading.Event()

    def log(line):
        lines.append(line)
        if line.startswith("LISTENING"):
            listening.set()

    s = server.AllocatorServer(host="127.0.0.1", port=0, log=log, verbose=True)
    thread = threading.Thread(target=s.serve_forever, args=(max_clients,), daemon=True)
    thread.start()
    assert listening.wait(5)
    return s, thread, lines


def send(conn, message):
    conn.sendall((json.dumps(message) + "\n").encode())


def test_tcp_session_then_error_then_next_client():
    s, thread, lines = start_server(max_clients=2)
    with socket.create_connection(("127.0.0.1", s.port), timeout=5) as conn:
        reader = conn.makefile("rb")
        send(conn, load_config_data(EXAMPLE))
        send(conn, STATE)
        send(conn, REQUEST)
        assert json.loads(reader.readline()) == {"request_id": "R1", "elevator_id": "E1"}
        conn.sendall(b"garbage\n")
        assert reader.readline() == b""  # the server closed the connection
    with socket.create_connection(("127.0.0.1", s.port), timeout=5) as conn:
        reader = conn.makefile("rb")
        send(conn, REQUEST)  # a new client must send the configuration again
        assert reader.readline() == b""
    thread.join(5)
    assert not thread.is_alive()
    text = "\n".join(lines)
    assert "CONFIG building=Ariel Tower elevators=2 seed=42" in text
    assert "ALLOC R1 -> E1" in text
    assert "ERROR protocol: not JSON" in text
    assert "ERROR protocol: the configuration must come first" in text
    assert [line.split()[2] for line in lines if line.startswith("ALLOC SUMMARY")] == ["count=1", "count=0"]


def test_fake_esp_reports_a_busy_port(capsys):
    busy = socket.socket()
    busy.bind(("127.0.0.1", 0))
    busy.listen(1)
    try:
        assert fake_esp.main(["--port", str(busy.getsockname()[1])]) == 1
    finally:
        busy.close()
    assert "cannot listen on 127.0.0.1" in capsys.readouterr().err


# ---- WiFi ----

PASSWORD = "s3cret-Pa55"


class FakeNetwork:
    """Stands in for MicroPython's network module; statuses are returned in order."""

    STA_IF = 0
    STAT_CONNECTING = 1001
    STAT_WRONG_PASSWORD = 202
    STAT_NO_AP_FOUND = 201
    STAT_GOT_IP = 1010

    def __init__(self, statuses, connected_after=None, already=False):
        self.statuses = list(statuses)
        self.connected_after = connected_after
        self.already = already
        self.connect_calls = []
        self.polls = 0
        network = self

        class WLAN:
            def __init__(self, interface):
                pass

            def active(self, on):
                pass

            def isconnected(self):
                return network.already or (network.connected_after is not None
                                           and network.polls >= network.connected_after)

            def connect(self, ssid, password):
                network.connect_calls.append((ssid, password))

            def status(self):
                network.polls += 1
                return network.statuses.pop(0) if network.statuses else network.STAT_CONNECTING

            def ifconfig(self):
                return ("172.20.10.4", "255.255.255.240", "172.20.10.1", "172.20.10.1")

        self.WLAN = WLAN


def run_connect(network, timeout_s=1.0):
    lines = []
    try:
        ip = wifi.connect("MyPhone", PASSWORD, timeout_s, lines.append, network, sleep=lambda s: None)
        return ip, lines, None
    except wifi.WifiError as error:
        return None, lines, str(error)


def test_wifi_ok_prints_the_ip_and_never_the_password():
    network = FakeNetwork([1001, 1001], connected_after=2)
    ip, lines, error = run_connect(network)
    assert error is None and ip == "172.20.10.4"
    assert lines[-1] == "WIFI OK ssid=MyPhone ip=172.20.10.4"
    assert network.connect_calls == [("MyPhone", PASSWORD)]
    assert PASSWORD not in "\n".join(lines)


@pytest.mark.parametrize("status, reason", [(202, "WRONG_PASSWORD"), (201, "NO_AP_FOUND")])
def test_wifi_failure_gives_the_reason_without_the_password(status, reason):
    ip, lines, error = run_connect(FakeNetwork([1001, status]))
    assert ip is None and "WIFI FAIL ssid=MyPhone reason={}".format(reason) in error
    assert PASSWORD not in error and PASSWORD not in "\n".join(lines)


def test_wifi_timeout_mentions_the_network_rules():
    ip, _, error = run_connect(FakeNetwork([]), timeout_s=1.0)
    assert ip is None and "reason=TIMEOUT" in error
    assert "2.4 GHz" in error and "device-to-device" in error


def test_wifi_already_connected():
    network = FakeNetwork([], already=True)
    assert run_connect(network)[0] == "172.20.10.4"
    assert network.connect_calls == []


# ---- the board's main program ----

class Secrets:
    WIFI_SSID = "MyPhone"
    WIFI_PASSWORD = PASSWORD
    PORT = 6000


def test_main_prints_the_command_for_the_pc(monkeypatch, capsys):
    started = []

    class Server:
        def __init__(self, **kwargs):
            started.append(kwargs)

        def serve_forever(self):
            pass

    monkeypatch.setitem(sys.modules, "secrets", Secrets)
    monkeypatch.setattr(board_main, "connect", lambda ssid, password: "172.20.10.4")
    monkeypatch.setattr(board_main, "AllocatorServer", Server)
    board_main.main()
    out = capsys.readouterr().out
    assert "--allocator remote --host 172.20.10.4 --port 6000" in out
    assert PASSWORD not in out
    assert started == [{"host": "0.0.0.0", "port": 6000, "remind_s": board_main.REMIND_S,
                        "advertise": "172.20.10.4"}]


def test_main_without_secrets(monkeypatch, capsys):
    monkeypatch.setitem(sys.modules, "secrets", None)  # import secrets fails, as on a fresh board
    board_main.main()
    assert "secrets.py is missing" in capsys.readouterr().out


def test_main_wifi_failure(monkeypatch, capsys):
    def fail(ssid, password):
        raise wifi.WifiError("WIFI FAIL ssid=MyPhone reason=NO_AP_FOUND")

    monkeypatch.setitem(sys.modules, "secrets", Secrets)
    monkeypatch.setattr(board_main, "connect", fail)
    board_main.main()
    out = capsys.readouterr().out
    assert "reason=NO_AP_FOUND" in out and PASSWORD not in out


# ---- secrets and MicroPython rules ----

def test_only_the_secrets_template_is_committed():
    text = (ESP32 / "secrets.example.py").read_text(encoding="utf-8")
    assert "2.4 GHz" in text and "client isolation" in text and "Maximize Compatibility" in text
    ignored = (ROOT / ".gitignore").read_text(encoding="utf-8").splitlines()
    assert "esp32/secrets.py" in ignored


PC_ONLY = ("fake_esp.py", "deploy.py")
BOARD_FILES = sorted(p for p in ESP32.glob("*.py") if p.name not in PC_ONLY)
BOARD_MODULES = ("json", "math", "random", "sys", "time", "socket", "gc", "network", "src",
                 "compat", "server", "timing", "wifi", "secrets")


@pytest.mark.parametrize("path", BOARD_FILES, ids=lambda p: p.name)
def test_board_files_follow_the_micropython_rules(path):
    tree = ast.parse(path.read_text(encoding="utf-8"))
    for node in ast.walk(tree):
        if isinstance(node, ast.Import):
            modules = [alias.name for alias in node.names]
        elif isinstance(node, ast.ImportFrom):
            modules = [node.module]
        else:
            modules = []
        for module in modules:
            assert module.split(".")[0] in BOARD_MODULES, module
        if isinstance(node, ast.Call) and isinstance(node.func, ast.Name):
            assert node.func.id != "open", "file access in {}".format(path.name)
        assert not isinstance(node, ast.JoinedStr), "f-string in {}".format(path.name)
