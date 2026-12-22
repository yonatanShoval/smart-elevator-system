"""Tests for src/generator/request_generator.py.

The statistical tests use a fixed seed, so their results never vary.
"""

import json
from pathlib import Path

import pytest

from src.generator.request_generator import NORMAL_MIX, PEAK_MIX, RequestGenerator
from src.models.config import SimulationConfig
from src.models.io import read_requests_csv

EXAMPLE = Path(__file__).parent.parent / "config" / "example.config.json"
LARGE_RUN = (36000, 60)  # 10 hours, one request per second: about 36,000 requests


@pytest.fixture
def data():
    return json.loads(EXAMPLE.read_text(encoding="utf-8"))


def generate(data, *args, **kwargs):
    return RequestGenerator(SimulationConfig.from_json(data)).generate(*args, **kwargs)


def as_dicts(requests):
    return [r.to_dict() for r in requests]


def shares(requests, lobby=0):
    """Percentages of trips: from lobby, to lobby, between floors."""
    from_lobby = sum(r.src == lobby for r in requests)
    to_lobby = sum(r.dst == lobby for r in requests)
    total = len(requests)
    return [100 * n / total for n in (from_lobby, to_lobby, total - from_lobby - to_lobby)]


def test_same_seed_gives_same_requests(data):
    assert as_dicts(generate(data, 600, 6)) == as_dicts(generate(data, 600, 6))


def test_different_seed_gives_different_requests(data):
    first = generate(data, 600, 6)
    data["seed"] = 43
    assert as_dicts(first) != as_dicts(generate(data, 600, 6))


def test_every_request_is_valid(data):
    building = SimulationConfig.from_json(data).building
    requests = generate(data, *LARGE_RUN)
    assert all(0 <= r.time_s <= LARGE_RUN[0] for r in requests)
    assert all(r.src != r.dst for r in requests)
    assert all(building.eligible_elevators(r.src, r.dst) for r in requests)
    assert len({r.request_id for r in requests}) == len(requests)


def test_only_connected_floors_are_used(data):
    # Without E1, only 0 and 10..20 are served.
    data["building"]["elevators"].pop(0)
    used = {floor for r in generate(data, 6000, 60) for floor in (r.src, r.dst)}
    assert used == {0, *range(10, 21)}


def test_arrival_rate(data):
    assert len(generate(data, *LARGE_RUN)) == pytest.approx(36000, rel=0.03)


@pytest.mark.parametrize("building_type", NORMAL_MIX)
def test_normal_mix_follows_building_type(data, building_type):
    data["building"]["metadata"]["building_type"] = building_type
    assert shares(generate(data, *LARGE_RUN)) == pytest.approx(NORMAL_MIX[building_type], abs=1.5)


def test_absent_building_type_uses_mixed(data):
    del data["building"]["metadata"]["building_type"]
    assert shares(generate(data, *LARGE_RUN)) == pytest.approx(NORMAL_MIX["mixed"], abs=1.5)


@pytest.mark.parametrize("profile", PEAK_MIX)
def test_peak_profile_replaces_mix(data, profile):
    requests = generate(data, *LARGE_RUN, profile=profile)
    assert shares(requests) == pytest.approx(PEAK_MIX[profile], abs=1.5)


def test_all_profiles_have_same_arrival_times(data):
    runs = {p: generate(data, *LARGE_RUN, profile=p) for p in ("normal", *PEAK_MIX)}
    times = {p: [(r.request_id, r.time_s) for r in requests] for p, requests in runs.items()}
    assert times["up_peak"] == times["normal"]
    assert times["down_peak"] == times["normal"]
    # Only the trips differ.
    trips = {p: [(r.src, r.dst) for r in requests] for p, requests in runs.items()}
    assert trips["up_peak"] != trips["normal"]
    assert trips["down_peak"] != trips["up_peak"]


def test_default_profile_is_normal(data):
    assert as_dicts(generate(data, 600, 6)) == as_dicts(generate(data, 600, 6, profile="normal"))


@pytest.mark.parametrize("mix", [*NORMAL_MIX.values(), *PEAK_MIX.values()])
def test_mixes_sum_to_100(mix):
    assert sum(mix) == 100


def test_no_lobby_makes_all_pairs_equally_likely(data):
    del data["building"]["metadata"]["lobby_floor"]
    # Floor 0 is the source of 22 of the 23 * 22 pairs.
    assert shares(generate(data, *LARGE_RUN))[0] == pytest.approx(100 / 23, abs=0.5)


def test_no_lobby_rejects_peak_profile(data):
    del data["building"]["metadata"]["lobby_floor"]
    with pytest.raises(ValueError, match="requires lobby_floor"):
        generate(data, 600, 6, profile="up_peak")


def test_two_floor_building_has_no_trips_between_floors(data):
    building = data["building"]
    building["floors"] = [0, 1]
    building["elevators"].pop(1)
    building["elevators"][0]["floors"] = [0, 1]
    requests = generate(data, 600, 60)
    assert {(r.src, r.dst) for r in requests} == {(0, 1), (1, 0)}


@pytest.mark.parametrize("args, message", [
    ((0, 6), "duration_s"),
    ((600, 0), "arrivals_per_minute"),
    ((600, 6, "lunch"), "unknown profile"),
])
def test_invalid_arguments(data, args, message):
    with pytest.raises(ValueError, match=message):
        generate(data, *args)


def test_save_then_read_gives_same_requests(data, tmp_path):
    generator = RequestGenerator(SimulationConfig.from_json(data))
    # A high rate produces equal times, so the tie order is exercised too.
    requests = generator.generate(600, 600)
    times = [r.time_s for r in requests]
    assert len(set(times)) < len(times)
    path = tmp_path / "requests.csv"
    generator.save(path, requests)
    assert as_dicts(read_requests_csv(path)) == as_dicts(requests)
