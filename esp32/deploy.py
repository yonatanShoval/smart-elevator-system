"""Copy the firmware and the shared code to a MicroPython board in one command. PC only.

    python esp32/deploy.py COM4              # copy everything; main.py starts the server at every boot
    python esp32/deploy.py COM4 --no-main    # copy everything but main.py (start it by hand)
    python esp32/deploy.py COM4 --check      # copy nothing: import the code on the board, report memory

It runs mpremote (python -m pip install mpremote). Copying is one mpremote session:
create the folders, copy the files (unchanged files are skipped), then the check:
import the firmware, build ETDAllocator from config/example.config.json, and print
the memory the code and the allocator take (gc.mem_alloc after gc.collect).

Not copied: src/models/io.py and everything else that is PC only. The secrets file
is copied but its content is never printed.
"""

import argparse
import importlib.util
import subprocess
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
SECRETS = ROOT / "esp32" / "secrets.py"
SECRETS_TEMPLATE = ROOT / "esp32" / "secrets.example.py"
EXAMPLE_CONFIG = ROOT / "config" / "example.config.json"

# (board folder, files). The board's layout: firmware in the root, shared code in src/.
FILES = (
    (":src/", ["src/__init__.py"]),
    (":src/models/", ["src/models/__init__.py", "src/models/config.py", "src/models/messages.py"]),
    (":src/algorithm/", ["src/algorithm/__init__.py", "src/algorithm/allocator.py",
                         "src/algorithm/elevator_model.py", "src/algorithm/routing.py",
                         "src/algorithm/etd.py"]),
    (":", ["esp32/compat.py", "esp32/server.py", "esp32/timing.py", "esp32/wifi.py", "esp32/secrets.py"]),
)
MAIN = ("esp32/main.py", ":main.py")

MAKE_FOLDERS = """import os
for folder in ('src', 'src/models', 'src/algorithm'):
    try:
        os.mkdir(folder)
    except OSError:
        pass  # already there
"""

CHECK = """import gc, json, sys
gc.collect()
before = gc.mem_alloc()
import compat, server
from src.models.config import SimulationConfig
from src.algorithm.etd import ETDAllocator
allocator = ETDAllocator(SimulationConfig.from_json(json.loads(CONFIG_JSON)))
gc.collect()
used = gc.mem_alloc() - before
print('CHECK OK platform={} version={} float={}-bit port={}'.format(
    sys.implementation.name, '.'.join(str(v) for v in sys.implementation.version[:3]),
    compat.float_bits(), server.DEFAULT_PORT))
print('MEMORY code_and_allocator={} bytes, free={} bytes, heap={} bytes'.format(
    used, gc.mem_free(), gc.mem_alloc() + gc.mem_free()))
"""


def check_code():
    """The check, with the example configuration inside it (the board reads no PC files)."""
    return CHECK.replace("CONFIG_JSON", repr(EXAMPLE_CONFIG.read_text(encoding="utf-8")))


def mpremote_args(port, main=True, copy=True):
    """The mpremote arguments: one session, commands joined with '+'."""
    args = ["connect", port]
    if copy:
        args += ["exec", MAKE_FOLDERS]
        for folder, files in FILES:
            args += ["+", "cp"] + files + [folder]
        if main:
            args += ["+", "cp", MAIN[0], MAIN[1]]
        args += ["+"]
    args += ["exec", check_code()]
    return args


def main(argv=None):
    parser = argparse.ArgumentParser(prog="python esp32/deploy.py",
                                     description="Copy the allocator firmware to a MicroPython board.")
    parser.add_argument("port", help="serial port of the board, for example COM4 (mpremote devs lists them)")
    parser.add_argument("--no-main", action="store_true",
                        help="do not copy main.py, so the server does not start at boot")
    parser.add_argument("--check", action="store_true",
                        help="copy nothing; only import the code on the board and report its memory")
    args = parser.parse_args(argv)

    if importlib.util.find_spec("mpremote") is None:
        print("error: mpremote is not installed: python -m pip install mpremote", file=sys.stderr)
        return 1
    if not args.check:
        if not SECRETS.exists():
            print("error: esp32/secrets.py is missing: copy esp32/secrets.example.py to "
                  "esp32/secrets.py and fill in the WiFi name and password", file=sys.stderr)
            return 1
        if SECRETS.read_bytes() == SECRETS_TEMPLATE.read_bytes():
            print("error: esp32/secrets.py is still the template: fill in the WiFi name and password",
                  file=sys.stderr)
            return 1
    result = subprocess.run([sys.executable, "-m", "mpremote"] + mpremote_args(
        args.port, main=not args.no_main, copy=not args.check), cwd=str(ROOT))
    if result.returncode != 0:
        print("error: mpremote failed (exit code {}). Is the board on {} and no other program "
              "(an open mpremote or serial monitor) using the port?".format(result.returncode, args.port),
              file=sys.stderr)
        return 1
    if not args.check:
        print("Done. Press RST on the board (or: python -m mpremote connect {} reset)".format(args.port)
              + ("; main.py starts the server." if not args.no_main else
                 "; start the server with: python -m mpremote connect {} run esp32/main.py".format(args.port)))
    return 0


if __name__ == "__main__":
    sys.exit(main())
