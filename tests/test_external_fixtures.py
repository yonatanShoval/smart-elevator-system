"""Interoperability: our readers and our allocator on files made by other groups.

Every file under tests/fixtures/external/ is found automatically, so new files
need no code change. Each source group has its own folder with a README.md that
lists, in its "Runs" table, the configuration of every requests file.

A file's kind is detected by its content, not its name:
.json is a configuration; a .csv is told apart by its header line.
A file of any other kind fails the test, so nothing is skipped silently.
"""

import re
from pathlib import Path

import pytest

from src.algorithm.etd import ETDAllocator
from src.models.io import load_config, read_output_csv, read_requests_csv
from src.models.messages import OutputRow, Request

EXTERNAL = Path(__file__).parent / "fixtures" / "external"
REQUESTS_HEADER = ",".join(Request.FIELDS)
OUTPUT_HEADER = ",".join(OutputRow.FIELDS)
RUN_ROW = re.compile(r"^\| `([^`]+\.csv)` \| `([^`]+\.json)` \|\s*$", re.MULTILINE)


def kind_of(path):
    """'config', 'requests' or 'output'. Raises ValueError for anything else."""
    if path.suffix == ".json":
        return "config"
    if path.suffix == ".csv":
        with open(path, encoding="utf-8", newline="") as file:
            header = file.readline().rstrip("\r\n")
        if header == REQUESTS_HEADER:
            return "requests"
        if header == OUTPUT_HEADER:
            return "output"
        raise ValueError("{}: unknown CSV header: {!r}".format(path, header))
    raise ValueError("{}: unknown file kind".format(path))


def data_files():
    return sorted(p for p in EXTERNAL.rglob("*") if p.is_file() and p.name != "README.md")


def files_of(kind):
    return [p for p in data_files() if kind_of(p) == kind]


def source_folders():
    return sorted(p for p in EXTERNAL.iterdir() if p.is_dir())


def runs():
    """(requests path, config path) pairs from every source folder's README."""
    pairs = []
    for folder in source_folders():
        readme = (folder / "README.md").read_text(encoding="utf-8")
        for requests, config in RUN_ROW.findall(readme):
            pairs.append((folder / requests, folder / config))
    return pairs


def short(path):
    return path.relative_to(EXTERNAL).as_posix()


READERS = {"config": load_config, "requests": read_requests_csv, "output": read_output_csv}


def test_there_are_external_files():
    assert source_folders(), "no source folder in tests/fixtures/external"
    for folder in source_folders():
        assert (folder / "README.md").is_file(), "{}: README.md missing".format(folder.name)
    assert data_files()


@pytest.mark.parametrize("path", data_files(), ids=short)
def test_our_reader_accepts_the_file(path):
    READERS[kind_of(path)](path)


def test_every_requests_file_has_a_configuration():
    mapped = {requests for requests, _ in runs()}
    for path in files_of("requests"):
        assert path in mapped, "{} is not in its README's Runs table".format(short(path))
    for requests, config in runs():
        assert requests.is_file(), "README names a missing file: {}".format(short(requests))
        assert config.is_file(), "README names a missing file: {}".format(short(config))


@pytest.mark.parametrize("output_path", files_of("output"), ids=short)
def test_output_assigns_every_request_once(output_path):
    """X.output.csv has one ASSIGN row per request of X.csv, with the same data."""
    name = output_path.name[: -len(".output.csv")] + ".csv"
    folder = next(f for f in source_folders() if f in output_path.parents)
    matches = [p for p in files_of("requests") if p.name == name and folder in p.parents]
    assert len(matches) == 1, "{}: expected one requests file {}".format(short(output_path), name)
    requests = {r.request_id: r for r in read_requests_csv(matches[0])}
    assigns = [row for row in read_output_csv(output_path) if row.event == "ASSIGN"]
    assert sorted(row.request_id for row in assigns) == sorted(requests)
    for row in assigns:
        r = requests[row.request_id]
        assert (row.time_s, row.src, row.dst) == (r.time_s, r.src, r.dst), row.request_id


@pytest.mark.parametrize("requests_path, config_path", runs(),
                         ids=[short(r) for r, _ in runs()])
def test_our_allocator_serves_every_external_request(requests_path, config_path):
    config = load_config(config_path)
    allocator = ETDAllocator(config)
    for request in read_requests_csv(requests_path):
        response = allocator.allocate(request)
        assert response.request_id == request.request_id
        elevator = config.building.get_elevator(response.elevator_id)
        assert elevator.serves(request.src) and elevator.serves(request.dst), request.request_id


def test_unknown_csv_header_fails_loudly(tmp_path):
    path = tmp_path / "other.csv"
    path.write_text("id,time,from,to\n", encoding="utf-8")
    with pytest.raises(ValueError, match="unknown CSV header"):
        kind_of(path)
