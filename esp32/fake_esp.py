"""The fake ESP: the board's server code (server.py, unchanged) under CPython on the PC.

It replaces the board in the full pipeline when there is no hardware:

    python esp32/fake_esp.py
    python -m src.simulator run --allocator remote --host 127.0.0.1 --port 5050

Only the WiFi step of the board is skipped (main.py); it listens on 127.0.0.1.
PC only: this file is not copied to the board.
"""

import argparse
import os
import sys

HERE = os.path.dirname(os.path.abspath(__file__))
ROOT = os.path.dirname(HERE)
# The board's layout: the firmware files next to src/. HERE goes last, so a local
# secrets.py cannot hide the standard library's secrets module.
sys.path[:] = [p for p in sys.path if os.path.abspath(p or ".") != HERE] + [ROOT, HERE]

from server import DEFAULT_PORT, AllocatorServer  # noqa: E402


def main(argv=None):
    parser = argparse.ArgumentParser(prog="python esp32/fake_esp.py",
                                     description="Run the ESP32 allocator server on the PC.")
    parser.add_argument("--host", default="127.0.0.1", help="address to listen on (default: %(default)s)")
    parser.add_argument("--port", type=int, default=DEFAULT_PORT,
                        help="TCP port; 0 picks a free one (default: %(default)s)")
    parser.add_argument("--once", action="store_true", help="stop after one client")
    parser.add_argument("--verbose", action="store_true", help="log every allocation")
    args = parser.parse_args(argv)
    server = AllocatorServer(host=args.host, port=args.port, verbose=args.verbose)
    try:
        server.serve_forever(max_clients=1 if args.once else None)
    except KeyboardInterrupt:
        print("STOPPED")
    except OSError as error:
        print("error: cannot listen on {}:{}: {}".format(args.host, args.port, error), file=sys.stderr)
        return 1
    return 0


if __name__ == "__main__":
    sys.exit(main())
