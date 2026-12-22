"""Tests for src/models/io.py."""

import json
import warnings
from pathlib import Path

import pytest

from src.models.config import ConfigError
from src.models.io import (
    load_config,
    read_output_csv,
    read_requests_csv,
    write_output_csv,
    write_requests_csv,
)
from src.models.messages import OutputRow, Request

EXAMPLE = Path(__file__).parent.parent / "config" / "example.config.json"
HEADER = "request_id,time_s,src,dst\n"
OUT_HEADER = "request_id,time_s,src,dst,elevator_id,event,floor\n"

# R1 is the contract example (section 12); R2 is the worked example of
# allocation_method.md section 8.2, served by E2.
R1_LINES = "R1,3.10,0,7,E1,ASSIGN,0\nR1,5.10,0,7,E1,PICKUP,0\nR1,22.22,0,7,E1,DROPOFF,7\n"
CHRONOLOGICAL_LINES = (
    "R1,3.10,0,7,E1,ASSIGN,0\n"
    "R1,5.10,0,7,E1,PICKUP,0\n"
    "R2,9.85,0,12,E2,ASSIGN,0\n"
    "R1,22.22,0,7,E1,DROPOFF,7\n"
    "R2,22.98,0,12,E2,PICKUP,0\n"
    "R2,40.98,0,12,E2,DROPOFF,12\n"
)


def passenger(request_id, src, dst, elevator_id, assign, pickup=None, dropoff=None):
    """The output rows of one passenger; ASSIGN only when pickup is None."""
    rows = [OutputRow(request_id, assign, src, dst, elevator_id, "ASSIGN", src)]
    if pickup is not None:
        rows.append(OutputRow(request_id, pickup, src, dst, elevator_id, "PICKUP", src))
        rows.append(OutputRow(request_id, dropoff, src, dst, elevator_id, "DROPOFF", dst))
    return rows


@pytest.fixture
def csv_path(tmp_path):
    return tmp_path / "requests.csv"


@pytest.fixture
def out_path(tmp_path):
    return tmp_path / "output.csv"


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


def test_header_only_file_is_an_empty_request_list(csv_path):
    csv_path.write_text(HEADER, encoding="utf-8")
    assert read_requests_csv(csv_path) == []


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


# ---- output.csv ----

def test_write_output_matches_contract_example(out_path):
    # 22.2249 is rounded to 22.22, as in the contract.
    write_output_csv(out_path, passenger("R1", 0, 7, "E1", 3.1, 5.1, 22.2249))
    assert out_path.read_bytes().decode("utf-8") == OUT_HEADER + R1_LINES


def test_write_output_is_chronological(out_path):
    rows = passenger("R2", 0, 12, "E2", 9.85, 22.98, 40.98) + passenger("R1", 0, 7, "E1", 3.1, 5.1, 22.22)
    write_output_csv(out_path, rows)
    assert out_path.read_bytes().decode("utf-8") == OUT_HEADER + CHRONOLOGICAL_LINES


def test_rows_of_one_stop_are_together_dropoff_first(out_path):
    # At 22.22 E1 opens its doors at floor 7: R1 alights and R3 boards.
    rows = (passenger("R3", 7, 0, "E1", 10.0, 22.22, 40.0)
            + passenger("R1", 0, 7, "E1", 3.1, 5.1, 22.22))
    write_output_csv(out_path, rows)
    lines = out_path.read_text(encoding="utf-8").splitlines()
    assert lines[4:6] == ["R1,22.22,0,7,E1,DROPOFF,7", "R3,22.22,7,0,E1,PICKUP,7"]


def test_write_then_read_output_gives_same_rows(out_path):
    rows = passenger("R1", 0, 7, "E1", 3.1, 5.1, 22.22) + passenger("R2", 0, 12, "E2", 9.85, 22.98, 40.98)
    write_output_csv(out_path, rows)
    read_back = [r.to_dict() for r in read_output_csv(out_path)]
    assert sorted(read_back, key=str) == sorted((r.to_dict() for r in rows), key=str)


def test_read_output_accepts_other_order_and_sorts(out_path):
    # Grouped by request, as another group might write it.
    grouped = R1_LINES + "R2,9.85,0,12,E2,ASSIGN,0\nR2,22.98,0,12,E2,PICKUP,0\nR2,40.98,0,12,E2,DROPOFF,12\n"
    out_path.write_text(OUT_HEADER + grouped, encoding="utf-8")
    order = [r.request_id + " " + r.event for r in read_output_csv(out_path)]
    assert order == [
        "R1 ASSIGN", "R1 PICKUP", "R2 ASSIGN", "R1 DROPOFF", "R2 PICKUP", "R2 DROPOFF",
    ]


def test_assign_only_is_accepted(out_path):
    # R1 found E1 full and re-requested as R2 (contract section 9).
    rows = passenger("R1", 0, 7, "E1", 3.1) + passenger("R2", 0, 7, "E1", 30.0, 35.0, 55.0)
    write_output_csv(out_path, rows)
    assert [r.event for r in read_output_csv(out_path) if r.request_id == "R1"] == ["ASSIGN"]


@pytest.mark.parametrize("content", ["", HEADER])
def test_read_output_rejects_wrong_header(out_path, content):
    out_path.write_text(content, encoding="utf-8")
    with pytest.raises(ValueError, match="wrong header"):
        read_output_csv(out_path)


@pytest.mark.parametrize("lines, message", [
    ("R1,3.10,0,7,E1,ASSIGN\n", "line 2"),
    ("R1,3.10,0,7,E1,ASSIGN,0.5\n", "line 2"),
    ("R1,-1.00,0,7,E1,ASSIGN,0\n", "minimum"),
    ("R1,nan,0,7,E1,ASSIGN,0\n", "not finite"),
    ("R1,3.10,0,7,E1,BOARD,0\n", "is not one of"),
    ("R1,3.10,7,7,E1,ASSIGN,7\n", "src equals dst"),
    ("R1,3.10,0,7,E1,ASSIGN,3\n", "ASSIGN at floor 3, expected 0"),
    ("R1,22.22,0,7,E1,DROPOFF,0\n", "DROPOFF at floor 0, expected 7"),
    ("R1,5.10,0,7,E1,PICKUP,0\nR1,22.22,0,7,E1,DROPOFF,7\n", "no ASSIGN"),
    ("R1,3.10,0,7,E1,ASSIGN,0\nR1,5.10,0,7,E1,PICKUP,0\n", "together"),
    ("R1,3.10,0,7,E1,ASSIGN,0\nR1,22.22,0,7,E1,DROPOFF,7\n", "together"),
    ("R1,3.10,0,7,E1,ASSIGN,0\nR1,4.00,0,7,E1,ASSIGN,0\n", "ASSIGN appears twice"),
    ("R1,3.10,0,7,E1,ASSIGN,0\nR1,5.10,0,7,E2,PICKUP,0\nR1,22.22,0,7,E1,DROPOFF,7\n",
     "differ in elevator_id"),
    ("R1,3.10,0,7,E1,ASSIGN,0\nR1,5.10,0,8,E1,PICKUP,0\nR1,22.22,0,8,E1,DROPOFF,8\n",
     "differ in dst"),
    ("R1,3.10,0,7,E1,ASSIGN,0\nR1,22.22,0,7,E1,PICKUP,0\nR1,5.10,0,7,E1,DROPOFF,7\n",
     "ASSIGN <= PICKUP < DROPOFF"),
    ("R1,5.10,0,7,E1,ASSIGN,0\nR1,3.10,0,7,E1,PICKUP,0\nR1,22.22,0,7,E1,DROPOFF,7\n",
     "ASSIGN <= PICKUP < DROPOFF"),
])
def test_read_output_rejects_invalid_file(out_path, lines, message):
    out_path.write_text(OUT_HEADER + lines, encoding="utf-8")
    with pytest.raises(ValueError, match=message):
        read_output_csv(out_path)


def test_write_output_rejects_invalid_rows_without_creating_file(out_path):
    with pytest.raises(ValueError, match="together"):
        write_output_csv(out_path, passenger("R1", 0, 7, "E1", 3.1, 5.1, 22.22)[:2])
    assert not out_path.exists()
