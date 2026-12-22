"""Tests for the command line in src/generator/__main__.py."""

import subprocess
import sys
from pathlib import Path

import pytest

from src.generator.__main__ import main
from src.models.io import read_requests_csv

ROOT = Path(__file__).parent.parent
EXAMPLE = str(ROOT / "config" / "example.config.json")


def run(tmp_path, *args):
    out = tmp_path / "requests.csv"
    code = main(["--config", EXAMPLE, "--out", str(out), *args])
    return code, out


def test_writes_valid_file_and_reports_count(tmp_path, capsys):
    code, out = run(tmp_path, "--duration", "600", "--rate", "6")
    assert code == 0
    count = len(read_requests_csv(out))
    assert capsys.readouterr().out.startswith("Wrote {} requests to ".format(count))


def test_same_arguments_give_identical_file(tmp_path):
    first = run(tmp_path / "a", "--profile", "up_peak")[1].read_bytes()
    second = run(tmp_path / "b", "--profile", "up_peak")[1].read_bytes()
    assert first == second


def test_profile_changes_trips(tmp_path):
    requests = read_requests_csv(run(tmp_path, "--profile", "down_peak", "--rate", "60")[1])
    to_lobby = sum(r.dst == 0 for r in requests)
    assert to_lobby / len(requests) > 0.7


def test_creates_missing_output_folder(tmp_path):
    code, out = run(tmp_path / "new" / "folder")
    assert code == 0 and out.exists()


@pytest.mark.parametrize("args, message", [
    (["--rate", "0"], "arrivals_per_minute"),
    (["--config", "missing.json"], "missing.json"),
])
def test_errors_are_reported_without_traceback(tmp_path, capsys, args, message):
    code, out = run(tmp_path, *args)
    assert code == 1
    assert message in capsys.readouterr().err
    assert not out.exists()


def test_unknown_profile_is_rejected(tmp_path):
    with pytest.raises(SystemExit):
        run(tmp_path, "--profile", "lunch")


def test_runs_as_module_with_defaults_from_project_root(tmp_path):
    # Only --out is given, so the default config path is used.
    out = tmp_path / "requests.csv"
    result = subprocess.run(
        [sys.executable, "-m", "src.generator", "--out", str(out)],
        cwd=ROOT, capture_output=True, text=True, timeout=60,
    )
    assert result.returncode == 0, result.stderr
    assert "Wrote" in result.stdout
    assert read_requests_csv(out)
