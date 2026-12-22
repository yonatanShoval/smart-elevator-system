"""pytest setup: tests marked slow (a full simulation) run only with --runslow.

    python -m pytest tests -q              # fast tests only
    python -m pytest tests -q --runslow    # everything; required before a commit

Tests marked hardware need a real ESP32 and run only when its address is given:

    python -m pytest tests/test_hil.py -q --runslow --esp32-host 172.20.10.4
"""

import pytest


def pytest_addoption(parser):
    parser.addoption("--runslow", action="store_true", default=False,
                     help="also run the tests marked slow (full simulations)")
    parser.addoption("--esp32-host", default=None,
                     help="IP of a real ESP32 running esp32/main.py; enables the hardware tests")
    parser.addoption("--esp32-port", type=int, default=5050,
                     help="TCP port of the ESP32 (default: %(default)s)")


def pytest_configure(config):
    config.addinivalue_line("markers", "slow: runs a full simulation; skipped unless --runslow")
    config.addinivalue_line("markers", "hardware: needs a real ESP32; skipped unless --esp32-host")


def pytest_collection_modifyitems(config, items):
    skip_slow = pytest.mark.skip(reason="full simulation: run with --runslow")
    skip_hardware = pytest.mark.skip(reason="needs a real ESP32: run with --esp32-host <IP>")
    for item in items:
        if "slow" in item.keywords and not config.getoption("--runslow"):
            item.add_marker(skip_slow)
        if "hardware" in item.keywords and config.getoption("--esp32-host") is None:
            item.add_marker(skip_hardware)
