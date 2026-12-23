"""GUI single mode with --allocator remote: the same RemoteAllocator, tested with the fake ESP."""

import sys
import threading
from pathlib import Path

import pytest

from src.gui import __main__ as gui
from src.gui import constants as C
from src.gui.view import run_live
from src.models.io import load_config, read_requests_csv

ROOT = Path(__file__).resolve().parents[1]
ESP32 = ROOT / "esp32"
if str(ESP32) not in sys.path:
    sys.path.append(str(ESP32))

import server  # noqa: E402  (the firmware's server, as in the fake ESP)


def start_fake_esp():
    listening = threading.Event()
    lines = []

    def log(line):
        lines.append(line)
        if line.startswith("LISTENING"):
            listening.set()

    fake = server.AllocatorServer(host="127.0.0.1", port=0, log=log)
    threading.Thread(target=fake.serve_forever, args=(1,), daemon=True).start()
    assert listening.wait(5)
    return fake, lines


@pytest.mark.slow
def test_remote_single_view_equals_the_local_etd_view(capsys):
    fake, lines = start_fake_esp()
    args = gui.apply_defaults(gui.build_parser(), gui.build_parser().parse_args(
        ["--mode", "single", "--allocator", "remote", "--host", "127.0.0.1",
         "--port", str(fake.port), "--demo"]))
    views, warning = gui.load_views(args)
    (remote,) = views
    local = run_live(load_config(C.DEMO_CONFIG), read_requests_csv(C.DEMO_REQUESTS), "etd")
    assert warning is None
    assert remote.name == "ETD on ESP32"
    assert [r.to_dict() for r in remote.model.rows] == [r.to_dict() for r in local.model.rows]
    assert "Round trip to 127.0.0.1:{}".format(fake.port) in capsys.readouterr().out
    assert any(line.startswith("CONFIG building=") for line in lines)


@pytest.mark.parametrize("argv, message", [
    (["--mode", "single", "--allocator", "remote"], "needs --host"),
    (["--mode", "race", "--allocator", "remote", "--host", "127.0.0.1"], "is for --mode single"),
    (["--mode", "single", "--allocator", "remote", "--host", "127.0.0.1", "--timeout", "0"],
     "--timeout must be positive"),
])
def test_remote_argument_errors(argv, message, capsys):
    with pytest.raises(SystemExit):
        gui.main(argv)
    assert message in capsys.readouterr().err


def test_remote_cannot_connect_fails_loudly(capsys):
    pytest.importorskip("pygame")
    import socket
    sock = socket.socket()
    sock.bind(("127.0.0.1", 0))
    port = sock.getsockname()[1]
    sock.close()
    assert gui.main(["--mode", "single", "--allocator", "remote", "--host", "127.0.0.1",
                     "--port", str(port), "--timeout", "1", "--demo"]) == 1
    assert "cannot connect to 127.0.0.1:{}".format(port) in capsys.readouterr().err
