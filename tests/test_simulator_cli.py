"""Tests for the command line: python -m src.simulator run | compare | metrics."""

import pytest

from src.models.io import read_output_csv, read_requests_csv
from src.simulator.__main__ import ALLOCATORS, average, main, wins
from tests.test_external_fixtures import EXTERNAL
from tests.test_simulator import DATA, EXAMPLE


@pytest.mark.slow
def test_run_writes_a_valid_output_and_prints_the_metrics(tmp_path, capsys):
    out = tmp_path / "output.csv"
    assert main(["run", "--config", str(EXAMPLE), "--requests", str(DATA / "requests.csv"),
                 "--allocator", "scan", "--out", str(out)]) == 0
    requests = read_requests_csv(DATA / "requests.csv")
    assert len(read_output_csv(out)) == 3 * len(requests)
    printed = capsys.readouterr().out
    assert "| scan | {} |".format(len(requests)) in printed
    assert "Alloc max ms" in printed


@pytest.mark.slow
def test_compare_one_file_runs_every_allocator(tmp_path, capsys):
    assert main(["compare", "--config", str(EXAMPLE), "--requests", str(DATA / "requests.csv"),
                 "--out-dir", str(tmp_path)]) == 0
    for name in ALLOCATORS:
        assert read_output_csv(tmp_path / "output_{}.csv".format(name))
    text = (tmp_path / "comparison.md").read_text(encoding="utf-8")
    assert text in capsys.readouterr().out
    assert [line.split(" | ")[0] for line in text.splitlines() if line.startswith("| ")][1:] == \
        ["| etd", "| fcfs", "| scan"]
    assert "Wins" not in text


@pytest.mark.slow
def test_compare_over_seeds_generates_a_file_per_seed_and_counts_wins(tmp_path):
    assert main(["compare", "--config", str(EXAMPLE), "--seeds", "2", "--duration", "120",
                 "--profile", "up_peak", "--out-dir", str(tmp_path)]) == 0
    for seed in (42, 43):  # from the configuration's seed up
        requests = read_requests_csv(tmp_path / "requests_seed{}.csv".format(seed))
        for name in ALLOCATORS:
            rows = read_output_csv(tmp_path / "output_{}_seed{}.csv".format(name, seed))
            assert {r.request_id for r in rows if r.event == "DROPOFF"} == \
                {r.request_id for r in requests}
    assert (tmp_path / "requests_seed42.csv").read_text() != \
        (tmp_path / "requests_seed43.csv").read_text()
    text = (tmp_path / "comparison.md").read_text(encoding="utf-8")
    assert "Seeds 42..43 (2 runs), profile up_peak" in text
    win_cells = [int(line.rstrip(" |").rsplit("| ", 1)[1])
                 for line in text.splitlines() if line.startswith("| ") and "Allocator" not in line]
    assert len(win_cells) == 3 and sum(win_cells) >= 2  # at least one winner per seed


@pytest.mark.slow
def test_same_seeds_give_the_same_files(tmp_path):
    for folder in ("a", "b"):
        assert main(["compare", "--config", str(EXAMPLE), "--seeds", "1", "--duration", "120",
                     "--out-dir", str(tmp_path / folder)]) == 0
    for name in ["requests_seed42.csv"] + ["output_{}_seed42.csv".format(n) for n in ALLOCATORS]:
        assert (tmp_path / "a" / name).read_bytes() == (tmp_path / "b" / name).read_bytes()


def metrics_with_total_mean(mean, wait=1.0):
    return {"passengers": 2, "full_car_events": 0,
            "waiting_s": {"mean": wait, "p95": wait, "max": wait},
            "travel_s": {"mean": 1.0}, "total_s": {"mean": mean, "p95": mean, "max": mean},
            "objective_j_s": 2 * (mean or 0), "allocation_ms": None}


def test_wins_count_ties_for_each_and_skip_empty_runs():
    runs = [
        {"etd": metrics_with_total_mean(10.0), "scan": metrics_with_total_mean(12.0)},
        {"etd": metrics_with_total_mean(10.0), "scan": metrics_with_total_mean(10.0)},
        {"etd": metrics_with_total_mean(None), "scan": metrics_with_total_mean(None)},
    ]
    assert wins(runs) == {"etd": 2, "scan": 1}


def test_average_is_the_mean_over_runs_and_skips_missing_values():
    runs = [{"etd": metrics_with_total_mean(10.0, wait=2.0)},
            {"etd": metrics_with_total_mean(20.0, wait=4.0)},
            {"etd": metrics_with_total_mean(None, wait=None)}]
    averaged = average(runs)["etd"]
    assert averaged["total_s"]["mean"] == 15.0
    assert averaged["waiting_s"]["mean"] == 3.0
    assert averaged["allocation_ms"]["mean"] is None


def test_metrics_of_an_external_output_file(capsys):
    path = EXTERNAL / "aviya_cohen" / "results" / "example-small.output.csv"
    assert main(["metrics", str(path)]) == 0
    assert "| example-small.output.csv |" in capsys.readouterr().out


def test_seeds_and_requests_together_are_rejected(capsys):
    with pytest.raises(SystemExit) as exit_info:
        main(["compare", "--seeds", "2", "--requests", str(DATA / "requests.csv")])
    assert exit_info.value.code == 2
    assert "either --requests or --seeds" in capsys.readouterr().err


def test_zero_seeds_are_rejected(capsys):
    with pytest.raises(SystemExit):
        main(["compare", "--seeds", "0"])
    assert "--seeds must be at least 1" in capsys.readouterr().err


@pytest.mark.slow
def test_run_on_a_header_only_file_writes_a_header_only_output(tmp_path, capsys):
    requests = tmp_path / "empty.csv"
    requests.write_text("request_id,time_s,src,dst\n", encoding="utf-8")
    out = tmp_path / "output.csv"
    assert main(["run", "--config", str(EXAMPLE), "--requests", str(requests), "--out", str(out)]) == 0
    assert out.read_text(encoding="utf-8") == "request_id,time_s,src,dst,elevator_id,event,floor\n"
    assert read_output_csv(out) == []
    assert "| etd | 0 |" in capsys.readouterr().out


def test_errors_fail_with_a_clear_message(tmp_path, capsys):
    assert main(["run", "--requests", str(tmp_path / "missing.csv"),
                 "--out", str(tmp_path / "o.csv")]) == 1
    assert "error:" in capsys.readouterr().err
    bad = tmp_path / "bad.csv"
    bad.write_text("request_id,time_s,src,dst\nR1,0.0,99,1\n", encoding="utf-8")
    assert main(["run", "--requests", str(bad), "--out", str(tmp_path / "o.csv")]) == 1
    assert "no elevator serves both floor 99 and floor 1" in capsys.readouterr().err
