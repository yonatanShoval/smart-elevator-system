"""Task 10: the simulator output meets the assignment's output requirement.

"The output of the simulator should be the same format as the time-based
request list, just with an allocation, and a line for each stop (with
elevator ID)." See docs/output_format.md.

Each check runs on a real run of data/requests.csv with every allocator,
and on a small full-car run, where a passenger re-requests under a new id.
"""

import pytest

from src.models.io import (
    TIME_DECIMALS, load_config, output_order, read_output_csv, read_requests_csv, write_output_csv,
)
from src.models.messages import OutputRow, Request
from src.simulator.__main__ import ALLOCATORS
from src.simulator.events import DOORS_CLOSED, DOORS_OPENED
from src.simulator.simulator import Simulator
from tests.test_simulator import (
    DATA, EXAMPLE, FixedAllocator, Recorder, SameStopRouting, one_elevator_config,
)

EPS = 1e-9


class Run:
    """One simulation: its requests, rows, re-request links and door openings."""

    def __init__(self, config, requests, allocator):
        self.requests = requests
        self.sim = Simulator(config, requests, allocator)
        recorder = Recorder()
        self.sim.add_listener(recorder)
        self.rows = self.sim.run()
        self.doors = door_openings(recorder.events)


def door_openings(events):
    """[(elevator_id, floor, opened_s, closed_s)] of every real door cycle.

    The listener sees only events that happened (stale ones are skipped), so
    each DOORS_OPENED is followed by the DOORS_CLOSED of the same elevator.
    """
    opened = {}
    doors = []
    for event, snapshot in events:
        if event.kind not in (DOORS_OPENED, DOORS_CLOSED):
            continue
        eid = event.data["elevator_id"]
        if event.kind == DOORS_OPENED:
            floor = next(s.floor for s in snapshot if s.elevator_id == eid)
            opened[eid] = (floor, event.time_s)
        elif eid in opened:  # a parking stop closes without opening: not a door cycle
            floor, at = opened.pop(eid)
            doors.append((eid, floor, at, event.time_s))
    assert not opened, "doors still open at the end: {}".format(opened)
    return doors


def original_of(run, request_id):
    """The request in requests.csv that a re-request comes from."""
    while request_id in run.sim.reissued:
        request_id = run.sim.reissued[request_id]
    return request_id


def by_request(rows):
    grouped = {}
    for row in rows:
        grouped.setdefault(row.request_id, []).append(row)
    return grouped


# ---- checks, shared by the real runs and the full-car run ----

def check_every_request_appears_with_its_values(run):
    """(a) Each requests.csv row is the ASSIGN row's first four columns; other ids are re-requests."""
    originals = {r.request_id: r for r in run.requests}
    for request_id, rows in by_request(run.rows).items():
        if request_id not in originals:
            assert request_id in run.sim.reissued, "unknown request_id {}".format(request_id)
            source = originals[original_of(run, request_id)]
            assert all((r.src, r.dst) == (source.src, source.dst) for r in rows)
            continue
        request = originals[request_id]
        assign = [r for r in rows if r.event == "ASSIGN"]
        assert len(assign) == 1
        assert (assign[0].request_id, assign[0].time_s, assign[0].src, assign[0].dst) == \
            (request.request_id, request.time_s, request.src, request.dst)
        assert all((r.src, r.dst) == (request.src, request.dst) for r in rows)
    assert set(originals) <= set(by_request(run.rows))


def check_every_request_is_assigned_picked_up_and_dropped_off(run):
    """(b) ASSIGN, PICKUP, DROPOFF on one elevator, or ASSIGN only and a re-request link."""
    rows = by_request(run.rows)
    left_behind = set(run.sim.reissued.values())
    for request_id, own in rows.items():
        events = [r.event for r in own]
        assert sorted(events) == sorted(set(events)), "repeated event for {}".format(request_id)
        if events == ["ASSIGN"]:
            assert request_id in left_behind, "{} was never served".format(request_id)
            continue
        assert sorted(events) == sorted(OutputRow.EVENTS)
        times = {r.event: r.time_s for r in own}
        assert times["ASSIGN"] <= times["PICKUP"] < times["DROPOFF"]
        assert len({r.elevator_id for r in own}) == 1
        assert request_id not in left_behind
    for request in run.requests:  # every original passenger arrives in the end
        final = request.request_id
        while final in left_behind:
            final = next(new for new, old in run.sim.reissued.items() if old == final)
        assert "DROPOFF" in {r.event for r in rows[final]}


def check_every_stop_is_a_real_door_opening(run):
    """(c) Each stop group lies in a door cycle; each door cycle with a passenger has rows."""
    groups = {(r.elevator_id, r.floor, r.time_s) for r in run.rows if r.event != "ASSIGN"}
    used = set()
    for eid, floor, t in groups:
        match = [d for d in run.doors
                 if d[:2] == (eid, floor) and d[2] - EPS <= t <= d[3] + EPS]
        assert len(match) == 1, "stop {} {} at {} has no door opening".format(eid, floor, t)
        used.add(match[0])
    # A door cycle with no row is allowed only if everyone there found the car full:
    # they re-request at the instant the doors close, from that floor.
    reissue_assigns = {(r.floor, r.time_s) for r in run.rows
                       if r.event == "ASSIGN" and r.request_id in run.sim.reissued}
    for door in set(run.doors) - used:
        eid, floor, _, closed = door
        assert any(f == floor and abs(t - closed) <= EPS for f, t in reissue_assigns), \
            "door cycle {} has no passenger row".format(door)


def check_write_then_read_gives_the_same_rows(run, path):
    """(d) The file round trip keeps every row; writing the rows read back gives the same bytes."""
    write_output_csv(path, run.rows)
    read = read_output_csv(path)
    expected = sorted(
        (OutputRow(r.request_id, round(r.time_s, TIME_DECIMALS), r.src, r.dst,
                   r.elevator_id, r.event, r.floor)
         for r in run.rows),
        key=output_order,
    )
    assert [r.to_dict() for r in read] == [r.to_dict() for r in expected]
    again = path.with_name("again.csv")
    write_output_csv(again, read)
    assert again.read_bytes() == path.read_bytes()
    header = path.read_text(encoding="utf-8").splitlines()[0]
    assert header == "request_id,time_s,src,dst,elevator_id,event,floor"


CHECKS = (
    check_every_request_appears_with_its_values,
    check_every_request_is_assigned_picked_up_and_dropped_off,
    check_every_stop_is_a_real_door_opening,
)


# ---- the real runs: data/requests.csv, every allocator ----

@pytest.fixture(scope="module", params=sorted(ALLOCATORS))
def real_run(request):
    config = load_config(EXAMPLE)
    requests = read_requests_csv(DATA / "requests.csv")
    return Run(config, requests, ALLOCATORS[request.param](config))


@pytest.mark.slow
@pytest.mark.parametrize("check", CHECKS, ids=lambda c: c.__name__[len("check_"):])
def test_real_run(real_run, check):
    check(real_run)


@pytest.mark.slow
def test_real_run_write_then_read_gives_the_same_rows(real_run, tmp_path):
    check_write_then_read_gives_the_same_rows(real_run, tmp_path / "output.csv")


# ---- the full-car run: R2 finds E1 full and calls again as R2-r1 ----

@pytest.fixture
def full_car_run():
    config = one_elevator_config(max_persons=1)
    requests = [Request("R1", 0.0, 0, 5), Request("R2", 0.0, 0, 5)]
    run = Run(config, requests, FixedAllocator("E1", routing=SameStopRouting()))
    assert run.sim.reissued == {"R2-r1": "R2"}
    return run


@pytest.mark.parametrize("check", CHECKS, ids=lambda c: c.__name__[len("check_"):])
def test_full_car_run(full_car_run, check):
    check(full_car_run)


def test_full_car_run_write_then_read_gives_the_same_rows(full_car_run, tmp_path):
    check_write_then_read_gives_the_same_rows(full_car_run, tmp_path / "output.csv")


def test_an_extra_request_id_without_a_link_fails(full_car_run):
    full_car_run.sim.reissued = {}
    with pytest.raises(AssertionError, match="unknown request_id R2-r1"):
        check_every_request_appears_with_its_values(full_car_run)


def test_a_row_outside_any_door_opening_fails(full_car_run):
    r1 = [r for r in full_car_run.rows if r.request_id == "R1" and r.event == "DROPOFF"][0]
    r1.time_s += 100.0
    with pytest.raises(AssertionError, match="has no door opening"):
        check_every_stop_is_a_real_door_opening(full_car_run)
