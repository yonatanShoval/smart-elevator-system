"""Tests for src/models/messages.py."""

import pytest

from src.models.messages import ElevatorState, OutputRow, Request, Response

R1 = {"request_id": "R1", "time_s": 3.10, "src": 0, "dst": 7}
RESPONSE = {"request_id": "R1", "elevator_id": "E1"}
STATE = {"elevator_id": "E1", "time_s": 8.80, "floor": 0, "queue": [7],
         "persons": 1, "load_kg": 75.0}
ROW = {"request_id": "R1", "time_s": 5.10, "src": 0, "dst": 7,
       "elevator_id": "E1", "event": "PICKUP", "floor": 0}


def test_request_round_trip():
    request = Request.from_dict(R1)
    assert (request.request_id, request.time_s, request.src, request.dst) == ("R1", 3.10, 0, 7)
    assert request.to_dict() == R1


def test_request_rejects_extra_key():
    with pytest.raises(ValueError, match="expected keys"):
        Request.from_dict(dict(R1, priority=1))


def test_request_rejects_missing_key():
    data = dict(R1)
    del data["dst"]
    with pytest.raises(ValueError, match="expected keys"):
        Request.from_dict(data)


@pytest.mark.parametrize("cls, data", [
    (Response, RESPONSE),
    (ElevatorState, STATE),
    (OutputRow, ROW),
])
def test_round_trip(cls, data):
    assert cls.from_dict(data).to_dict() == data


@pytest.mark.parametrize("cls, data", [
    (Response, RESPONSE),
    (ElevatorState, STATE),
    (OutputRow, ROW),
])
def test_rejects_extra_key(cls, data):
    with pytest.raises(ValueError, match="expected keys"):
        cls.from_dict(dict(data, extra=1))


@pytest.mark.parametrize("cls, data, key", [
    (Response, RESPONSE, "elevator_id"),
    (ElevatorState, STATE, "queue"),
    (OutputRow, ROW, "event"),
])
def test_rejects_missing_key(cls, data, key):
    data = dict(data)
    del data[key]
    with pytest.raises(ValueError, match="expected keys"):
        cls.from_dict(data)


def test_elevator_state_without_sensors_omits_them():
    data = {"elevator_id": "E2", "time_s": 0.0, "floor": 10, "queue": []}
    state = ElevatorState.from_dict(data)
    assert (state.persons, state.load_kg) == (None, None)
    assert state.to_dict() == data


def test_elevator_state_queue_is_copied():
    queue = [7, 12]
    state = ElevatorState("E1", 0.0, 0, queue)
    queue.append(20)
    state.to_dict()["queue"].append(30)
    assert state.queue == [7, 12]
