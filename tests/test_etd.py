"""Tests for src/algorithm: the Allocator interface, ElevatorModel and ETDAllocator.

The first tests reproduce the worked example of allocation_method.md section 8.
"""

import ast
from pathlib import Path

import pytest

from src.algorithm.allocator import Allocator
from src.algorithm.elevator_model import INF, Stop
from src.algorithm.etd import ETDAllocator
from src.algorithm.routing import RoutingPolicy
from src.models.config import SimulationConfig
from src.models.io import load_config
from src.models.messages import ElevatorState, Request

ROOT = Path(__file__).parent.parent
EXAMPLE = ROOT / "config" / "example.config.json"

# E1 of the example configuration, with all floors 0..20.
BASE_ELEVATOR = {
    "id": "E1",
    "floors": {"min": 0, "max": 20},
    "initial_floor": 0,
    "max_weight_kg": 1000,
    "max_persons": 13,
    "door_open_s": 2.0,
    "door_close_s": 2.5,
    "max_speed_floors_per_s": 0.8,
    "acceleration_floors_per_s2": 0.3,
    "boarding_time_s": {"mean": 1.2, "std": 0.3, "min": 0.3},
}


def make_config(*overrides):
    """A building with one elevator per override dict, each based on BASE_ELEVATOR."""
    elevators = [dict(BASE_ELEVATOR, **o) for o in overrides]
    return SimulationConfig.from_json({
        "seed": 1,
        "building": {"name": "Test", "floors": {"min": -2, "max": 20}, "elevators": elevators},
    })


def floors(model):
    return [stop.floor for stop in model.stops]


@pytest.fixture
def example():
    return ETDAllocator(load_config(EXAMPLE))


@pytest.fixture
def after_r1(example):
    example.allocate(Request("R1", 3.10, 0, 7))
    return example


# ---- worked example, allocation_method.md section 8 ----

def test_worked_example_r1_goes_to_e1_with_contract_times(example):
    response = example.allocate(Request("R1", 3.10, 0, 7))
    assert response.to_dict() == {"request_id": "R1", "elevator_id": "E1"}
    model = example.models["E1"]
    pickups, dropoffs = model.event_times(model.stops, 3.10)
    assert pickups["R1"] == pytest.approx(5.10, abs=0.005)
    assert dropoffs["R1"] == pytest.approx(22.22, abs=0.005)


def test_worked_example_r2_costs_and_choice(after_r1):
    r2 = Request("R2", 9.85, 0, 12)
    e1, e2 = after_r1.models["E1"], after_r1.models["E2"]
    assert after_r1.cost(e1, r2) == pytest.approx(52.85, abs=0.005)
    assert after_r1.cost(e2, r2) == pytest.approx(31.13, abs=0.005)
    assert [s.floor for s in e1.plan_with(r2)] == [7, 0, 12]
    assert after_r1.allocate(r2).elevator_id == "E2"


def test_plan_with_does_not_change_the_model(after_r1):
    model = after_r1.models["E1"]
    model.advance(9.85)
    before = [(s.floor, list(s.pickups), list(s.dropoffs)) for s in model.stops]
    model.plan_with(Request("R2", 9.85, 0, 12))
    assert [(s.floor, s.pickups, s.dropoffs) for s in model.stops] == before


# ---- validity rules, allocation_method.md section 4 ----

def test_r3_moving_elevator_does_not_turn_back(after_r1):
    # E1 left floor 0 at 8.80 toward 7. Only E1 serves floor 5.
    after_r1.allocate(Request("R3", 9.85, 0, 5))
    assert floors(after_r1.models["E1"]) == [7, 0, 5]


def test_pickup_on_the_way(after_r1):
    after_r1.allocate(Request("R3", 9.85, 3, 5))
    assert floors(after_r1.models["E1"]) == [3, 5, 7]


# E1 leaves floor 0 at 8.80 toward 7 (v = 0.8, a = 0.3). It reaches full speed
# after 2.67 s and 1.07 floors, and needs 1.07 floors to brake from full speed.
# It passes floor 3 at 13.88 and starts braking for floor 7 at 17.55.
@pytest.mark.parametrize("now, position, nearest", [
    (9.85, 0.17, 1),    # just left: floor 1 is still reachable
    (12.00, 1.49, 3),   # can stop by 2.56: floor 3 is reachable
    (13.00, 2.29, 4),   # can stop only by 3.36: floor 3 is too close
    (13.88, 3.00, 5),   # passing floor 3
    (18.00, 6.26, 7),   # braking for floor 7, arrives at 20.22
])
def test_position_and_nearest_stop_floor(after_r1, now, position, nearest):
    model = after_r1.models["E1"]
    model.advance(now)
    assert model.position(now)[0] == pytest.approx(position, abs=0.005)
    assert model.nearest_stop_floor(now) == nearest


@pytest.mark.parametrize("now, expected", [
    (12.00, [3, 5, 7]),  # can still brake for floor 3: pick up on the way
    (13.00, [7, 3, 5]),  # too close to brake for floor 3
    (14.00, [7, 3, 5]),  # already passed floor 3
])
def test_r3_pickup_only_where_the_elevator_can_still_stop(after_r1, now, expected):
    after_r1.allocate(Request("R3", now, 3, 5))
    assert floors(after_r1.models["E1"]) == expected


def test_r3_while_braking_only_the_target_floor(after_r1):
    # At 18.00 E1 is braking for floor 7; floor 8 lies ahead but cannot be first.
    after_r1.allocate(Request("R3", 18.0, 8, 10))
    assert floors(after_r1.models["E1"]) == [7, 8, 10]


def test_r4_never_carries_a_passenger_away(after_r1):
    # Picking up at 3 on the way up would carry R3 away from floor 1.
    after_r1.allocate(Request("R3", 9.85, 3, 1))
    assert floors(after_r1.models["E1"]) == [7, 3, 1]


@pytest.mark.parametrize("max_persons, expected", [
    (1, [0, 10, 2, 5]),  # B must wait until A has left
    (2, [0, 2, 5, 10]),  # room for both: B rides on the way
])
def test_r5_capacity(max_persons, expected):
    allocator = ETDAllocator(make_config({"max_persons": max_persons}))
    allocator.allocate(Request("A", 0.0, 0, 10))
    allocator.allocate(Request("B", 1.0, 2, 5))
    assert floors(allocator.models["E1"]) == expected


def test_same_floor_is_merged_into_one_stop(after_r1):
    # At 3.5 E1 is opening its doors at floor 0 for R1; R9 boards at the same stop.
    model = after_r1.models["E1"]
    model.advance(3.5)
    r9 = Request("R9", 3.5, 0, 7)
    plan = model.plan_with(r9)
    assert [(s.floor, s.pickups, s.dropoffs) for s in plan] == [
        (0, ["R1", "R9"], []),
        (7, [], ["R1", "R9"]),
    ]
    # R9 arrives at 23.42 (19.92 s after the call); R1 is delayed by one boarding, 1.2 s.
    assert model.marginal_cost(plan, r9) == pytest.approx(21.12, abs=0.005)


# ---- ties and determinism ----

def test_equal_cost_goes_to_lower_id_whatever_the_order():
    allocator = ETDAllocator(make_config({"id": "E2"}, {"id": "E1"}))
    assert allocator.allocate(Request("R1", 0.0, 0, 7)).elevator_id == "E1"


# ---- edge cases (CLAUDE.md, lessons from Ex1) ----

def test_single_elevator():
    allocator = ETDAllocator(make_config({}))
    assert allocator.allocate(Request("R1", 0.0, 5, 0)).elevator_id == "E1"


def test_negative_floor(example):
    # Only E1 serves floor -2.
    assert example.allocate(Request("R1", 0.0, -2, 0)).elevator_id == "E1"


def test_partial_floor_set(example):
    # E2 skips floors 1-9, so it cannot serve floor 5; it is idle at 10, so it wins 10 -> 15.
    assert example.allocate(Request("R1", 0.0, 5, 12)).elevator_id == "E1"
    assert example.allocate(Request("R2", 0.0, 10, 15)).elevator_id == "E2"


def test_equal_request_times_share_one_stop(example):
    example.allocate(Request("R1", 0.0, 0, 7))
    example.allocate(Request("R2", 0.0, 0, 7))
    assert [(s.floor, s.pickups) for s in example.models["E1"].stops] == [
        (0, ["R1", "R2"]), (7, []),
    ]


def test_no_eligible_elevator_fails_loudly():
    allocator = ETDAllocator(make_config(
        {"floors": {"min": 0, "max": 5}},
        {"id": "E2", "floors": {"min": 10, "max": 20}, "initial_floor": 10},
    ))
    with pytest.raises(ValueError, match="no elevator serves both floor 3 and floor 15"):
        allocator.allocate(Request("R1", 0.0, 3, 15))


def test_src_equals_dst_fails_loudly(example):
    with pytest.raises(ValueError, match="src equals dst"):
        example.allocate(Request("R1", 0.0, 4, 4))


# ---- synchronization, allocation_method.md section 7 ----

def test_late_report_shifts_predicted_times(after_r1):
    # Predicted: doors closed at 0 at 8.80. Reported: 10.00, so 1.20 s later.
    model = after_r1.models["E1"]
    after_r1.update(ElevatorState("E1", 10.0, 0, [7], persons=1))
    assert model.arrival_times(model.stops, 10.0)["R1"] == pytest.approx(22.22 + 1.2, abs=0.005)


def test_report_removes_served_stops_and_keeps_the_rest(after_r1):
    after_r1.allocate(Request("R3", 9.85, 0, 5))
    model = after_r1.models["E1"]
    after_r1.update(ElevatorState("E1", 26.0, 7, [0, 5], persons=0))
    assert [(s.floor, s.pickups, s.dropoffs) for s in model.stops] == [
        (0, ["R3"], []), (5, [], ["R3"]),
    ]
    assert (model.floor, model.time_s, model.onboard) == (7, 26.0, 0)


def test_full_by_weight_gets_no_pickups(example):
    # Without the flag E2, idle at 10, would win 10 -> 15.
    example.update(ElevatorState("E2", 0.0, 10, [], load_kg=1600.0))
    assert example.allocate(Request("R1", 1.0, 10, 15)).elevator_id == "E1"
    # The next report clears the flag.
    example.update(ElevatorState("E2", 2.0, 10, [], load_kg=0.0))
    assert example.allocate(Request("R2", 3.0, 10, 15)).elevator_id == "E2"


def test_full_flag_is_ignored_when_every_elevator_is_full():
    allocator = ETDAllocator(make_config({}))
    allocator.update(ElevatorState("E1", 0.0, 0, [], load_kg=1000.0))
    assert allocator.allocate(Request("R1", 1.0, 0, 7)).elevator_id == "E1"


def test_report_from_unknown_elevator_fails_loudly(example):
    with pytest.raises(ValueError, match="unknown elevator E9"):
        example.update(ElevatorState("E9", 0.0, 0, []))


def test_without_reports_stops_are_removed_by_prediction(after_r1):
    # R1's doors close at 7 at 25.92; nobody reports, so the model moves on by itself.
    model = after_r1.models["E1"]
    model.advance(30.0)
    assert (floors(model), model.floor, model.onboard) == ([], 7, 0)


def test_after_a_report_only_reports_remove_stops(example):
    example.update(ElevatorState("E1", 0.0, 0, [], persons=0))
    example.allocate(Request("R1", 3.10, 0, 7))
    model = example.models["E1"]
    model.advance(30.0)  # predicted done at 25.92, but no report says so
    assert floors(model) == [0, 7]
    example.update(ElevatorState("E1", 26.5, 7, [], persons=0))
    assert floors(model) == []


def test_a_late_stop_cannot_end_before_now(example):
    # Predicted: doors close at 0 at 8.80. At 10.00 no report has come: still at 0.
    example.update(ElevatorState("E1", 0.0, 0, [], persons=0))
    example.allocate(Request("R1", 3.10, 0, 7))
    model = example.models["E1"]
    model.advance(10.0)
    assert model.arrival_times(model.stops, 10.0)["R1"] == pytest.approx(10.0 + 11.42 + 2.0, abs=0.005)


# ---- robustness: an answer for every valid request ----

def test_r108_model_out_of_step_with_reality_still_answers():
    """The R108 failure, made small (one elevator, max_persons 4).

    The model believes R46, R86 and R104 are inside (their pickups were lost),
    but the plan goes up to 7 and then down to 0: the current plan already
    breaks R4 for all three. Before the fix, R4 checked the whole plan, so every
    candidate failed, appending at the end included.
    """
    allocator = ETDAllocator(make_config({"max_persons": 4}))
    model = allocator.models["E1"]
    model.floor, model.time_s, model.onboard, model.reported = 5, 100.0, 2, True
    model.stops = [Stop(7), Stop(0), Stop(4, dropoffs=["R46"]),
                   Stop(16, dropoffs=["R86", "R104"])]
    before = model._carried_away(model.stops)
    assert before == {"R46", "R86", "R104"}

    response = allocator.allocate(Request("R108", 101.0, 2, 17))

    assert response.elevator_id == "E1"
    plan = model.stops
    assert [s.floor for s in plan if "R108" in s.pickups] == [2]
    assert [s.floor for s in plan if "R108" in s.dropoffs] == [17]
    assert model._carried_away(plan) <= before  # nobody new is carried away


def test_r5_counts_only_an_excess_the_new_passenger_creates():
    model = ETDAllocator(make_config({"max_persons": 4})).models["E1"]
    model.onboard = 6  # out of step: already above max_persons
    plan = [Stop(3, pickups=["N"]), Stop(5, dropoffs=["N"])]
    assert not model.is_full_at(plan, "N")
    model.onboard = 4  # exactly full: the new passenger would make it 5
    assert model.is_full_at(plan, "N")


def test_fallback_appends_when_no_insertion_is_valid(after_r1):
    # At 23.00 E1's doors at 7 have been open since 22.22. R2 waits at 7 for floor 3:
    # boarding at that stop would be before the call (R2), so every insertion is invalid.
    model = after_r1.models["E1"]
    r2 = Request("R2", 23.0, 7, 3)
    model.advance(23.0)
    assert model.best_insertion(r2) == (INF, None)

    assert after_r1.allocate(r2).elevator_id == "E1"
    # The doors open again at 7: R1 leaves at 25.92, R2 boards at 27.92.
    assert [(s.floor, s.pickups, s.dropoffs) for s in model.stops] == [
        (7, [], ["R1"]), (7, ["R2"], []), (3, [], ["R2"]),
    ]
    pickups, _ = model.event_times(model.stops, 23.0)
    assert pickups["R2"] == pytest.approx(27.92, abs=0.005)


def test_two_stops_at_one_floor_stay_apart(after_r1):
    after_r1.allocate(Request("R2", 23.0, 7, 3))
    after_r1.allocate(Request("R3", 23.5, 3, 0))
    assert floors(after_r1.models["E1"])[:2] == [7, 7]


def test_routing_policy_matches_the_allocator(after_r1):
    # The plan the simulator gets from the policy is the plan the allocator committed.
    mirror = ETDAllocator(load_config(EXAMPLE))
    mirror.allocate(Request("R1", 3.10, 0, 7))
    model = mirror.models["E1"]
    r2 = Request("R2", 23.0, 7, 3)  # needs the fallback
    model.advance(23.0)
    plan = after_r1.routing_policy().route(model, r2)
    after_r1.allocate(r2)
    shape = lambda stops: [(s.floor, s.pickups, s.dropoffs) for s in stops]
    assert shape(plan) == shape(after_r1.models["E1"].stops)


# ---- interface and MicroPython rules ----

def test_interface_methods_are_not_implemented():
    with pytest.raises(NotImplementedError):
        Allocator().allocate(Request("R1", 0.0, 0, 1))
    with pytest.raises(NotImplementedError):
        Allocator().update(ElevatorState("E1", 0.0, 0, []))
    with pytest.raises(NotImplementedError):
        Allocator().routing_policy()
    with pytest.raises(NotImplementedError):
        RoutingPolicy().route(None, Request("R1", 0.0, 0, 1))


MICROPYTHON_FILES = sorted((ROOT / "src" / "algorithm").glob("*.py")) + [
    ROOT / "src" / "models" / "config.py",
    ROOT / "src" / "models" / "messages.py",
]


@pytest.mark.parametrize("path", MICROPYTHON_FILES, ids=lambda p: p.name)
def test_micropython_rules(path):
    tree = ast.parse(path.read_text(encoding="utf-8"))
    for node in ast.walk(tree):
        if isinstance(node, ast.Import):
            modules = [alias.name for alias in node.names]
        elif isinstance(node, ast.ImportFrom):
            modules = [node.module]
        else:
            modules = []
        for module in modules:
            assert module.split(".")[0] in ("json", "math", "random", "src"), module
        if isinstance(node, ast.Call) and isinstance(node.func, ast.Name):
            assert node.func.id != "open", "file access in {}".format(path.name)
