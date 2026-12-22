"""pytest setup: tests marked slow (a full simulation) run only with --runslow.

    python -m pytest tests -q              # fast tests only
    python -m pytest tests -q --runslow    # everything; required before a commit
"""

import pytest


def pytest_addoption(parser):
    parser.addoption("--runslow", action="store_true", default=False,
                     help="also run the tests marked slow (full simulations)")


def pytest_configure(config):
    config.addinivalue_line("markers", "slow: runs a full simulation; skipped unless --runslow")


def pytest_collection_modifyitems(config, items):
    if config.getoption("--runslow"):
        return
    skip = pytest.mark.skip(reason="full simulation: run with --runslow")
    for item in items:
        if "slow" in item.keywords:
            item.add_marker(skip)
