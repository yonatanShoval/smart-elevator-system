"""Tests for src/simulator/metrics.py: waiting, travel and total time, percentiles,
the full-elevator link to the original request (open item 5), and allocation times."""

import pytest

from src.models.io import read_output_csv
from src.models.messages import OutputRow
from src.simulator.metrics import Metrics, percentile, summary
from tests.test_external_fixtures import files_of, short


def rows_of(*events):
    """OutputRows from (request_id, src, dst, elevator, event, time)."""
    rows = []
    for rid, src, dst, eid, event, time_s in events:
        floor = dst if event == "DROPOFF" else src
        rows.append(OutputRow(rid, time_s, src, dst, eid, event, floor))
    return rows


CONTRACT_EXAMPLE = rows_of(  # CONTRACT.md section 12
    ("R1", 0, 7, "E1", "ASSIGN", 3.10),
    ("R1", 0, 7, "E1", "PICKUP", 5.10),
    ("R1", 0, 7, "E1", "DROPOFF", 22.22),
)

# test_simulator.py, open item 5: E1 holds one person; R2 is left behind at 5.70.
FULL_ELEVATOR = rows_of(
    ("R1", 0, 5, "E1", "ASSIGN", 0.0),
    ("R1", 0, 5, "E1", "PICKUP", 2.0),
    ("R1", 0, 5, "E1", "DROPOFF", 16.62),
    ("R2", 0, 5, "E1", "ASSIGN", 0.0),
    ("R2-r1", 0, 5, "E1", "ASSIGN", 5.70),
    ("R2-r1", 0, 5, "E1", "PICKUP", 31.23),
    ("R2-r1", 0, 5, "E1", "DROPOFF", 45.85),
)


def test_contract_example():
    m = Metrics.compute(CONTRACT_EXAMPLE)
    assert m["passengers"] == 1
    assert m["full_car_events"] == 0
    assert m["waiting_s"]["mean"] == pytest.approx(2.00)
    assert m["travel_s"]["mean"] == pytest.approx(17.12)
    assert m["total_s"]["mean"] == pytest.approx(19.12)
    assert m["objective_j_s"] == pytest.approx(19.12)
    assert m["allocation_ms"] is None


def test_full_elevator_counts_from_the_original_request():
    m = Metrics.compute(FULL_ELEVATOR, reissued={"R2-r1": "R2"})
    assert m["passengers"] == 2  # R2 is one passenger, not two
    assert m["full_car_events"] == 1
    # R2: waiting 31.23 - 0.00, travel 45.85 - 31.23, total 45.85 (not 45.85 - 5.70).
    assert m["waiting_s"]["max"] == pytest.approx(31.23)
    assert m["travel_s"]["max"] == pytest.approx(14.62)
    assert m["total_s"]["max"] == pytest.approx(45.85)
    assert m["objective_j_s"] == pytest.approx(16.62 + 45.85)


def test_without_links_each_request_counts_on_its_own():
    # An output.csv of another group: the ASSIGN-only row is a full-car event,
    # and the re-request is timed from its own ASSIGN.
    m = Metrics.compute(FULL_ELEVATOR)
    assert m["passengers"] == 2
    assert m["full_car_events"] == 1
    assert m["total_s"]["max"] == pytest.approx(45.85 - 5.70)


def test_a_chain_of_re_requests_counts_once():
    rows = rows_of(
        ("R2", 0, 5, "E1", "ASSIGN", 0.0),
        ("R2-r1", 0, 5, "E1", "ASSIGN", 5.0),
        ("R2-r2", 0, 5, "E1", "ASSIGN", 9.0),
        ("R2-r2", 0, 5, "E1", "PICKUP", 30.0),
        ("R2-r2", 0, 5, "E1", "DROPOFF", 40.0),
    )
    m = Metrics.compute(rows, reissued={"R2-r1": "R2", "R2-r2": "R2"})
    assert (m["passengers"], m["full_car_events"]) == (1, 2)
    assert m["total_s"]["mean"] == pytest.approx(40.0)


@pytest.mark.parametrize("rows, reissued, message", [
    (FULL_ELEVATOR, {}, "R2: never picked up, and no re-request"),
    (FULL_ELEVATOR, {"R2-r9": "R2"}, "request R2-r9 has no rows"),
    (FULL_ELEVATOR, {"R2-r1": "R7"}, "request R7 has no rows"),
    (FULL_ELEVATOR, {"R2-r1": "R2", "R2": "R1"}, "R2 is itself a re-request"),
    (FULL_ELEVATOR, {"R2-r1": "R1"}, "picked up more than once"),
    (rows_of(("R1", 0, 5, "E1", "ASSIGN", 0.0), ("R1-r1", 0, 6, "E1", "ASSIGN", 1.0),
             ("R1-r1", 0, 6, "E1", "PICKUP", 2.0), ("R1-r1", 0, 6, "E1", "DROPOFF", 3.0)),
     {"R1-r1": "R1"}, "src or dst differs"),
    (rows_of(("R1", 0, 5, "E1", "ASSIGN", 9.0), ("R1-r1", 0, 5, "E1", "ASSIGN", 1.0),
             ("R1-r1", 0, 5, "E1", "PICKUP", 2.0), ("R1-r1", 0, 5, "E1", "DROPOFF", 3.0)),
     {"R1-r1": "R1"}, "assigned before R1"),
])
def test_links_that_do_not_match_the_rows_fail_loudly(rows, reissued, message):
    with pytest.raises(ValueError, match=message):
        Metrics.compute(rows, reissued=reissued)


@pytest.mark.parametrize("rows, message", [
    (rows_of(("R1", 0, 7, "E1", "ASSIGN", 5.0), ("R1", 0, 7, "E1", "PICKUP", 4.0),
             ("R1", 0, 7, "E1", "DROPOFF", 9.0)), "ASSIGN <= PICKUP < DROPOFF"),
    (rows_of(("R1", 0, 7, "E1", "ASSIGN", 0.0), ("R1", 0, 7, "E1", "PICKUP", 1.0)),
     "PICKUP and DROPOFF must appear together"),
    (rows_of(("R1", 0, 7, "E1", "PICKUP", 1.0), ("R1", 0, 7, "E1", "DROPOFF", 2.0)),
     "no ASSIGN row"),
    (CONTRACT_EXAMPLE + CONTRACT_EXAMPLE[:1], "ASSIGN appears twice"),
])
def test_invalid_rows_fail_loudly(rows, message):
    with pytest.raises(ValueError, match=message):
        Metrics.compute(rows)


def test_empty_run():
    m = Metrics.compute([], reissued={}, allocation_times_s=[])
    assert (m["passengers"], m["full_car_events"], m["objective_j_s"]) == (0, 0, 0)
    assert m["waiting_s"] == {"mean": None, "p50": None, "p90": None, "p95": None, "max": None}
    assert m["allocation_ms"] == {"count": 0, "mean": None, "max": None}


def test_allocation_times_in_milliseconds():
    m = Metrics.compute(CONTRACT_EXAMPLE, allocation_times_s=[0.001, 0.003])
    assert m["allocation_ms"]["count"] == 2
    assert m["allocation_ms"]["mean"] == pytest.approx(2.0)
    assert m["allocation_ms"]["max"] == pytest.approx(3.0)


# ---- percentiles: nearest rank ----

@pytest.mark.parametrize("values, p, expected", [
    (list(range(1, 21)), 50, 10),
    (list(range(1, 21)), 90, 18),
    (list(range(1, 21)), 95, 19),   # rank 19 exactly, no floating-point rounding up
    (list(range(1, 21)), 100, 20),
    ([3.0, 1.0, 2.0], 50, 2.0),     # any order
    ([3.0, 1.0, 2.0], 95, 3.0),
    ([7.5], 50, 7.5),
])
def test_percentile_is_one_of_the_values(values, p, expected):
    assert percentile(values, p) == expected


@pytest.mark.parametrize("values, p", [([], 50), ([1.0], 0), ([1.0], 101)])
def test_percentile_of_bad_input_fails_loudly(values, p):
    with pytest.raises(ValueError):
        percentile(values, p)


def test_summary():
    assert summary([4.0, 1.0, 3.0, 2.0]) == {"mean": 2.5, "p50": 2.0, "p90": 4.0, "p95": 4.0, "max": 4.0}


# ---- interoperability: output files of other groups ----

@pytest.mark.parametrize("path", files_of("output"), ids=short)
def test_metrics_of_external_output_files(path):
    rows = read_output_csv(path)
    m = Metrics.compute(rows)
    assert m["passengers"] + m["full_car_events"] == len({r.request_id for r in rows})
    assert m["passengers"] > 0
    assert m["waiting_s"]["max"] >= m["waiting_s"]["p95"] >= m["waiting_s"]["p50"] >= 0
