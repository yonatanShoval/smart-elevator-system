"""Command line of the GUI.

    python -m src.gui --mode race   --config config/example.config.json --requests data/requests.csv
    python -m src.gui --mode single --allocator etd --config ... --requests ...
    python -m src.gui --mode single --allocator remote --host 172.20.10.2 --demo   (ETD on the ESP32)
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
from src.models.io import load_config, load_config_data, read_output_csv, read_requests_csv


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
    parser.add_argument("--allocator", choices=C.ALGORITHM_ORDER + (C.REMOTE,), default="etd",
                        help="single mode: allocation method; remote: ETD on the ESP32 (or the "
                             "fake ESP) over TCP, needs --host (default: %(default)s)")
    parser.add_argument("--host", help="with --allocator remote: the IP the ESP printed "
                                       "(127.0.0.1 for the fake ESP)")
    parser.add_argument("--port", type=int, default=5050,
                        help="with --allocator remote: TCP port (default: %(default)s)")
    parser.add_argument("--timeout", type=float, default=5.0,
                        help="with --allocator remote: seconds to wait for the connection and for "
                             "each Response (default: %(default)s)")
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
    if args.mode == "single" and args.allocator == C.REMOTE:
        return [run_remote(args, config, requests, parking)], None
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


def run_remote(args, config, requests, parking):
    """The single-mode view with ETD on the ESP32: the same RemoteAllocator as the simulator CLI.

    The whole run is simulated (every decision made by the board) before the window opens;
    the window then animates those decisions.
    """
    from src.comm.remote_allocator import RemoteAllocator
    from src.comm.transport import WifiTransport
    from src.gui.view import run_live
    from src.simulator.__main__ import round_trip_line

    transport = WifiTransport(args.host, args.port, args.timeout)
    try:
        allocator = RemoteAllocator(transport, load_config_data(args.config), args.timeout)
        print("Simulating with the allocator on {} ...".format(transport.address))
        view = run_live(config, requests, C.REMOTE, parking, allocator)
    finally:
        transport.close()
    print(round_trip_line(allocator.round_trip_times_s, transport.address))
    return view


def main(argv=None):
    parser = build_parser()
    args = apply_defaults(parser, parser.parse_args(argv))
    if args.allocator == C.REMOTE:
        if args.mode != "single":
            parser.error("--allocator remote is for --mode single")
        if not args.host:
            parser.error("--allocator remote needs --host (the IP the ESP printed, "
                         "or 127.0.0.1 for the fake ESP)")
        if not args.timeout > 0:
            parser.error("--timeout must be positive")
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
