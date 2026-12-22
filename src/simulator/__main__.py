"""Command line: run the simulation, compare allocators, or analyse an output.csv.

Examples:
    python -m src.simulator run --allocator etd --requests data/requests.csv --out data/output_etd.csv
    python -m src.simulator compare --requests data/requests_up_peak.csv
    python -m src.simulator compare --seeds 5 --profile up_peak
    python -m src.simulator metrics data/output_etd.csv
"""

import argparse
import sys
from pathlib import Path

from src.algorithm.baselines import FCFSAllocator, ScanAllocator
from src.algorithm.etd import ETDAllocator
from src.generator.request_generator import PROFILES, RequestGenerator
from src.models.config import ConfigError, SimulationConfig
from src.models.io import load_config, read_output_csv, read_requests_csv, write_output_csv
from src.simulator.metrics import Metrics
from src.simulator.simulator import Simulator

ALLOCATORS = {"etd": ETDAllocator, "fcfs": FCFSAllocator, "scan": ScanAllocator}

# Wins: the allocator with the lowest mean total time; within this margin it is a tie.
TIE_S = 1e-9

# (header, metric path, unit): unit "s" prints 2 decimals, "ms" 3, "n" an integer or a mean.
COLUMNS = (
    ("Passengers", ("passengers",), "n"),
    ("Full car", ("full_car_events",), "n"),
    ("Wait mean", ("waiting_s", "mean"), "s"),
    ("Wait p95", ("waiting_s", "p95"), "s"),
    ("Wait max", ("waiting_s", "max"), "s"),
    ("Travel mean", ("travel_s", "mean"), "s"),
    ("Total mean", ("total_s", "mean"), "s"),
    ("Total p95", ("total_s", "p95"), "s"),
    ("Total max", ("total_s", "max"), "s"),
    ("J", ("objective_j_s",), "s"),
    ("Alloc mean ms", ("allocation_ms", "mean"), "ms"),
    ("Alloc max ms", ("allocation_ms", "max"), "ms"),
)


def build_parser():
    parser = argparse.ArgumentParser(
        prog="python -m src.simulator",
        description="Simulate a building, compare allocators, or compute metrics of an output.csv.",
    )
    commands = parser.add_subparsers(dest="command", required=True)

    run = commands.add_parser("run", help="simulate one allocator on one requests file")
    _add_config(run)
    run.add_argument("--requests", default="data/requests.csv",
                     help="requests file (default: %(default)s)")
    run.add_argument("--allocator", choices=sorted(ALLOCATORS), default="etd",
                     help="allocation method (default: %(default)s)")
    run.add_argument("--out", default="data/output.csv",
                     help="output file, overwritten if it exists (default: %(default)s)")
    _add_parking(run)

    compare = commands.add_parser("compare", help="run every allocator on the same requests")
    _add_config(compare)
    compare.add_argument("--requests",
                         help="requests file (default: data/requests.csv; not with --seeds)")
    compare.add_argument("--seeds", type=int,
                         help="generate a requests file for each of this many seeds, "
                              "from the configuration's seed up, and average the results")
    compare.add_argument("--duration", type=float, default=600,
                         help="with --seeds: length of each run in seconds (default: %(default)s)")
    compare.add_argument("--rate", type=float, default=6,
                         help="with --seeds: average arrivals per minute (default: %(default)s)")
    compare.add_argument("--profile", choices=PROFILES, default="normal",
                         help="with --seeds: trip mix (default: %(default)s)")
    compare.add_argument("--out-dir", default="data/compare",
                         help="folder for the requests, outputs and comparison.md "
                              "(default: %(default)s)")
    _add_parking(compare)

    metrics = commands.add_parser("metrics", help="compute the metrics of an output.csv file")
    metrics.add_argument("output", help="an output.csv file (ours or another group's)")
    return parser


def _add_config(parser):
    parser.add_argument("--config", default="config/example.config.json",
                        help="configuration file (default: %(default)s)")


def _add_parking(parser):
    parser.add_argument("--parking", choices=("on", "off"), default="off",
                        help="idle elevators park at the lobby under up-peak traffic "
                             "(default: %(default)s)")


def main(argv=None):
    """Run the command. Returns the exit code: 0 on success, 1 on an error."""
    parser = build_parser()
    args = parser.parse_args(argv)
    if args.command == "compare":
        if args.seeds is not None and args.requests is not None:
            parser.error("use either --requests or --seeds, not both")
        if args.seeds is not None and args.seeds < 1:
            parser.error("--seeds must be at least 1")
    try:
        if args.command == "run":
            _run(args)
        elif args.command == "compare":
            _compare(args)
        else:
            _metrics(args)
    except (ConfigError, ValueError, RuntimeError, OSError) as error:
        print("error: {}".format(error), file=sys.stderr)
        return 1
    return 0


# ---- commands ----

def _run(args):
    config = load_config(args.config)
    requests = read_requests_csv(args.requests)
    metrics = simulate(config, requests, args.allocator, args.out, args.parking == "on")
    print("Wrote {} rows to {} ({}, {} requests, seed {}, parking {})".format(
        3 * metrics["passengers"] + metrics["full_car_events"], args.out,
        args.allocator, len(requests), config.seed, args.parking))
    print(table({args.allocator: metrics}))


def _compare(args):
    config = load_config(args.config)
    out_dir = Path(args.out_dir)
    out_dir.mkdir(parents=True, exist_ok=True)
    parking = args.parking == "on"
    if args.seeds is None:
        path = args.requests or "data/requests.csv"
        requests = read_requests_csv(path)
        results = {}
        for name in ALLOCATORS:
            results[name] = simulate(config, requests, name, out_dir / "output_{}.csv".format(name),
                                     parking)
        title = "Requests: {} ({} requests), seed {}, parking {}".format(
            path, len(requests), config.seed, args.parking)
        text = "{}\n\n{}\n".format(title, table(results))
    else:
        seeds = [config.seed + k for k in range(args.seeds)]
        runs = []
        for seed in seeds:
            seed_config = SimulationConfig(seed, config.building)
            path = out_dir / "requests_seed{}.csv".format(seed)
            generator = RequestGenerator(seed_config)
            generator.save(path, generator.generate(args.duration, args.rate, args.profile))
            requests = read_requests_csv(path)  # run exactly what the file holds
            runs.append(dict(
                (name, simulate(seed_config, requests, name,
                                out_dir / "output_{}_seed{}.csv".format(name, seed), parking))
                for name in ALLOCATORS))
        title = "Seeds {}..{} ({} runs), profile {}, {} s, {} arrivals per minute, parking {}".format(
            seeds[0], seeds[-1], len(seeds), args.profile, _number(args.duration),
            _number(args.rate), args.parking)
        text = "{}\nEvery value is the mean over the seeds.\n\n{}\n".format(
            title, table(average(runs), wins(runs)))
    (out_dir / "comparison.md").write_text(text, encoding="utf-8")
    print(text, end="")
    print("Files written to {}".format(out_dir))


def _metrics(args):
    rows = read_output_csv(args.output)
    print("{}: links between re-requests are unknown in a file; "
          "each request is counted on its own".format(args.output))
    print(table({Path(args.output).name: Metrics.compute(rows)}))


# ---- helpers ----

def simulate(config, requests, allocator_name, out_path, parking=False):
    """Run one allocator, write its output.csv, and return its metrics."""
    sim = Simulator(config, requests, ALLOCATORS[allocator_name](config), parking)
    rows = sim.run()
    write_output_csv(out_path, rows)
    return Metrics.compute(rows, sim.reissued, sim.allocation_times_s)


def value(metrics, path):
    for key in path:
        if metrics is None:
            return None
        metrics = metrics[key]
    return metrics


def average(runs):
    """{allocator: metrics} with every column averaged over the runs (None values skipped)."""
    result = {}
    for name in runs[0]:
        averaged = {}
        for _, path, _ in COLUMNS:
            values = [value(run[name], path) for run in runs]
            values = [v for v in values if v is not None]
            _set(averaged, path, sum(values) / len(values) if values else None)
        result[name] = averaged
    return result


def wins(runs):
    """{allocator: number of runs where its mean total time was the lowest}; ties count for each."""
    counts = dict((name, 0) for name in runs[0])
    for run in runs:
        means = dict((name, value(m, ("total_s", "mean"))) for name, m in run.items())
        known = [v for v in means.values() if v is not None]
        if not known:
            continue
        best = min(known)
        for name, mean in means.items():
            if mean is not None and mean <= best + TIE_S:
                counts[name] += 1
    return counts


def _set(target, path, number):
    for key in path[:-1]:
        target = target.setdefault(key, {})
    target[path[-1]] = number


def table(results, win_counts=None):
    """A Markdown table: one row per allocator (or file), one column per metric."""
    headers = ["Allocator"] + [header for header, _, _ in COLUMNS]
    if win_counts is not None:
        headers.append("Wins")
    lines = ["| " + " | ".join(headers) + " |", "|" + "---|" * len(headers)]
    for name, metrics in results.items():
        cells = [name] + [_format(value(metrics, path), unit) for _, path, unit in COLUMNS]
        if win_counts is not None:
            cells.append(str(win_counts[name]))
        lines.append("| " + " | ".join(cells) + " |")
    return "\n".join(lines)


def _format(number, unit):
    if number is None:
        return "-"
    if unit == "ms":
        return "{:.3f}".format(number)
    if unit == "n":
        return _number(number)
    return "{:.2f}".format(number)


def _number(number):
    """An integer without decimals; anything else with one."""
    return str(int(number)) if number == int(number) else "{:.1f}".format(number)


if __name__ == "__main__":
    sys.exit(main())
