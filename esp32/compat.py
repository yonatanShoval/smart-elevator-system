"""The thin layer where MicroPython and CPython differ.

The rest of the firmware (server.py, timing.py, wifi.py) is the same code on the
ESP32 and in the fake ESP on the PC. Only this file asks which one it runs on.
"""

import sys
import time

PLATFORM = sys.implementation.name  # "micropython" on the board, "cpython" in the fake ESP
MICROPYTHON = PLATFORM == "micropython"

if MICROPYTHON:
    ticks_us = time.ticks_us
    ticks_diff = time.ticks_diff
else:
    def ticks_us():
        """Microseconds from an arbitrary start, like MicroPython's time.ticks_us."""
        return time.perf_counter_ns() // 1000

    def ticks_diff(end, start):
        """end - start in microseconds, like MicroPython's time.ticks_diff."""
        return end - start


# errno values MicroPython uses for a socket timeout: EAGAIN, ETIMEDOUT (lwIP and newlib).
_TIMEOUT_ERRNOS = (11, 110, 116)


def is_timeout(error):
    """True if an OSError from a socket with a timeout means only "nothing happened yet"."""
    if not MICROPYTHON:
        return isinstance(error, TimeoutError)
    return bool(error.args) and error.args[0] in _TIMEOUT_ERRNOS


def float_bits():
    """32 on the usual ESP32 firmware (single-precision float), 64 on a PC."""
    return 64 if 1.0 + 1e-10 != 1.0 else 32


def free_memory():
    """Free heap bytes on MicroPython; None on CPython."""
    if not MICROPYTHON:
        return None
    import gc
    gc.collect()
    return gc.mem_free()
