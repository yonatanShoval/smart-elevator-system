"""Tests for idle parking at the lobby (step 8.7; low_level_design.md 7.8).

Scenarios use E1 of the example alone (lobby_floor 0, boarding std 0), so every
time is exact: ten calls from the lobby to floor 5 make the traffic up-peak,
and E1, idle at 5 once they are delivered, drives to the lobby to park.
"""

import random

import pytest

from src.algorithm.etd import ETDAllocator
from src.algorithm.routing import BestInsertionRouting
from src.gui.view import run_live
from src.models.io import load_config, read_output_csv, read_requests_csv, write_output_csv
from src.models.messages import ElevatorState, Request
from src.simulator.__main__ import ALLOCATORS, main
from src.simulator.elevator_sim import ElevatorSim
from src.simulator.events import DOORS_CLOSED, DOORS_OPENED
from src.simulator.parking import MAX_READY_AT_LOBBY, MIN_REQUESTS, WINDOW_S, ParkingPolicy
from src.simulator.simulator import SimulationListener, Simulator
from tests.test_gui_model import assert_matches_simulator
from tests.test_simulator import (
    DATA,
    EXAMPLE,
    FixedAllocator,
    SameStopRouting,
    example_config,
    key,
    one_elevator_config,
    partial_config,
)

LOBBY = 0
HEADER = "request_id,time_s,src,dst,elevator_id,event,floor"


def lobby_calls(n=MIN_REQUESTS, dst=5, spacing=1.0):
    """n calls from the lobby to dst, spacing seconds apart: up-peak traffic."""
    return [Request("L{}".format(k), k * spacing, LOBBY, dst) for k in range(n)]


class Log(SimulationListener):
    """Every event as (time, kind, elevator_id, floor, queue); checks the mirror at each one."""

    def __init__(self, sim):
        self.sim = sim
        self.events = []

    def on_event(self, event, snapshot):
        models = getattr(self.sim.allocator, "models", None)
        for eid, elevator in self.sim.elevators.items():
            if models is not None:  # open item 6: the mirror equals the allocator's model
                assert key(elevator.plan) == key(models[eid]), (event, eid)
        eid = event.data.get("elevator_id")
        state = next((s for s in snapshot if s.elevator_id == eid), None)
        self.events.append((event.time_s, event.kind, eid,
                            state.floor if state else None, state.queue if state else None))

    def between(self, start, end, kind, floor):
        return [e for e in self.events if start <= e[0] <= end and e[1] == kind and e[3] == floor]


def simulate(config, requests, parking=True, allocator=None):
    sim = Simulator(config, requests, allocator or ETDAllocator(config), parking)
    log = Log(sim)
    sim.add_listener(log)
    rows = sim.run()
    return sim, rows, log


def first_park(requests=None):
    """(time E1 leaves floor 5 to park, its arrival at the lobby) in the base scenario."""
    config = one_elevator_config()
    sim, _, _ = simulate(config, requests or lobby_calls())
    t = sim.parking_moves[0][0]
    return t, t + config.building.elevators[0].travel_time(5, LOBBY)


# ---- the policy: when traffic counts as up-peak ----

def heavy_policy(n=MIN_REQUESTS):
    policy = ParkingPolicy(LOBBY)
    for r in lobby_calls(n):
        policy.observe(r)
    return policy


def test_enough_lobby_calls_make_the_traffic_lobby_heavy():
    assert heavy_policy().lobby_heavy(9.0)


def test_too_few_calls_decide_nothing():
    assert not heavy_policy(MIN_REQUESTS - 1).lobby_heavy(9.0)


def test_most_means_strictly_more_than_half():
    policy = ParkingPolicy(LOBBY)
    for k in range(10):
        policy.observe(Request("R{}".format(k), float(k), LOBBY if k % 2 else 3, 5))
    assert not policy.lobby_heavy(9.0)  # 5 of 10
    policy.observe(Request("R10", 10.0, LOBBY, 5))
    assert policy.lobby_heavy(10.0)  # 6 of 11


def test_old_calls_leave_the_window():
    policy = heavy_policy()  # calls at 0..9
    assert policy.lobby_heavy(WINDOW_S - 1)
    assert not policy.lobby_heavy(WINDOW_S)  # the call at 0 is out: 9 left


def test_only_one_elevator_is_ready_at_the_lobby():
    assert MAX_READY_AT_LOBBY == 1
    e1, e2 = (ElevatorSim(spec) for spec in example_config().building.elevators)
    e1.floor, e2.floor = 7, 12
    assert heavy_policy().choose([e1, e2], 9.0) == [e1]  # the nearer one, and only one
    e1.floor = LOBBY
    assert heavy_policy().choose([e1, e2], 9.0) == []  # E1 already waits there


def test_an_elevator_that_does_not_serve_the_lobby_never_parks():
    e1, e2 = (ElevatorSim(spec) for spec in partial_config().building.elevators)  # E2: 10-20
    e1.floor, e2.floor = 3, 15
    assert heavy_policy().choose([e1, e2], 9.0) == [e1]
    e1.floor = LOBBY
    assert heavy_policy().choose([e1, e2], 9.0) == []


def test_parking_needs_a_lobby_floor():
    config = partial_config()  # no metadata
    with pytest.raises(ValueError, match="parking needs lobby_floor"):
        Simulator(config, [], ETDAllocator(config), parking=True)


def test_re_requests_are_not_counted_in_the_window():
    # Elevator full: R2 requests again as R2-r1 (test_simulator.py). Two passengers, two calls.
    config = one_elevator_config(max_persons=1)
    sim = Simulator(config, [Request("R1", 0.0, 0, 5), Request("R2", 0.0, 0, 5)],
                    FixedAllocator("E1", routing=SameStopRouting()), parking=True)
    sim.run()
    assert sim.reissued == {"R2-r1": "R2"}
    assert len(sim.parking._window) == 2


# ---- parking happens only under up-peak traffic ----

def test_up_peak_traffic_parks_the_idle_elevator_at_the_lobby():
    sim, rows, log = simulate(one_elevator_config(), lobby_calls())
    assert len(sim.parking_moves) == 1
    t, eid = sim.parking_moves[0]
    assert eid == "E1"
    assert t > max(r.time_s for r in rows if r.event == "DROPOFF")  # after the last delivery
    last = log.events[-1]
    assert (last[3], last[4]) == (LOBBY, [])  # parked: at the lobby, nothing planned


@pytest.mark.parametrize("requests", [
    lobby_calls(MIN_REQUESTS - 1),  # too few calls
    [Request("D{}".format(k), float(k), 8, 3) for k in range(MIN_REQUESTS)],  # down, not lobby
    [Request("M{}".format(k), float(k), LOBBY if k % 2 else 3, 5)
     for k in range(MIN_REQUESTS)],  # half from the lobby: not most
], ids=["too-few", "not-from-lobby", "half"])
def test_other_traffic_does_not_park(requests):
    sim, rows, _ = simulate(one_elevator_config(), requests)
    assert sim.parking_moves == []
    _, off, _ = simulate(one_elevator_config(), requests, parking=False)
    assert [r.to_dict() for r in rows] == [r.to_dict() for r in off]


# ---- parked: doors closed, no stop without a reason ----

def test_a_parked_elevator_keeps_its_doors_closed():
    sim, _, log = simulate(one_elevator_config(), lobby_calls())
    t, arrival = first_park()
    assert log.between(t, arrival, "ELEVATOR_ARRIVAL", LOBBY)
    assert not log.between(t, float("inf"), DOORS_OPENED, LOBBY)
    # The arrival is reported at once (doors-closed with no door cycle): queue empty.
    closed = log.between(arrival, arrival, DOORS_CLOSED, LOBBY)
    assert closed and closed[0][4] == []


def test_assignment_cancels_the_parking_stop():
    # Just after E1 leaves floor 5 to park, a call from 3 to 9: it is on the way down,
    # so E1 serves it first, and the parking stop is dropped when the doors close at 3.
    t, _ = first_park()
    call = Request("X", t + 0.5, 3, 9)
    sim, rows, log = simulate(one_elevator_config(), lobby_calls() + [call])
    picked = next(r.time_s for r in rows if r.request_id == "X" and r.event == "PICKUP")
    dropped = next(r.time_s for r in rows if r.request_id == "X" and r.event == "DROPOFF")
    assert log.between(t, dropped, "ELEVATOR_ARRIVAL", LOBBY) == []  # never went to the lobby
    closed_at_3 = [e for e in log.events if e[0] > picked and e[1] == DOORS_CLOSED and e[3] == 3]
    assert closed_at_3[0][4] == [9]  # the report: the parking stop is gone
    # After the trip the traffic is still up-peak: E1 parks again.
    assert [m for m in sim.parking_moves if m[0] > dropped]


def test_a_call_from_behind_turns_around_at_the_lobby_with_doors_closed():
    # E1 is going down to park; a call from 7 is behind it. It cannot reverse in
    # mid-shaft (rule R3), so it turns around at the lobby, doors closed, and comes back.
    t, arrival = first_park()
    call = Request("Y", t + 0.5, 7, 9)
    _, rows, log = simulate(one_elevator_config(), lobby_calls() + [call])
    picked = next(r.time_s for r in rows if r.request_id == "Y" and r.event == "PICKUP")
    assert log.between(t, picked, "ELEVATOR_ARRIVAL", LOBBY)
    assert log.between(t, picked, DOORS_OPENED, LOBBY) == []
    assert [r for r in rows if r.floor == LOBBY and r.time_s > t] == []


def test_a_lobby_call_boards_the_parked_elevator():
    _, arrival = first_park()
    call = Request("Z", arrival + 10.0, LOBBY, 8)
    sim, rows, _ = simulate(one_elevator_config(), lobby_calls() + [call])
    spec = one_elevator_config().building.elevators[0]
    pickup = next(r.time_s for r in rows if r.request_id == "Z" and r.event == "PICKUP")
    assert pickup == pytest.approx(call.time_s + spec.door_open_s)  # only the doors to open


def test_a_call_at_the_instant_of_parking_opens_the_doors():
    # E1 reaches its parking stop and a lobby call comes at that very instant:
    # the closing without doors is replaced by a normal door opening.
    spec = one_elevator_config().building.elevators[0]
    elevator = ElevatorSim(spec)
    elevator.floor = 5
    elevator.after_report(ElevatorState("E1", 0.0, 5, [LOBBY], persons=0), 0.0)
    arrival = spec.travel_time(5, LOBBY)
    event = elevator.arrive(arrival)
    assert (event.kind, event.time_s) == (DOORS_CLOSED, arrival)
    elevator.plan.advance(arrival)
    events, _ = elevator.assign(Request("Z", arrival, LOBBY, 8), BestInsertionRouting(),
                                arrival, random.Random(1))
    assert [(e.kind, e.time_s) for e in events] == [(DOORS_OPENED, arrival + spec.door_open_s)]
    assert event.data["version"] < elevator.version  # the closing without doors is stale


def test_gui_draws_the_parking_move():
    # 1.1 s apart: no call at the very instant doors open (the view counts riders
    # at such an instant one event early; that is not about parking).
    view = run_live(one_elevator_config(), lobby_calls(spacing=1.1), "etd", parking=True)
    assert_matches_simulator(view)
    trace = view.recorder.traces["E1"]
    parked = [s for s in trace.segments if s.kind == "doors" and s.doorless]
    assert [s.floor for s in parked] == [LOBBY]
    end = view.model.end_time
    assert trace.position(end) == (float(LOBBY), 0.0)
    assert trace.openness(parked[0].t_arrive) == 0.0


# ---- command line ----

def test_parking_is_off_by_default(tmp_path):
    from src.simulator.__main__ import build_parser
    assert build_parser().parse_args(["run"]).parking == "off"
    assert build_parser().parse_args(["compare"]).parking == "off"


def test_run_with_parking(tmp_path, capsys):
    from src.models.io import write_requests_csv
    requests = tmp_path / "requests.csv"
    write_requests_csv(requests, lobby_calls())
    out = tmp_path / "output.csv"
    assert main(["run", "--config", str(EXAMPLE), "--requests", str(requests),
                 "--out", str(out), "--parking", "on"]) == 0
    assert "parking on" in capsys.readouterr().out
    assert out.read_text(encoding="utf-8").splitlines()[0] == HEADER
    with pytest.raises(SystemExit):
        main(["run", "--parking", "maybe"])


def test_gui_rejects_parking_in_replay_mode():
    from src.gui.__main__ import main as gui_main
    with pytest.raises(SystemExit):
        gui_main(["--mode", "replay", "--output", "x.csv", "--parking", "on"])


# ---- whole files ----

@pytest.mark.slow
@pytest.mark.parametrize("name", ["requests", "requests_up_peak", "requests_down_peak"])
@pytest.mark.parametrize("allocator", sorted(ALLOCATORS))
def test_with_parking_the_mirror_stays_equal_and_the_output_keeps_its_format(
        allocator, name, tmp_path):
    config = load_config(EXAMPLE)  # boarding std 0.3: random boarding times
    requests = read_requests_csv(DATA / (name + ".csv"))
    sim, rows, _ = simulate(config, requests, allocator=ALLOCATORS[allocator](config))
    path = tmp_path / "output.csv"
    write_output_csv(path, rows)
    assert path.read_text(encoding="utf-8").splitlines()[0] == HEADER
    back = read_output_csv(path)
    # 3 rows a passenger, plus one ASSIGN for each full-car request: no extra rows.
    assert len(back) == 3 * len(requests) + len(sim.reissued)
    assert {r.request_id for r in back} <= {r.request_id for r in requests} | set(sim.reissued)


@pytest.mark.slow
def test_up_peak_file_parks():
    config = load_config(EXAMPLE)
    sim, _, _ = simulate(config, read_requests_csv(DATA / "requests_up_peak.csv"))
    assert sim.parking_moves


@pytest.mark.slow
@pytest.mark.parametrize("allocator", sorted(ALLOCATORS))
def test_down_peak_never_parks_and_gives_the_same_output(allocator):
    config = load_config(EXAMPLE)
    requests = read_requests_csv(DATA / "requests_down_peak.csv")
    on = Simulator(config, requests, ALLOCATORS[allocator](config), parking=True)
    off = Simulator(config, requests, ALLOCATORS[allocator](config), parking=False)
    assert [r.to_dict() for r in on.run()] == [r.to_dict() for r in off.run()]
    assert on.parking_moves == []


@pytest.mark.slow
def test_gui_live_up_peak_with_parking_matches_the_simulator():
    config = load_config(EXAMPLE)
    view = run_live(config, read_requests_csv(DATA / "requests_up_peak.csv"), "etd", parking=True)
    assert_matches_simulator(view)
