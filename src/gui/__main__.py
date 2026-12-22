"""Command line of the GUI.

    python -m src.gui --mode race   --config config/example.config.json --requests data/requests.csv
    python -m src.gui --mode single --allocator etd --config ... --requests ...
    python -m src.gui --mode replay --config ... --requests ... --output path/to/output.csv
    python -m src.gui --mode race --demo      (small demo building, visualization only)
    python -m src.gui --mode race --requests data/requests_up_peak.csv --parking on

race    -- ETD, SCAN and FCFS side by side: same config, requests and seed, one clock
single  -- one allocator, bigger view
replay  -- any contract-valid config, requests.csv and output.csv (also another group's)
"""

import argparse
import sys
from pathlib import Path

from src.gui import constants as C
from src.models.config import ConfigError
from src.models.io import load_config, read_output_csv, read_requests_csv


def build_parser():
    parser = argparse.ArgumentParser(prog="python -m src.gui",
                                     description="Animated view of the elevator simulation.")
    parser.add_argument("--mode", choices=("race", "single", "replay"), default="race",
                        help="what to show (default: %(default)s)")
    parser.add_argument("--config", help="configuration file (default: config/example.config.json)")
    parser.add_argument("--requests", help="requests file (default: data/requests.csv)")
    parser.add_argument("--demo", action="store_true",
                        help="the small demo building, for visualization only: {} and {}".format(
                            C.DEMO_CONFIG, C.DEMO_REQUESTS))
    parser.add_argument("--allocator", choices=C.ALGORITHM_ORDER, default="etd",
                        help="single mode: allocation method (default: %(default)s)")
    parser.add_argument("--output", help="replay mode: the output.csv to show")
    parser.add_argument("--parking", choices=("on", "off"), default="off",
                        help="race and single modes: idle elevators park at the lobby under "
                             "up-peak traffic (default: %(default)s)")
    parser.add_argument("--speed", type=float, choices=C.SPEEDS,
                        help="starting speed (default: {:g} with --demo, else {:g})".format(
                            C.DEMO_SPEED, C.DEFAULT_SPEED))
    parser.add_argument("--width", type=int, help="window width in pixels (default: fit the screen)")
    parser.add_argument("--height", type=int, help="window height in pixels (default: fit the screen)")
    return parser


def apply_defaults(parser, args):
    """Fill --config, --requests and --speed from --demo or the example building."""
    if args.demo and (args.config or args.requests):
        parser.error("--demo sets the configuration and requests; do not combine it with "
                     "--config or --requests")
    if args.demo:
        args.config, args.requests = C.DEMO_CONFIG, C.DEMO_REQUESTS
    args.config = args.config or "config/example.config.json"
    args.requests = args.requests or "data/requests.csv"
    if args.speed is None:
        args.speed = C.DEMO_SPEED if args.demo else C.DEFAULT_SPEED
    return args


def load_views(args):
    """The SimulationViews to show, and a warning for the top bar (or None)."""
    from src.gui.view import SimulationView, check_replay_inputs, run_live

    config = load_config(args.config)
    requests = read_requests_csv(args.requests)
    parking = args.parking == "on"
    if args.mode == "race":
        return [run_live(config, requests, name, parking) for name in C.ALGORITHM_ORDER], None
    if args.mode == "single":
        return [run_live(config, requests, args.allocator, parking)], None
    rows = read_output_csv(args.output)
    extra = check_replay_inputs(config, requests, rows)
    if extra:
        print("{}: {} requests not in {} (re-requests)".format(args.output, extra, args.requests))
    view = SimulationView(config.building, "replay")
    conflicts = view.replay(rows)
    warning = None
    if conflicts:
        warning = "replay: {} timing conflicts with config motion model".format(conflicts)
        print(warning)
    return [view], warning


def main(argv=None):
    parser = build_parser()
    args = apply_defaults(parser, parser.parse_args(argv))
    if args.mode == "replay" and not args.output:
        parser.error("--mode replay needs --output")
    if args.mode == "replay" and args.parking == "on":
        parser.error("--parking applies to race and single modes; replay shows an output.csv as is")
    try:
        import pygame  # noqa: F401
    except ImportError:
        print("error: the GUI needs pygame-ce: python -m pip install pygame-ce", file=sys.stderr)
        return 1
    try:
        views, warning = load_views(args)
    except (ConfigError, ValueError, RuntimeError, OSError) as error:
        print("error: {}".format(error), file=sys.stderr)
        return 1
    from src.gui.app import App

    App(views, args.mode, Path(args.config).name, warning, size=(args.width, args.height),
        speed=args.speed).run()
    return 0


if __name__ == "__main__":
    sys.exit(main())
