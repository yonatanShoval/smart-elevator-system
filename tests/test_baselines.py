"""Tests for the baseline allocators FCFS and SCAN (LOOK) and their routing policies.

Worked numbers use the example configuration with boarding std 0, so every time
is exact (allocation_method.md sections 4.1, 8 and 10).
"""

import pytest

from src.algorithm.baselines import FCFSAllocator, ScanAllocator
from src.algorithm.elevator_model import ElevatorModel
from src.algorithm.etd import ETDAllocator
from src.algorithm.routing import FCFSRouting, ScanRouting
from src.generator.request_generator import RequestGenerator
from src.models.config import SimulationConfig
from src.models.io import load_config, read_requests_csv, write_output_csv
from src.models.messages import ElevatorState, Request
from src.simulator.metrics import Metrics
from src.simulator.simulator import SimulationListener, Simulator
from tests.test_external_fixtures import runs, short
from tests.test_simulator import DATA, EXAMPLE, events_of, example_data, example_config, key, simulate

ALLOCATORS = [ETDAllocator, FCFSAllocator, ScanAllocator]
NAMES = [a.__name__ for a in ALLOCATORS]


def e1_model():
    """E1 of the example (std 0), idle at floor 0, after its first report."""
    model = ElevatorModel(example_config().building.elevators[0])
    model.sync(ElevatorState("E1", 0.0, 0, [], persons=0))
    return model


def route_all(routing, model, requests):
    """Route and commit each request in turn; return the floors of the final plan."""
    for request in requests:
        model.advance(request.time_s)
        model.commit(routing.route(model, request))
    return [stop.floor for stop in model.stops]


# ---- FCFS ----

def test_fcfs_routing_appends_each_passenger_at_the_end():
    floors = route_all(FCFSRouting(), e1_model(), [
        Request("R1", 0.0, 0, 7), Request("R2", 0.0, 3, 5), Request("R3", 0.0, 5, 1)])
    # R3 boards at 5 where R2 alights: one stop.
    assert floors == [0, 7, 3, 5, 1]


def test_fcfs_serves_one_passenger_at_a_time():
    # R1 and R2 call together at 0. ETD would board both at 5.10; FCFS first
    # delivers R1 at 7 (22.22), departs 25.92, and opens at 0 again at 39.33
    # (the same numbers as allocation_method.md 8.2, plan 7 -> 0).
    _, rows = simulate(example_config(), [Request("R1", 3.10, 0, 7), Request("R2", 3.10, 0, 5)],
                       FCFSAllocator(example_config()))
    assert events_of(rows, "R1") == {
        "ASSIGN": (3.10, "E1", 0), "PICKUP": (5.10, "E1", 0), "DROPOFF": (22.22, "E1", 7)}
    assert events_of(rows, "R2") == {
        "ASSIGN": (3.10, "E1", 0), "PICKUP": (39.33, "E1", 0), "DROPOFF": (53.95, "E1", 5)}


# ---- SCAN (LOOK) ----

def test_scan_picks_up_on_the_way_in_the_same_direction():
    assert route_all(ScanRouting(), e1_model(), [
        Request("R1", 0.0, 0, 7), Request("R2", 0.0, 3, 5)]) == [0, 3, 5, 7]


def test_scan_leaves_the_opposite_direction_for_the_return_sweep():
    # Going up to 7: a passenger at 5 going down is served after the turn.
    assert route_all(ScanRouting(), e1_model(), [
        Request("R1", 0.0, 0, 7), Request("R2", 0.0, 5, 3)]) == [0, 7, 5, 3]


def test_scan_extends_the_sweep_past_a_turn_that_drops_passengers_off():
    # Plan 0, 7, 5, 0. R3 boards at 2 going up to 9: the sweep turned at 7,
    # where R1 alights, so it goes on to 9 after 7.
    assert route_all(ScanRouting(), e1_model(), [
        Request("R1", 0.0, 0, 7), Request("R2", 0.0, 5, 0), Request("R3", 0.0, 2, 9),
    ]) == [0, 2, 7, 9, 5, 0]


def test_scan_passes_a_pickup_only_turn_and_serves_it_on_the_way_back():
    # Plan 7, 0 (R1 waits at 7 to go down). R2 goes up from 2 to 9: the
    # elevator passes 7, drops R2 at 9, and picks R1 up on the way down.
    assert route_all(ScanRouting(), e1_model(), [
        Request("R1", 0.0, 7, 0), Request("R2", 0.0, 2, 9)]) == [2, 9, 7, 0]


def test_scan_does_not_reopen_at_the_floor_it_is_leaving():
    # The doors have just closed at 0 with R1 inside (report at 5.70, queue [7]).
    # R2 at 0 going up is not merged into a new stop at 0 now: it waits for the next sweep.
    model = e1_model()
    route_all(ScanRouting(), model, [Request("R1", 0.0, 0, 7)])
    model.sync(ElevatorState("E1", 5.70, 0, [7], persons=1))
    assert route_all(ScanRouting(), model, [Request("R2", 5.70, 0, 5)]) == [7, 0, 5]


def test_scan_picks_up_a_moving_elevator_can_still_brake_for():
    # allocation_method.md 4.1: at 12.00 E1 (moving 0 -> 7) can still stop at 3: plan 3, 5, 7.
    config = example_config()
    _, rows = simulate(config, [Request("R1", 3.10, 0, 7), Request("R2", 12.00, 3, 5)],
                       ScanAllocator(config))
    assert events_of(rows, "R2")["PICKUP"] == (17.22, "E1", 3)
    assert events_of(rows, "R2")["DROPOFF"] == (28.08, "E1", 5)
    assert events_of(rows, "R1")["DROPOFF"] == (38.94, "E1", 7)


def test_scan_too_close_to_brake_serves_on_a_later_sweep():
    config = example_config()
    _, rows = simulate(config, [Request("R1", 3.10, 0, 7), Request("R2", 13.00, 3, 5)],
                       ScanAllocator(config))
    assert events_of(rows, "R1")["DROPOFF"] == (22.22, "E1", 7)
    assert events_of(rows, "R2")["PICKUP"][0] > 22.22


# ---- the choice of elevator ----

def two_elevators_e1_at_floor_1():
    data = example_data()
    data["building"]["elevators"][0]["initial_floor"] = 1
    return SimulationConfig.from_json(data)


@pytest.mark.parametrize("allocator, chosen", [
    (FCFSAllocator, "E1"), (ScanAllocator, "E1"), (ETDAllocator, "E2")])
def test_baselines_choose_the_earliest_pickup_etd_the_least_total_time(allocator, chosen):
    # Request 0 -> 20 at 0. E1 (at 1) picks up at 5.65 but arrives at 39.02;
    # E2 (at 10, faster) picks up at 13.13 and arrives at 37.80.
    config = two_elevators_e1_at_floor_1()
    response = allocator(config).allocate(Request("R1", 0.0, 0, 20))
    assert response.elevator_id == chosen


@pytest.mark.parametrize("allocator", [FCFSAllocator, ScanAllocator], ids=["FCFS", "SCAN"])
def test_equal_pickup_times_go_to_the_lower_id(allocator):
    data = example_data()
    data["building"]["elevators"][1]["initial_floor"] = 0
    data["building"]["elevators"][1].update(
        door_open_s=2.0, door_close_s=2.5, max_speed_floors_per_s=0.8, acceleration_floors_per_s2=0.3)
    config = SimulationConfig.from_json(data)
    assert allocator(config).allocate(Request("R1", 0.0, 0, 12)).elevator_id == "E1"


@pytest.mark.parametrize("allocator", [FCFSAllocator, ScanAllocator], ids=["FCFS", "SCAN"])
def test_baselines_reject_requests_no_elevator_can_serve(allocator):
    config = example_config()
    with pytest.raises(ValueError, match="no elevator serves both floor 5 and floor 99"):
        allocator(config).allocate(Request("R1", 0.0, 5, 99))
    with pytest.raises(ValueError, match="src equals dst"):
        allocator(config).allocate(Request("R1", 0.0, 5, 5))
    with pytest.raises(ValueError, match="unknown elevator E9"):
        allocator(config).update(ElevatorState("E9", 0.0, 0, []))


# ---- whole runs with every allocator ----

@pytest.mark.slow
@pytest.mark.parametrize("allocator", ALLOCATORS, ids=NAMES)
@pytest.mark.parametrize("name", ["requests", "requests_up_peak", "requests_down_peak"])
def test_mirror_equals_the_allocator_model_after_every_event(allocator, name):
    config = load_config(EXAMPLE)  # boarding std 0.3: random boarding times
    alloc = allocator(config)
    requests = read_requests_csv(DATA / (name + ".csv"))
    sim = Simulator(config, requests, alloc)
    checked = []

    class Check(SimulationListener):
        def on_event(self, event, snapshot):
            for eid, elevator in sim.elevators.items():
                assert key(elevator.plan) == key(alloc.models[eid]), (event, eid)
            checked.append(event)

    sim.add_listener(Check())
    rows = sim.run()
    assert checked
    metrics = Metrics.compute(rows, sim.reissued, sim.allocation_times_s)
    assert metrics["passengers"] == len(requests)
    assert metrics["allocation_ms"]["count"] == len(requests) + len(sim.reissued)


@pytest.mark.slow
def test_scan_full_cars_under_heavy_load_count_from_the_original_request():
    """SCAN ignores capacity: passengers are left behind, request again, and all arrive."""
    data = example_data(std=4.0, max_persons=4)
    data["seed"] = 3
    config = SimulationConfig.from_json(data)
    requests = RequestGenerator(config).generate(300, 12, "up_peak")
    sim = Simulator(config, requests, ScanAllocator(config))
    rows = sim.run()
    assert sim.reissued  # the case really happens
    metrics = Metrics.compute(rows, sim.reissued, sim.allocation_times_s)
    assert metrics["passengers"] == len(requests)
    assert metrics["full_car_events"] == len(sim.reissued)
    new, original = next(iter(sim.reissued.items()))
    assert events_of(rows, original).keys() == {"ASSIGN"}  # left behind
    assert events_of(rows, original)["ASSIGN"][0] <= events_of(rows, new)["ASSIGN"][0]


@pytest.mark.slow
@pytest.mark.parametrize("allocator", ALLOCATORS, ids=NAMES)
@pytest.mark.parametrize("requests_path, config_path", runs(), ids=[short(r) for r, _ in runs()])
def test_external_files_run_end_to_end_with_every_allocator(allocator, requests_path, config_path,
                                                            tmp_path):
    config = load_config(config_path)
    requests = read_requests_csv(requests_path)
    sim = Simulator(config, requests, allocator(config))
    rows = sim.run()
    write_output_csv(tmp_path / "output.csv", rows)
    assert Metrics.compute(rows, sim.reissued)["passengers"] == len(requests)
