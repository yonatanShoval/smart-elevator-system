"""Tests for src/models/io.py."""

import json
import warnings
from pathlib import Path

import pytest

from src.models.config import ConfigError
from src.models.io import load_config, read_requests_csv, write_requests_csv
from src.models.messages import Request

EXAMPLE = Path(__file__).parent.parent / "config" / "example.config.json"
HEADER = "request_id,time_s,src,dst\n"


@pytest.fixture
def csv_path(tmp_path):
    return tmp_path / "requests.csv"


def test_load_example_config():
    assert load_config(EXAMPLE).seed == 42


@pytest.mark.parametrize("change, message", [
    (lambda d: d.update(extra=1), "extra"),
    (lambda d: d.pop("seed"), "seed"),
    (lambda d: d["building"]["elevators"][0].update(max_persons="13"), "max_persons"),
    (lambda d: d["building"]["metadata"].update(lobby_floor=99), "lobby_floor 99"),
])
def test_load_config_rejects_invalid_file(tmp_path, change, message):
    data = json.loads(EXAMPLE.read_text(encoding="utf-8"))
    change(data)
    path = tmp_path / "config.json"
    path.write_text(json.dumps(data), encoding="utf-8")
    with pytest.raises(ConfigError, match=message):
        load_config(path)


def test_load_config_rejects_broken_json(tmp_path):
    path = tmp_path / "config.json"
    path.write_text("{", encoding="utf-8")
    with pytest.raises(ConfigError, match="not valid JSON"):
        load_config(path)


def test_write_matches_contract_example(csv_path):
    # Given out of order on purpose: writing sorts.
    write_requests_csv(csv_path, [Request("R2", 9.85, 0, 12), Request("R1", 3.1, 0, 7)])
    assert csv_path.read_bytes().decode("utf-8") == HEADER + "R1,3.10,0,7\nR2,9.85,0,12\n"


def test_write_then_read_gives_same_requests(csv_path):
    requests = [Request("R1", 3.1, 0, 7), Request("R2", 9.85, -2, 12)]
    write_requests_csv(csv_path, requests)
    assert [r.to_dict() for r in read_requests_csv(csv_path)] == [r.to_dict() for r in requests]


def test_equal_times_are_ordered_by_id_as_string(csv_path):
    write_requests_csv(csv_path, [Request("R2", 5.0, 0, 7), Request("R10", 5.0, 0, 12)])
    # As strings, "R10" < "R2". Reading must accept this order without a warning.
    with warnings.catch_warnings():
        warnings.simplefilter("error")
        requests = read_requests_csv(csv_path)
    assert [r.request_id for r in requests] == ["R10", "R2"]


def test_equal_times_in_other_order_warn_and_keep_file_order(csv_path):
    csv_path.write_text(HEADER + "R2,5.00,0,7\nR10,5.00,0,12\n", encoding="utf-8")
    with pytest.warns(UserWarning, match="R10 appears after R2"):
        requests = read_requests_csv(csv_path)
    assert [r.request_id for r in requests] == ["R2", "R10"]


def test_times_that_become_equal_after_rounding(csv_path):
    # Before rounding R2 is earlier; in the file both are 5.00, so R1 is first.
    write_requests_csv(csv_path, [Request("R2", 5.001, 0, 7), Request("R1", 5.004, 0, 12)])
    assert [r.request_id for r in read_requests_csv(csv_path)] == ["R1", "R2"]


@pytest.mark.parametrize("content, message", [
    ("", "wrong header"),
    ("id,time_s,src,dst\n", "wrong header"),
    (HEADER + "R1,3.10,0\n", "line 2"),
    (HEADER + "R1,abc,0,7\n", "line 2"),
    (HEADER + "R1,3.10,0.5,7\n", "line 2"),
    (HEADER + "R1,-1.00,0,7\n", "minimum"),
    (HEADER + "R1,nan,0,7\n", "not finite"),
    (HEADER + "R1,3.10,7,7\n", "src equals dst"),
    (HEADER + "R1,3.10,0,7\nR1,4.00,0,7\n", "duplicate"),
    (HEADER + "R1,9.00,0,7\nR2,3.00,0,7\n", "not sorted"),
])
def test_read_rejects_invalid_file(csv_path, content, message):
    csv_path.write_text(content, encoding="utf-8")
    with pytest.raises(ValueError, match=message):
        read_requests_csv(csv_path)


def test_write_rejects_invalid_requests_without_creating_file(csv_path):
    with pytest.raises(ValueError, match="src equals dst"):
        write_requests_csv(csv_path, [Request("R1", 1.0, 3, 3)])
    assert not csv_path.exists()
