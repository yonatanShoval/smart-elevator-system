"""Tests for src/models/messages.py."""

import pytest

from src.models.messages import Request

R1 = {"request_id": "R1", "time_s": 3.10, "src": 0, "dst": 7}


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
