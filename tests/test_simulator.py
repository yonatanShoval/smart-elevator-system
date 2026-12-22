"""Tests for src/simulator: events, the simulated elevator and the Simulator.

Worked numbers come from CONTRACT.md section 12 and allocation_method.md
sections 4.1 and 8, with boarding std 0 so that every time is exact.
"""

import json
from pathlib import Path

import pytest

from src.algorithm.allocator import Allocator
from src.algorithm.etd import ETDAllocator
from src.algorithm.routing import RoutingPolicy
from src.generator.request_generator import RequestGenerator
from src.models.config import SimulationConfig
from src.models.io import load_config, read_output_csv, read_requests_csv, write_output_csv
from src.models.messages import Request, Response
from src.simulator.elevator_sim import MOVING, ElevatorSim
from src.simulator.events import REQUEST_ARRIVAL, Event, EventQueue
from src.simulator.simulator import MAX_REISSUES, SimulationListener, Simulator
from tests.test_external_fixtures import runs, short

ROOT = Path(__file__).parent.parent
EXAMPLE = ROOT / "config" / "example.config.json"
DATA = ROOT / "data"


def example_data(std=0.0, **elevator_overrides):
    data = json.loads(EXAMPLE.read_text(encoding="utf-8"))
    for e in data["building"]["elevators"]:
        e["boarding_time_s"]["std"] = std
        e.update(elevator_overrides)
    return data


def example_config(std=0.0, **elevator_overrides):
    return SimulationConfig.from_json(example_data(std, **elevator_overrides))


def one_elevator_config(**overrides):
    """E1 of the example, alone, with boarding std 0."""
    data = example_data()
    data["building"]["elevators"] = [dict(data["building"]["elevators"][0], **overrides)]
    return SimulationConfig.from_json(data)


def simulate(config, requests, allocator=None):
    sim = Simulator(config, requests, allocator or ETDAllocator(config))
    return sim, sim.run()


def events_of(rows, request_id):
    """{event: (time rounded to 2 decimals, elevator, floor)} of one request."""
    return {r.event: (round(r.time_s, 2), r.elevator_id, r.floor)
            for r in rows if r.request_id == request_id}


def key(model):
    return (model.floor, model.time_s, model.onboard,
            [(s.floor, s.pickups, s.dropoffs) for s in model.stops])


class Recorder(SimulationListener):
    def __init__(self):
        self.events = []

    def on_event(self, event, snapshot):
        self.events.append((event, snapshot))


# ---- event queue ----

def test_event_queue_orders_by_time_and_keeps_insertion_order_for_ties():
    queue = EventQueue()
    for time_s, name in [(5.0, "c"), (1.0, "a"), (5.0, "d"), (1.0, "b")]:
        queue.push(Event(time_s, REQUEST_ARRIVAL, {"name": name}))
    order = []
    while not queue.is_empty():
        order.append(queue.pop().data["name"])
    assert order == ["a", "b", "c", "d"]


def test_unknown_event_kind_fails_loudly():
    with pytest.raises(ValueError, match="unknown event kind"):
        Event(0.0, "TELEPORT", {})


# ---- worked examples: the simulation reproduces the documented times ----

def test_contract_example_r1():
    _, rows = simulate(example_config(), [Request("R1", 3.10, 0, 7)])
    assert events_of(rows, "R1") == {
        "ASSIGN": (3.10, "E1", 0), "PICKUP": (5.10, "E1", 0), "DROPOFF": (22.22, "E1", 7),
    }


def test_worked_example_r2_goes_to_e2():
    _, rows = simulate(example_config(), [Request("R1", 3.10, 0, 7), Request("R2", 9.85, 0, 12)])
    assert events_of(rows, "R2") == {
        "ASSIGN": (9.85, "E2", 0), "PICKUP": (22.98, "E2", 0), "DROPOFF": (40.98, "E2", 12),
    }


def test_moving_elevator_picks_up_on_the_way():
    # allocation_method.md 4.1: at 12.00 E1 can still brake for floor 3, plan 3, 5, 7.
    _, rows = simulate(example_config(), [Request("R1", 3.10, 0, 7), Request("R2", 12.00, 3, 5)])
    assert events_of(rows, "R2") == {
        "ASSIGN": (12.00, "E1", 3), "PICKUP": (17.22, "E1", 3), "DROPOFF": (28.08, "E1", 5),
    }
    assert events_of(rows, "R1")["DROPOFF"] == (38.94, "E1", 7)


def test_too_close_to_brake_serves_later():
    # At 13.00 floor 3 is too close: plan 7, 3, 5.
    _, rows = simulate(example_config(), [Request("R1", 3.10, 0, 7), Request("R2", 13.00, 3, 5)])
    assert events_of(rows, "R1")["DROPOFF"] == (22.22, "E1", 7)
    assert events_of(rows, "R2")["PICKUP"][0] > 22.22


# ---- open item 6: the elevator follows the allocator's plan ----

@pytest.mark.slow
@pytest.mark.parametrize("name", ["requests", "requests_up_peak", "requests_down_peak"])
def test_mirror_equals_the_allocator_model_after_every_event(name):
    config = load_config(EXAMPLE)  # boarding std 0.3: random boarding times
    allocator = ETDAllocator(config)
    sim = Simulator(config, read_requests_csv(DATA / (name + ".csv")), allocator)
    checked = []

    class Check(SimulationListener):
        def on_event(self, event, snapshot):
            for eid, elevator in sim.elevators.items():
                assert key(elevator.plan) == key(allocator.models[eid]), (event, eid)
            checked.append(event)

    sim.add_listener(Check())
    sim.run()
    assert checked


def test_without_randomness_reality_matches_the_estimate():
    # One request at a time: the allocator's estimate at assignment is exactly what happens.
    config = example_config()
    requests = [Request("R1", 3.10, 0, 7), Request("R2", 40.0, 12, 0), Request("R3", 90.0, -2, 15)]
    allocator = ETDAllocator(config)
    estimates = {}
    original = allocator.allocate

    def allocate(request):
        response = original(request)
        model = allocator.models[response.elevator_id]
        pickups, dropoffs = model.event_times(model.stops, request.time_s)
        estimates[request.request_id] = (round(pickups[request.request_id], 6),
                                         round(dropoffs[request.request_id], 6))
        return response

    allocator.allocate = allocate
    _, rows = simulate(config, requests, allocator)
    for r in requests:
        real = {row.event: round(row.time_s, 6) for row in rows if row.request_id == r.request_id}
        assert (real["PICKUP"], real["DROPOFF"]) == estimates[r.request_id]


@pytest.mark.slow
def test_heavy_random_load_completes_and_stays_in_step():
    """Boarding std 4 s, 4 persons, 12 calls a minute: the R108 failure in the simulator."""
    data = example_data(std=4.0, max_persons=4)
    data["seed"] = 3
    config = SimulationConfig.from_json(data)
    requests = RequestGenerator(config).generate(300, 12, "up_peak")
    allocator = ETDAllocator(config)
    sim = Simulator(config, requests, allocator)
    inside = []

    class Check(SimulationListener):
        def on_event(self, event, snapshot):
            for eid, elevator in sim.elevators.items():
                assert key(elevator.plan) == key(allocator.models[eid])
            inside.append(max(s.persons for s in snapshot))

    sim.add_listener(Check())
    rows = sim.run()
    dropped = {r.request_id for r in rows if r.event == "DROPOFF"}
    for r in requests:  # every passenger arrives, directly or through a re-request
        chain = {r.request_id} | {new for new, old in sim.reissued.items() if old == r.request_id}
        assert chain & dropped, r.request_id
    assert max(inside) <= 4


# ---- open item 4: requests no elevator can serve ----

def partial_config():
    return SimulationConfig.from_json({"seed": 1, "building": {
        "name": "T", "floors": {"min": 0, "max": 20},
        "elevators": [
            dict(example_data()["building"]["elevators"][0], floors={"min": 0, "max": 5}),
            dict(example_data()["building"]["elevators"][1], floors={"min": 10, "max": 20},
                 initial_floor=10),
        ]}})


class CountingAllocator(ETDAllocator):
    def __init__(self, config):
        super().__init__(config)
        self.calls = 0

    def allocate(self, request):
        self.calls += 1
        return super().allocate(request)


@pytest.mark.parametrize("bad, message", [
    (Request("R2", 5.0, 3, 15), "R2: no elevator serves both floor 3 and floor 15"),
    (Request("R2", 5.0, 3, 3), "R2: src equals dst"),
    (Request("R2", 5.0, 3, 99), "R2: no elevator serves both floor 3 and floor 99"),
    (Request("R1", 5.0, 1, 2), "duplicate request_id: R1"),
    (Request("R2", -1.0, 1, 2), "R2: invalid time_s"),
])
def test_invalid_requests_are_rejected_before_the_run(bad, message):
    config = partial_config()
    allocator = CountingAllocator(config)
    with pytest.raises(ValueError, match=message):
        Simulator(config, [Request("R1", 0.0, 0, 5), bad], allocator)
    assert allocator.calls == 0  # nothing was simulated


class FixedAllocator(Allocator):
    """Answers every request with the same Response fields (for testing the checks)."""

    def __init__(self, elevator_id, request_id=None, routing=None):
        self.elevator_id = elevator_id
        self.request_id = request_id
        self.routing = routing

    def allocate(self, request):
        return Response(self.request_id or request.request_id, self.elevator_id)

    def update(self, state):
        pass

    def routing_policy(self):
        return self.routing or ETDAllocator(partial_config()).routing_policy()


@pytest.mark.parametrize("allocator, message", [
    (FixedAllocator("E2"), "elevator E2 does not serve both floor 0 and floor 5"),
    (FixedAllocator("E9"), "unknown elevator E9"),
    (FixedAllocator("E1", request_id="R7"), "response for R7 answers request R1"),
])
def test_invalid_responses_fail_loudly(allocator, message):
    with pytest.raises(ValueError, match=message):
        simulate(partial_config(), [Request("R1", 0.0, 0, 5)], allocator)


# ---- open item 5: a full elevator ----

class SameStopRouting(RoutingPolicy):
    """Ignores capacity: every original request boards at the front stop.

    ETD never overfills an elevator (rule R5), so this policy creates the case.
    A re-request (id with "-r") is appended at the end, so it is served.
    """

    def __init__(self, reissue_too=False):
        self.reissue_too = reissue_too

    def route(self, model, request):
        if "-r" in request.request_id and not self.reissue_too:
            return model.fallback(request)[1]
        for i, j, plan in model.candidates(request):
            if (i, j) == (0, len(model.stops)):
                return plan


def test_full_elevator_passenger_requests_again():
    # E1 alone, max 1 person. R1 and R2 call at 0.00 from 0 to 5; only R1 fits.
    config = one_elevator_config(max_persons=1)
    sim, rows = simulate(config, [Request("R1", 0.0, 0, 5), Request("R2", 0.0, 0, 5)],
                         FixedAllocator("E1", routing=SameStopRouting()))
    # Doors open at 0 at 2.00; R1 boards (1.2 s), doors closed at 5.70: R2 calls again.
    assert events_of(rows, "R1") == {
        "ASSIGN": (0.0, "E1", 0), "PICKUP": (2.0, "E1", 0), "DROPOFF": (16.62, "E1", 5),
    }
    assert events_of(rows, "R2") == {"ASSIGN": (0.0, "E1", 0)}
    assert events_of(rows, "R2-r1") == {
        "ASSIGN": (5.70, "E1", 0), "PICKUP": (31.23, "E1", 0), "DROPOFF": (45.85, "E1", 5),
    }
    assert sim.reissued == {"R2-r1": "R2"}


def test_output_with_a_reissued_request_is_a_valid_output_csv(tmp_path):
    config = one_elevator_config(max_persons=1)
    _, rows = simulate(config, [Request("R1", 0.0, 0, 5), Request("R2", 0.0, 0, 5)],
                       FixedAllocator("E1", routing=SameStopRouting()))
    path = tmp_path / "output.csv"
    write_output_csv(path, rows)
    assert len(read_output_csv(path)) == 7  # 3 + 1 + 3


def test_endless_full_elevator_stops_the_run():
    config = one_elevator_config(max_persons=1)
    with pytest.raises(RuntimeError, match="R2: elevator full {} times".format(MAX_REISSUES)):
        simulate(config, [Request("R1", 0.0, 0, 5), Request("R2", 0.0, 0, 5)],
                 FixedAllocator("E1", routing=SameStopRouting(reissue_too=True)))


def test_reissued_id_that_already_exists_fails_loudly():
    config = one_elevator_config(max_persons=1)
    requests = [Request("R1", 0.0, 0, 5), Request("R2", 0.0, 0, 5), Request("R2-r1", 99.0, 1, 2)]
    with pytest.raises(ValueError, match="request_id R2-r1 already exists"):
        simulate(config, requests, FixedAllocator("E1", routing=SameStopRouting()))


# ---- runs, outputs and the listener ----

@pytest.mark.slow
def test_full_file_gives_a_valid_output_csv(tmp_path):
    requests = read_requests_csv(DATA / "requests_up_peak.csv")
    sim, rows = simulate(load_config(EXAMPLE), requests)
    path = tmp_path / "output.csv"
    write_output_csv(path, rows)
    assert len(read_output_csv(path)) == 3 * len(requests)
    assert sim.reissued == {}


@pytest.mark.slow
def test_same_seed_gives_the_same_output():
    requests = read_requests_csv(DATA / "requests.csv")
    _, first = simulate(load_config(EXAMPLE), requests)
    _, second = simulate(load_config(EXAMPLE), requests)
    assert [r.to_dict() for r in first] == [r.to_dict() for r in second]


def test_listener_sees_every_event_with_a_snapshot_of_every_elevator():
    config = example_config()
    sim = Simulator(config, [Request("R1", 3.10, 0, 7)], ETDAllocator(config))
    recorder = Recorder()
    sim.add_listener(recorder)
    sim.run()
    kinds = [event.kind for event, _ in recorder.events]
    assert kinds == ["REQUEST_ARRIVAL", "ELEVATOR_ARRIVAL", "DOORS_OPENED", "DOORS_CLOSED",
                     "ELEVATOR_ARRIVAL", "DOORS_OPENED", "DOORS_CLOSED"]
    for _, snapshot in recorder.events:
        assert [s.elevator_id for s in snapshot] == ["E1", "E2"]
    _, last = recorder.events[-1]
    assert (last[0].floor, last[0].queue, last[0].persons) == (7, [], 0)


@pytest.mark.parametrize("now, floor", [(13.80, 2), (13.90, 3), (20.30, 7)])
def test_while_moving_the_report_gives_the_last_floor_passed(now, floor):
    # E1 leaves 0 at 8.80 toward 7 and passes floor 3 at 13.88 (test_etd.py).
    elevator = ElevatorSim(example_config().building.elevators[0])
    elevator.status, elevator.target, elevator.departed_at = MOVING, 7, 8.80
    assert elevator.to_state(now).floor == floor


def test_a_simulator_runs_once():
    config = example_config()
    sim = Simulator(config, [], ETDAllocator(config))
    sim.run()
    with pytest.raises(RuntimeError, match="runs only once"):
        sim.run()


# ---- edge cases (CLAUDE.md, lessons from Ex1) ----

def test_empty_request_list():
    assert simulate(example_config(), [])[1] == []


def test_single_elevator():
    _, rows = simulate(one_elevator_config(), [Request("R1", 0.0, 5, 0), Request("R2", 1.0, 3, 9)])
    assert {r.elevator_id for r in rows} == {"E1"}
    assert len(rows) == 6


def test_negative_floors():
    _, rows = simulate(example_config(), [Request("R1", 0.0, -2, 3), Request("R2", 0.0, 4, -1)])
    assert events_of(rows, "R1")["DROPOFF"][2] == 3
    assert events_of(rows, "R2")["DROPOFF"][2] == -1


def test_partial_floor_set_uses_only_elevators_that_serve_both_floors():
    _, rows = simulate(partial_config(), [Request("R1", 0.0, 0, 5), Request("R2", 0.0, 12, 18)])
    assert events_of(rows, "R1")["ASSIGN"][1] == "E1"
    assert events_of(rows, "R2")["ASSIGN"][1] == "E2"


def test_equal_times_share_one_stop():
    _, rows = simulate(one_elevator_config(), [Request("R1", 0.0, 0, 7), Request("R2", 0.0, 0, 7)])
    assert events_of(rows, "R1")["PICKUP"] == events_of(rows, "R2")["PICKUP"]
    assert events_of(rows, "R1")["DROPOFF"] == events_of(rows, "R2")["DROPOFF"]


def test_request_at_the_instant_the_doors_opened_boards_at_once():
    # Equal times, the other order: the doors opened first (a re-request can come
    # at such an instant). The passenger boards at once and the doors close later.
    import random
    from src.algorithm.routing import BestInsertionRouting
    from src.models.messages import ElevatorState
    spec = one_elevator_config().building.elevators[0]
    elevator, rng, routing = ElevatorSim(spec), random.Random(1), BestInsertionRouting()
    elevator.after_report(ElevatorState("E1", 0.0, 0, [], persons=0), 0.0)
    elevator.plan.advance(0.0)
    elevator.assign(Request("R1", 0.0, 0, 5), routing, 0.0, rng)
    t = elevator.arrive(0.0).time_s
    closed, _ = elevator.open_doors(t, rng)
    elevator.plan.advance(t)
    events, rows = elevator.assign(Request("R2", t, 0, 3), routing, t, rng)
    assert [(r.request_id, r.time_s, r.event) for r in rows] == [("R2", t, "PICKUP")]
    assert len(elevator.onboard) == 2
    assert [e.kind for e in events] == ["DOORS_CLOSED"] and events[0].time_s > closed.time_s


@pytest.mark.slow
@pytest.mark.parametrize("requests_path, config_path", runs(), ids=[short(r) for r, _ in runs()])
def test_external_files_run_end_to_end(requests_path, config_path, tmp_path):
    requests = read_requests_csv(requests_path)
    _, rows = simulate(load_config(config_path), requests)
    write_output_csv(tmp_path / "output.csv", rows)
    dropped = {r.request_id for r in rows if r.event == "DROPOFF"}
    assert dropped == {r.request_id for r in requests}
