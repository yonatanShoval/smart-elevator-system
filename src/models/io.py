"""Reading and writing contract files. PC only (not for MicroPython)."""

import csv
import json
import math
import warnings
from pathlib import Path

from jsonschema import Draft202012Validator
from jsonschema.exceptions import best_match

from src.models.config import ConfigError, SimulationConfig
from src.models.messages import OutputRow, Request

SCHEMA_PATH = Path(__file__).parents[2] / "config" / "elevator-contract.schema.json"
TIME_DECIMALS = 2

_SCHEMA = json.loads(SCHEMA_PATH.read_text(encoding="utf-8"))
_CONFIG_VALIDATOR = Draft202012Validator(_SCHEMA)
_REQUEST_VALIDATOR = Draft202012Validator(
    {"$ref": "#/$defs/RequestsCsvRow", "$defs": _SCHEMA["$defs"]}
)
_OUTPUT_VALIDATOR = Draft202012Validator(
    {"$ref": "#/$defs/OutputCsvRow", "$defs": _SCHEMA["$defs"]}
)

# At one stop, passengers alight before others board.
_EVENT_RANK = {"ASSIGN": 0, "DROPOFF": 1, "PICKUP": 2}


def load_config(path):
    """Load a configuration, checking the schema and then the contract rules."""
    return SimulationConfig.from_json(load_config_data(path))


def load_config_data(path):
    """The configuration file as a dict, checked against the schema and the contract rules.

    This is the message RemoteAllocator sends once to the ESP32 (contract section 4):
    the file's own content, so the ESP32 receives exactly what the PC loaded.
    """
    try:
        data = json.loads(Path(path).read_text(encoding="utf-8"))
    except json.JSONDecodeError as error:
        raise ConfigError("{}: not valid JSON: {}".format(path, error)) from error
    error = best_match(_CONFIG_VALIDATOR.iter_errors(data))
    if error is not None:
        raise ConfigError("{}: {}: {}".format(path, error.json_path, error.message))
    SimulationConfig.from_json(data)  # contract rules (section 13)
    return data


def request_order(request):
    """Row order of requests.csv: by time, then by request_id as a string.

    String order means "R10" comes before "R2" when the times are equal.
    """
    return (request.time_s, request.request_id)


def _check_requests(requests):
    """Raise ValueError if any request is invalid. Does not check the order."""
    seen_ids = set()
    for r in requests:
        error = best_match(_REQUEST_VALIDATOR.iter_errors(r.to_dict()))
        if error is not None:
            raise ValueError("request {}: {}".format(r.request_id, error.message))
        if not math.isfinite(r.time_s):
            raise ValueError("request {}: time_s is not finite".format(r.request_id))
        if r.src == r.dst:
            raise ValueError("request {}: src equals dst".format(r.request_id))
        if r.request_id in seen_ids:
            raise ValueError("duplicate request_id: {}".format(r.request_id))
        seen_ids.add(r.request_id)


def _check_order(path, requests):
    """Raise ValueError if times decrease; only warn about ties in another order.

    Other groups may order equal times differently, for example by the number
    in the id. Such a file is usable, so its order is kept.
    """
    for previous, r in zip(requests, requests[1:]):
        if r.time_s < previous.time_s:
            raise ValueError(
                "{}: not sorted by time_s: {} appears after {}".format(
                    path, r.request_id, previous.request_id
                )
            )
        if request_order(r) < request_order(previous):
            warnings.warn(
                "{}: equal times not ordered by request_id: {} appears after {}; "
                "keeping the file order".format(path, r.request_id, previous.request_id),
                stacklevel=3,
            )


def read_requests_csv(path):
    """Read requests.csv, keeping the row order of the file.

    Raises ValueError if the file is invalid or not sorted by time. Equal times
    that are not ordered by request_id only cause a warning.
    """
    requests = []
    with open(path, encoding="utf-8", newline="") as file:
        reader = csv.reader(file)
        header = next(reader, None)
        if header != list(Request.FIELDS):
            raise ValueError("{}: wrong header: {}".format(path, header))
        for row in reader:
            try:
                request_id, time_s, src, dst = row
                requests.append(Request(request_id, float(time_s), int(src), int(dst)))
            except ValueError as error:
                raise ValueError(
                    "{}, line {}: {}".format(path, reader.line_num, error)
                ) from error
    _check_requests(requests)
    _check_order(path, requests)
    return requests


def write_requests_csv(path, requests):
    """Write requests.csv, sorted, with times rounded to TIME_DECIMALS.

    Times are rounded before sorting: two different times may become equal,
    and then request_id decides the order.
    """
    rows = [
        Request(r.request_id, round(r.time_s, TIME_DECIMALS), r.src, r.dst)
        for r in requests
    ]
    rows.sort(key=request_order)
    _check_requests(rows)
    with open(path, "w", encoding="utf-8", newline="") as file:
        writer = csv.writer(file, lineterminator="\n")
        writer.writerow(Request.FIELDS)
        for r in rows:
            time_text = "{:.{}f}".format(r.time_s, TIME_DECIMALS)
            writer.writerow([r.request_id, time_text, r.src, r.dst])


def output_order(row):
    """Row order of output.csv: chronological, and deterministic for equal times.

    Equal time, elevator and floor means one stop, so its rows stay together;
    within a stop, DROPOFF rows come before PICKUP rows.
    """
    return (row.time_s, row.elevator_id, row.floor, _EVENT_RANK[row.event], row.request_id)


def _check_output_row(row):
    """Raise ValueError if one row breaks the schema or the floor rule."""
    error = best_match(_OUTPUT_VALIDATOR.iter_errors(row.to_dict()))
    if error is not None:
        raise ValueError("request {}: {}".format(row.request_id, error.message))
    if not math.isfinite(row.time_s):
        raise ValueError("request {}: time_s is not finite".format(row.request_id))
    if row.src == row.dst:
        raise ValueError("request {}: src equals dst".format(row.request_id))
    expected_floor = row.dst if row.event == "DROPOFF" else row.src
    if row.floor != expected_floor:
        raise ValueError(
            "request {}: {} at floor {}, expected {}".format(
                row.request_id, row.event, row.floor, expected_floor
            )
        )


def _check_output_request(request_id, events):
    """Raise ValueError if the rows of one request do not form a valid passenger.

    events maps each event name to its row. Valid sets: ASSIGN alone (the
    passenger found the elevator full and re-requested under a new id), or
    ASSIGN, PICKUP and DROPOFF with ASSIGN <= PICKUP < DROPOFF.
    """
    if "ASSIGN" not in events:
        raise ValueError("request {}: no ASSIGN row".format(request_id))
    if ("PICKUP" in events) != ("DROPOFF" in events):
        raise ValueError("request {}: PICKUP and DROPOFF must appear together".format(request_id))
    rows = list(events.values())
    for field in ("src", "dst", "elevator_id"):
        if len({getattr(row, field) for row in rows}) > 1:
            raise ValueError("request {}: rows differ in {}".format(request_id, field))
    if "PICKUP" in events:
        assign, pickup, dropoff = (events[e].time_s for e in OutputRow.EVENTS)
        if not assign <= pickup < dropoff:
            raise ValueError(
                "request {}: times must satisfy ASSIGN <= PICKUP < DROPOFF, got {} {} {}".format(
                    request_id, assign, pickup, dropoff
                )
            )


def check_output_rows(rows):
    """Raise ValueError if any row, or the rows of any request, are invalid."""
    by_request = {}
    for row in rows:
        _check_output_row(row)
        events = by_request.setdefault(row.request_id, {})
        if row.event in events:
            raise ValueError("request {}: {} appears twice".format(row.request_id, row.event))
        events[row.event] = row
    for request_id, events in by_request.items():
        _check_output_request(request_id, events)


def read_output_csv(path):
    """Read output.csv, returned in output_order.

    The contract does not fix the row order, so any order is accepted and the
    rows are sorted. Raises ValueError if the file is invalid.
    """
    rows = []
    with open(path, encoding="utf-8", newline="") as file:
        reader = csv.reader(file)
        header = next(reader, None)
        if header != list(OutputRow.FIELDS):
            raise ValueError("{}: wrong header: {}".format(path, header))
        for line in reader:
            try:
                request_id, time_s, src, dst, elevator_id, event, floor = line
                rows.append(OutputRow(
                    request_id, float(time_s), int(src), int(dst), elevator_id, event, int(floor)
                ))
            except ValueError as error:
                raise ValueError(
                    "{}, line {}: {}".format(path, reader.line_num, error)
                ) from error
    check_output_rows(rows)
    rows.sort(key=output_order)
    return rows


def write_output_csv(path, rows):
    """Write output.csv in output_order, with times rounded to TIME_DECIMALS.

    Nothing is written if any row is invalid.
    """
    rounded = [
        OutputRow(r.request_id, round(r.time_s, TIME_DECIMALS), r.src, r.dst,
                  r.elevator_id, r.event, r.floor)
        for r in rows
    ]
    check_output_rows(rounded)
    rounded.sort(key=output_order)
    with open(path, "w", encoding="utf-8", newline="") as file:
        writer = csv.writer(file, lineterminator="\n")
        writer.writerow(OutputRow.FIELDS)
        for r in rounded:
            time_text = "{:.{}f}".format(r.time_s, TIME_DECIMALS)
            writer.writerow([r.request_id, time_text, r.src, r.dst, r.elevator_id, r.event, r.floor])
