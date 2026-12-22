"""Tests for src/models/config.py, based on config/example.config.json."""

import json
import random
from pathlib import Path

import pytest

from src.models.config import BoardingTime, ConfigError, Floors, SimulationConfig

EXAMPLE = Path(__file__).parent.parent / "config" / "example.config.json"


@pytest.fixture
def data():
    return json.loads(EXAMPLE.read_text(encoding="utf-8"))


@pytest.fixture
def building(data):
    return SimulationConfig.from_json(data).building


def test_example_loads(data):
    config = SimulationConfig.from_json(data)
    assert config.seed == 42
    assert config.building.name == "Ariel Tower"
    assert config.building.metadata.lobby_floor == 0
    assert config.building.metadata.notes is None
    assert [e.id for e in config.building.elevators] == ["E1", "E2"]


def test_optional_building_fields_may_be_absent(data):
    del data["building"]["metadata"]
    del data["building"]["address"]
    building = SimulationConfig.from_json(data).building
    assert building.address is None
    assert building.metadata.lobby_floor is None


def test_floors_from_range_and_from_list():
    assert Floors.from_json({"min": -2, "max": 1}).values == [-2, -1, 0, 1]
    floors = Floors.from_json([12, 0, 10])
    assert floors.values == [0, 10, 12]
    assert (floors.lowest(), floors.highest()) == (0, 12)
    assert floors.contains(10)
    assert not floors.contains(11)


# Expected values are from docs/allocation_method.md section 8.
@pytest.mark.parametrize("elevator_id, src, dst, expected", [
    ("E1", 0, 7, 11.42),
    ("E1", 7, 0, 11.42),
    ("E1", 0, 12, 17.67),
    ("E2", 10, 0, 11.33),
    ("E2", 0, 12, 13.00),
])
def test_travel_time_matches_worked_example(building, elevator_id, src, dst, expected):
    elevator = building.get_elevator(elevator_id)
    assert elevator.travel_time(src, dst) == pytest.approx(expected, abs=0.005)


def test_travel_time_too_short_for_full_speed(building):
    # E1 needs 0.8^2 / 0.3 = 2.13 floors to reach full speed.
    e1 = building.get_elevator("E1")
    assert e1.travel_time(0, 1) == pytest.approx(3.65, abs=0.005)  # 2 * sqrt(1 / 0.3)
    assert e1.travel_time(5, 5) == 0


@pytest.mark.parametrize("distance", [1, 7])  # too short for full speed, and long enough
def test_motion_at_agrees_with_travel_time(building, distance):
    e1 = building.get_elevator("E1")
    total = e1.travel_time(0, distance)
    assert e1.motion_at(distance, 0.0) == (0, 0)
    assert e1.motion_at(distance, -1.0) == (0, 0)
    position, speed = e1.motion_at(distance, total)
    assert position == pytest.approx(distance)
    assert speed == pytest.approx(0, abs=1e-9)
    # Halfway in time is halfway in distance: the profile is symmetric.
    assert e1.motion_at(distance, total / 2)[0] == pytest.approx(distance / 2)


def test_motion_at_full_speed_and_braking_distance(building):
    e1 = building.get_elevator("E1")
    # Full speed 0.8 after 0.8 / 0.3 = 2.67 s, at 0.8^2 / (2 * 0.3) = 1.07 floors.
    assert e1.motion_at(7, 4.0) == pytest.approx((1.0667 + 0.8 * (4.0 - 2.6667), 0.8), abs=1e-3)
    assert e1.braking_distance(0.8) == pytest.approx(1.0667, abs=1e-3)


def test_expected_dwell_time(building):
    # 2.0 + 3 * 1.2 + 2.5
    assert building.get_elevator("E1").expected_dwell_time(3) == pytest.approx(8.1)


def test_eligible_elevators(building):
    assert [e.id for e in building.eligible_elevators(0, 7)] == ["E1"]
    assert [e.id for e in building.eligible_elevators(0, 12)] == ["E1", "E2"]


def test_get_unknown_elevator(building):
    with pytest.raises(KeyError):
        building.get_elevator("E9")


def test_boarding_sample_is_reproducible_and_clipped():
    boarding = BoardingTime(mean=1.0, std=5.0, min=0.3)
    first_rng, second_rng = random.Random(42), random.Random(42)
    first = [boarding.sample(first_rng) for _ in range(200)]
    second = [boarding.sample(second_rng) for _ in range(200)]
    assert first == second
    assert min(first) == 0.3


def _duplicate_id(b):
    b["elevators"][1]["id"] = "E1"


def _floor_outside_building(b):
    b["elevators"][1]["floors"].append(21)


def _initial_floor_not_served(b):
    b["elevators"][1]["initial_floor"] = 5


def _max_below_min(b):
    b["floors"] = {"min": 5, "max": 1}


def _boarding_min_above_mean(b):
    b["elevators"][0]["boarding_time_s"]["min"] = 2.0


def _lobby_outside_building(b):
    b["metadata"]["lobby_floor"] = 99


@pytest.mark.parametrize("break_rule, message", [
    (_duplicate_id, "duplicate elevator id"),
    (_floor_outside_building, "floor 21 is not in the building"),
    (_initial_floor_not_served, "initial_floor 5 is not served"),
    (_max_below_min, "is below min"),
    (_boarding_min_above_mean, "boarding min is above mean"),
    (_lobby_outside_building, "lobby_floor 99"),
])
def test_contract_rules_are_enforced(data, break_rule, message):
    break_rule(data["building"])
    with pytest.raises(ConfigError, match=message):
        SimulationConfig.from_json(data)
