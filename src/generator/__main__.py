"""Command line: generate a requests.csv file.

Example:
    python -m src.generator --duration 600 --rate 6 --profile up_peak --out data/requests.csv
"""

import argparse
import sys
from pathlib import Path

from src.generator.request_generator import PROFILES, RequestGenerator
from src.models.config import ConfigError
from src.models.io import load_config


def build_parser():
    parser = argparse.ArgumentParser(
        prog="python -m src.generator",
        description="Generate passenger requests (requests.csv) for a building configuration.",
    )
    parser.add_argument("--config", default="config/example.config.json",
                        help="configuration file (default: %(default)s)")
    parser.add_argument("--duration", type=float, default=600,
                        help="length of the run in seconds (default: %(default)s)")
    parser.add_argument("--rate", type=float, default=6,
                        help="average arrivals per minute (default: %(default)s)")
    parser.add_argument("--profile", choices=PROFILES, default="normal",
                        help="trip mix for the whole run (default: %(default)s)")
    parser.add_argument("--out", default="data/requests.csv",
                        help="output file, overwritten if it exists (default: %(default)s)")
    return parser


def main(argv=None):
    """Run the command. Returns the exit code: 0 on success, 1 on an error."""
    args = build_parser().parse_args(argv)
    try:
        config = load_config(args.config)
        generator = RequestGenerator(config)
        requests = generator.generate(args.duration, args.rate, args.profile)
        Path(args.out).parent.mkdir(parents=True, exist_ok=True)
        generator.save(args.out, requests)
    except (ConfigError, ValueError, OSError) as error:
        print("error: {}".format(error), file=sys.stderr)
        return 1
    print("Wrote {} requests to {} (seed {}, profile {})".format(
        len(requests), args.out, config.seed, args.profile))
    return 0


if __name__ == "__main__":
    sys.exit(main())
