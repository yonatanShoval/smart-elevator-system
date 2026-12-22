"""Hardware in the loop (testing_strategy.md section 6): Mode A against Mode B.

Fake ESP (slow): the firmware's server code runs under CPython in a separate
process, and the simulator talks to it over TCP through RemoteAllocator. Its
output.csv must be byte-identical to the local ETD run: same configuration,
requests and seed, and the same floats (64-bit on both sides).

Real ESP32 (hardware, needs --esp32-host): the same runs over WiFi. The board's
floats are 32-bit, so a near-tie can go the other way; the test requires a valid
run and reports the share of equal ASSIGN rows instead of requiring all of them.
"""

import json
import subprocess
import sys
from pathlib import Path

import pytest

from src.generator.request_generator import RequestGenerator
from src.models.io import load_config, load_config_data, read_output_csv
from src.simulator.__main__ import main

ROOT = Path(__file__).resolve().parents[1]
DATA = ROOT / "data"
EXAMPLE = ROOT / "config" / "example.config.json"

RUNS = [("requests.csv", "off"), ("requests_up_peak.csv", "on"), ("requests_down_peak.csv", "off")]


def start_fake_esp(*extra):
    """The fake ESP as a separate process on a free port: (process, port)."""
    process = subprocess.Popen(
        [sys.executable, "-u", str(ROOT / "esp32" / "fake_esp.py"), "--port", "0"] + list(extra),
        stdout=subprocess.PIPE, stderr=subprocess.PIPE, text=True, cwd=str(ROOT))
    first = process.stdout.readline()  # LISTENING 127.0.0.1:PORT platform=cpython float=64-bit
    assert first.startswith("LISTENING 127.0.0.1:"), first + process.stderr.read()
    return process, int(first.split()[1].rsplit(":", 1)[1])


@pytest.fixture(scope="module")
def fake_esp():
    process, port = start_fake_esp()
    yield port
    process.kill()
    process.wait()


def run_both(tmp_path, requests, parking, host, port, config=EXAMPLE):
    """(local output.csv bytes, remote output.csv bytes)."""
    local, remote = tmp_path / "local.csv", tmp_path / "remote.csv"
    common = ["--config", str(config), "--requests", str(requests), "--parking", parking]
    assert main(["run", "--allocator", "etd", "--out", str(local)] + common) == 0
    assert main(["run", "--allocator", "remote", "--host", host, "--port", str(port),
                 "--out", str(remote)] + common) == 0
    return local.read_bytes(), remote.read_bytes()


def heavy_load(tmp_path):
    """(config, requests) of test_simulator.py's heavy load: 4 persons per car, boarding
    std 4 s, seed 3, 12 calls a minute for 300 s. Long queues: the slowest allocations.

    ETD itself avoids full cars (it skips an elevator reported full), so no load makes it
    re-request; the full-car path is tested with test allocators in test_simulator.py.
    """
    data = load_config_data(EXAMPLE)
    data["seed"] = 3
    for elevator in data["building"]["elevators"]:
        elevator["max_persons"] = 4
        elevator["boarding_time_s"]["std"] = 4.0
    config_path = tmp_path / "heavy.config.json"
    config_path.write_text(json.dumps(data), encoding="utf-8")
    generator = RequestGenerator(load_config(config_path))
    requests_path = tmp_path / "requests_heavy.csv"
    generator.save(requests_path, generator.generate(300, 12, "up_peak"))
    return config_path, requests_path


@pytest.mark.slow
@pytest.mark.parametrize("name, parking", RUNS, ids=[r[0] + "-parking-" + r[1] for r in RUNS])
def test_fake_esp_gives_the_identical_output(fake_esp, tmp_path, name, parking):
    local, remote = run_both(tmp_path, DATA / name, parking, "127.0.0.1", fake_esp)
    assert remote == local


@pytest.mark.slow
def test_fake_esp_identical_under_heavy_load(fake_esp, tmp_path):
    config, requests = heavy_load(tmp_path)
    local, remote = run_both(tmp_path, requests, "off", "127.0.0.1", fake_esp, config)
    assert remote == local


@pytest.mark.slow
def test_fake_esp_logs_the_board_timing(tmp_path, capsys):
    process, port = start_fake_esp("--once")
    out = tmp_path / "remote.csv"
    assert main(["run", "--allocator", "remote", "--host", "127.0.0.1", "--port", str(port),
                 "--out", str(out)]) == 0
    printed = capsys.readouterr().out
    log, _ = process.communicate(timeout=10)
    assert process.returncode == 0
    assert "CONFIG building=Ariel Tower elevators=2 seed=42" in log
    assert "ALLOC SUMMARY count=58 mean_ms=" in log  # 58 requests in data/requests.csv
    assert "Round trip to 127.0.0.1:{} (send Request -> receive Response, on the PC): count 58".format(
        port) in printed


@pytest.mark.slow
@pytest.mark.hardware
@pytest.mark.parametrize("name, parking", RUNS, ids=[r[0] + "-parking-" + r[1] for r in RUNS])
def test_real_esp32(request, tmp_path, name, parking):
    host = request.config.getoption("--esp32-host")
    port = request.config.getoption("--esp32-port")
    run_both(tmp_path, DATA / name, parking, host, port)  # a valid run: every check passed
    local = [r for r in read_output_csv(tmp_path / "local.csv") if r.event == "ASSIGN"]
    remote = dict((r.request_id, r.elevator_id)
                  for r in read_output_csv(tmp_path / "remote.csv") if r.event == "ASSIGN")
    equal = sum(1 for r in local if remote.get(r.request_id) == r.elevator_id)
    print("{}: {} of {} ASSIGN rows equal to the PC ({:.1f}%)".format(
        name, equal, len(local), 100.0 * equal / len(local)))
