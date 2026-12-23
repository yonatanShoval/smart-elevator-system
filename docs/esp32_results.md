# Task 11 – Results on a Real ESP32

The ETD allocator ran on an ESP32-S3 board under MicroPython, with the unchanged `src/models` and `src/algorithm` code.
The PC simulator connected to it over WiFi (TCP) through `RemoteAllocator`.
Measured on 2026-12-22. Design: `docs/low_level_design.md` §4–§5. Test plan: `docs/testing_strategy.md` §6.

## 1. Summary

| Question | Answer |
|---|---|
| Does the board give the same decisions as the PC? | Yes. 100% equal `ASSIGN` rows on all 4 files (227 requests); every `output.csv` byte-identical to the local ETD run |
| Did the 32-bit float of the board change any decision? | No, in these runs. It is still a known difference (§6) |
| How long does one allocation take on the board? | Normal load: mean 76–115 ms, max 0.37 s. Heavy load: mean 1.37 s, max 4.26 s |
| Board against PC | About 185–210 times slower on normal load (mean); see §5 |
| What does the network add? | About 20–35 ms per request (mean round trip minus mean board time) |
| Memory | 26,640 bytes for the code and the allocator, of a 2,062,848-byte heap |

## 2. Setup

| Part | Value |
|---|---|
| Board | Waveshare ESP32-S3-Zero: ESP32-S3 (QFN56) revision v0.2, dual core 240 MHz |
| Memory | 4 MB embedded flash (quad), 2 MB embedded PSRAM |
| USB | Native USB (USB-Serial/JTAG), no USB-UART chip. `COM3` in bootloader mode, `COM4` when MicroPython runs |
| Firmware | MicroPython v1.29.0, `ESP32_GENERIC_S3`, standard variant (`ESP32_GENERIC_S3-20260824-v1.29.0.bin`), written at address `0` |
| Filesystem | 2 MB (`vfs` partition from `0x200000` to `0x400000`), created by the firmware at first boot |
| Float | 32-bit (`1.0 + 1e-10 == 1.0` on the board) |
| Network | iPhone Personal Hotspot with "Maximize Compatibility" (2.4 GHz). Board `172.20.10.2`, the PC on the same hotspot. The campus network (5 GHz, login page) was not used |
| PC | Windows 10, Python 3.14, the same machine as all other measurements |
| Files on the board | Copied with `esp32/deploy.py`; `secrets.py` deleted after the tests and the flash erased |

The flash check after writing the firmware:

```
(name='micropython', version=(1, 29, 0, ''), _machine='Generic ESP32S3 module with ESP32-S3', _build='ESP32_GENERIC_S3')
4194304
(0, 0, 65536, 2031616, 'factory', False)
(1, 2, 36864, 24576, 'nvs', False)
(1, 1, 61440, 4096, 'phy_init', False)
(1, 129, 2097152, 2097152, 'vfs', False)
(4096, 4096, 512, 509, 509, 0, 0, 0, 0, 255)
['boot.py']
2061520
False
```

## 3. Photos

The board (bottom left, on the USB cable) and the GUI in single mode with `--allocator remote`
on the demo building: the panel is titled "ETD on ESP32".

![The board next to the laptop, GUI "ETD on ESP32" on the demo building](images/esp32_board_gui.jpg)

The board in hand, and the terminal: `mpremote` connected to MicroPython on `COM4`, and the server,
started by `main.py` at boot, waiting for the PC.

![The board in hand, terminal with the WAITING lines](images/esp32_board_terminal.jpg)

The photos were cropped, their metadata removed (EXIF, GPS, device), converted to sRGB and resized to 1200 px wide.
An e-mail address visible on the taskbar was covered.

## 4. Results

### 4.1 Agreement with the PC

| Requests file | Configuration | Parking | Requests | Equal `ASSIGN` rows | `output.csv` |
|---|---|---|---|---|---|
| `data/requests.csv` | `config/example.config.json` | off | 58 | 58 of 58 (100%) | Byte-identical (`Get-FileHash`) |
| `data/requests_up_peak.csv` | `config/example.config.json` | on | 58 | 58 of 58 (100%) | – |
| `data/requests_down_peak.csv` | `config/example.config.json` | off | 58 | 58 of 58 (100%) | – |
| Stress (below) | Stress | off | 53 | 53 of 53 (100%) | Byte-identical |
| `data/requests_demo.csv` (GUI) | `config/demo.config.json` | off | 35 | Same metrics as local ETD | – |

The three `data/` files were run by `tests/test_hil.py::test_real_esp32` (3 passed). The stress file was compared with the
local ETD run on the PC. The metrics of the remote runs equal the local ones: for `data/requests.csv`, total mean 61.75 s and
`J` 3581.79 s; for stress, total mean 169.21 s and `J` 8968.19 s; for the demo, 35 of 35 delivered, wait mean 30.13 s,
total mean 44.20 s and `J` 1547.06 s.

Stress settings: the heavy load of `tests/test_simulator.py::test_heavy_random_load_completes_and_stays_in_step`.
The example building with 4 persons per car and boarding standard deviation 4 s, seed 3, `up_peak`, 12 arrivals
per minute for 300 s (twice the normal rate), 53 requests. The elevators are slow to empty, so the plans grow long.

### 4.2 Time per allocation

Board: around `ETDAllocator.allocate` only, with `time.ticks_us`. Round trip: on the PC, from sending the `Request`
to receiving the `Response`, with `time.perf_counter` (board time, JSON and WiFi both ways).

| Run | Board mean (ms) | Board p95 (ms) | Board max (ms) | Round trip mean (ms) | Round trip p95 (ms) | Round trip max (ms) | Round trip minus board, mean (ms) |
|---|---|---|---|---|---|---|---|
| `requests.csv`, command line | 115.398 | 240.270 | 374.102 | 138.260 | 259.993 | 393.726 | 22.9 |
| `requests.csv`, HIL test | 115.627 | 239.816 | 372.655 | 144.112 | 271.463 | 389.505 | 28.5 |
| `requests_up_peak.csv`, HIL test | 98.640 | 213.500 | 308.888 | 133.069 | 257.306 | 338.667 | 34.4 |
| `requests_down_peak.csv`, HIL test | 75.991 | 198.378 | 269.491 | 104.530 | 235.336 | 284.325 | 28.5 |
| Stress | 1367.510 | 4038.529 | 4256.782 | 1390.296 | 4063.858 | 4288.502 | 22.8 |
| Demo building, GUI | – | – | – | 147.664 | 317.074 | 554.613 | – |

The board time of the GUI run was not copied from the board's log; its round trip was.

### 4.3 Memory

`python esp32/deploy.py COM4 --check`: after `gc.collect()`, the heap in use before and after importing the firmware
and building `ETDAllocator` from `config/example.config.json` (2 elevators).

```
CHECK OK platform=micropython version=1.29.0 float=32-bit port=5050
MEMORY code_and_allocator=26640 bytes, free=2032464 bytes, heap=2062848 bytes
```

| Quantity | Bytes |
|---|---|
| Code and allocator (after import, with the example configuration) | 26,640 |
| Free after that | 2,032,464 |
| Heap (2 MB PSRAM) | 2,062,848 |

The plans held during a run, and the temporary lists of one allocation, come on top; they were not measured separately.
They fit easily in this heap: the stress run completed.

### 4.4 Deployment and start at boot

| Check | Result |
|---|---|
| `python esp32/deploy.py COM4` on the real board | Worked: files already there reported "Up to date", `main.py` copied, check passed |
| Start at boot | After RST, `main.py` joined the hotspot and started the server by itself: `WAITING for the PC on 172.20.10.2:5050` |
| Cleanup | `secrets.py` removed from the board (`ls` confirmed), then the whole flash erased (`Flash memory erased successfully in 2.2 seconds`). `esp32/secrets.py` was never committed (`git log --all -- esp32/secrets.py` is empty) |

### 4.5 Evidence: raw lines

Board log (`ALLOC SUMMARY`, in order):

```
ALLOC SUMMARY count=0                                                    (connection test, Test-NetConnection)
ALLOC SUMMARY count=58 mean_ms=115.398 p95_ms=240.270 max_ms=374.102     (requests.csv, command line)
ALLOC SUMMARY count=58 mean_ms=115.627 p95_ms=239.816 max_ms=372.655     (HIL requests.csv)
ALLOC SUMMARY count=58 mean_ms=98.640 p95_ms=213.500 max_ms=308.888      (HIL up_peak)
ALLOC SUMMARY count=58 mean_ms=75.991 p95_ms=198.378 max_ms=269.491      (HIL down_peak)
ALLOC SUMMARY count=53 mean_ms=1367.510 p95_ms=4038.529 max_ms=4256.782  (stress)
```

PC (`Round trip` lines and test output):

```
Round trip to 172.20.10.2:5050 (send Request -> receive Response, on the PC): count 58, mean 138.260 ms, p95 259.993 ms, max 393.726 ms
Round trip to 172.20.10.2:5050 (send Request -> receive Response, on the PC): count 53, mean 1390.296 ms, p95 4063.858 ms, max 4288.502 ms
Round trip to 172.20.10.2:5050 (send Request -> receive Response, on the PC): count 35, mean 147.664 ms, p95 317.074 ms, max 554.613 ms
requests.csv: 58 of 58 ASSIGN rows equal to the PC (100.0%)
requests_up_peak.csv: 58 of 58 ASSIGN rows equal to the PC (100.0%)
requests_down_peak.csv: 58 of 58 ASSIGN rows equal to the PC (100.0%)
3 passed, 5 deselected in 23.93s
```

The comparison of the stress run with the PC (run on the PC afterwards on the two `output.csv` files):

```
ASSIGN equal: 53 of 53
all rows equal: True
```

## 5. PC against board

The same ETD code, local on the PC (`python -m src.simulator run --allocator etd`, mean and max of `allocate`):

| File | PC mean (ms) | Board mean (ms) | Board / PC, mean | PC max (ms) | Board max (ms) |
|---|---|---|---|---|---|
| `requests.csv` | 0.593 | 115.398 | 195 | 2.538 | 374.102 |
| `requests_up_peak.csv` | 0.471 | 98.640 | 209 | 1.354 | 308.888 |
| `requests_down_peak.csv` | 0.410 | 75.991 | 185 | 1.402 | 269.491 |
| Stress | 12.731 | 1367.510 | 107 | 88.362 | 4256.782 |

The board is about 200 times slower than the PC on normal load. The PC times are wall-clock times of one run each and
vary between runs (the stress maximum on the PC was 44 ms in an earlier run and 88 ms here), so the ratio of the
stress run is less exact. Likely reasons for the gap (not measured separately): MicroPython interprets bytecode
with no JIT on a 240 MHz core, and floats and lists are heap objects in PSRAM, which is slower than the internal RAM.

The network adds about 20–35 ms per request (WiFi through the phone both ways, and JSON on both sides),
small next to the board's own time.

## 6. 32-bit float

The usual MicroPython firmware for the ESP32 has 32-bit floats; the PC has 64-bit (`docs/low_level_design.md` §5.3).
ETD compares the marginal costs of the elevators in seconds, so in a near-tie the board could choose another elevator.
In all 227 requests the board chose exactly as the PC. The likely reason: the costs of the candidate elevators usually
differ by much more than the rounding of a 32-bit float (about 7 significant digits), so they are ordered the same way.
This is a measured result on these files, not a proof; a near-tie can still go the other way on other files.
The hardware test keeps reporting the share (`tests/test_hil.py::test_real_esp32`).

## 7. Heavy load: the honest result

On normal load (6 arrivals per minute), the board decides within 0.4 s at most. That is fast enough:
a passenger waits tens of seconds for the car anyway.

Under stress, the board took 1.37 s on average and 4.26 s at worst for one decision.
That is above 1 s, so for a real building at this load it is too slow. The passenger would see the answer
on the destination panel seconds after the call.

Why: the cost of ETD grows with the number of planned stops. For each eligible elevator, best insertion tries
every pair of positions for the pickup and the drop-off in the plan (`O(n^2)` pairs for `n` planned stops)
and checks each candidate along the plan (`O(n)`), so one request costs `O(E * n^3)` (`docs/allocation_method.md`).
Under stress the cars empty slowly, so `n` grows, and the time grows faster than the load. On the PC the same
growth is there (12.7 ms mean against 0.6 ms on normal load), only 100 to 200 times smaller.

The estimate in `docs/allocation_method.md` ("at most about 64,000 simple operations per request, which runs in
real time on the ESP32", for `n <= 20`) holds for normal load; this stress load goes beyond it.

Possible optimizations (future work; the allocator was not changed in Task 11):

| Optimization | Idea | Expected effect |
|---|---|---|
| Precompiled bytecode | Compile the `.py` files to `.mpy` with `mpy-cross` before copying | Faster import and less RAM at import; small effect on the allocation itself |
| `@micropython.native` or `@micropython.viper` on the inner loops | MicroPython compiles these functions to machine code | Often several times faster on numeric loops; needs a board-only copy of the hot functions, so the shared code stays plain Python |
| Prune the pairs | Skip drop-off positions before the pickup's earliest feasible position, and stop a candidate as soon as it exceeds the best cost so far (branch and bound) | Fewer of the `O(n^2)` candidates evaluated |
| Incremental times | Keep the arrival time at each stop and update only the stops after the insertion point | Removes most of the `O(n)` factor per candidate |
| Limit the search | Cap the positions tried per elevator under heavy load, falling back to appending | Bounded time per request, slightly worse plans |
| Integer time | Milliseconds as integers instead of float seconds | Avoids float objects on the heap; also removes the 32-bit float difference |
