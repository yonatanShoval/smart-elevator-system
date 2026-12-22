# Requirements Traceability

Each task of the assignment, mapped to the files that prove it is done.
A row is updated at the end of every task. No task may be skipped; Task 11 (ESP32) included.

| Task | Requirement (short) | Evidence (files and tests) | Status |
|---|---|---|---|
| 1 | Construct a repo | `README.md`, `requirements.txt`, `.gitignore`, folder layout in `docs/high_level_design.md` §9 | Done |
| 2 | Define the optimization problem | `docs/problem_definition.md` | Done |
| 3 | High-level design (simulation and ESP32) | `docs/high_level_design.md` | Done |
| 4 | Low-level design: classes, public methods, parameters | `docs/low_level_design.md` | Done |
| 5 | Design the allocation method | `docs/allocation_method.md`; implemented in `src/algorithm/`; worked example reproduced in `tests/test_etd.py` | Done |
| 6 | Simulation parameters in JSON | `docs/CONTRACT.md`, `config/elevator-contract.schema.json`, `config/example.config.json`, `src/models/config.py`, `tests/test_config.py` | Done |
| 7 | Time-based request list (time, src, dst) and auto-generator | `docs/CONTRACT.md` §11, `src/generator/`, `src/models/io.py`, `data/requests*.csv`, `tests/test_generator.py`, `tests/test_generator_cli.py`, `tests/test_io.py` | Done |
| 8 | Complete simulation with a GUI, testing the allocation method | Allocator: `src/algorithm/`, `tests/test_etd.py`. Interoperability: `tests/fixtures/external/`, `tests/test_external_fixtures.py`. Simulator: `src/simulator/`, `tests/test_simulator.py`. Metrics: `src/simulator/metrics.py`, `tests/test_metrics.py`. Baselines FCFS and SCAN (LOOK): `src/algorithm/baselines.py`, `src/algorithm/routing.py`, `docs/allocation_method.md` §10, `tests/test_baselines.py`. Run and comparison command: `src/simulator/__main__.py`, `tests/test_simulator_cli.py`. GUI (race, single, replay of any group's output): `src/gui/`, `docs/low_level_design.md` §8, `tests/test_gui_model.py`, `tests/test_gui_render.py`, screenshots in `docs/images/`; demo building for visualization only: `config/demo.config.json`, `data/requests_demo.csv`. Idle parking at the lobby (step 8.7, a simulator policy, `--parking on`): `src/simulator/parking.py`, `docs/low_level_design.md` §7.8, `tests/test_parking.py` | Done |
| 9 | Testing strategy | `docs/testing_strategy.md`: test levels, how to run (normal and `--runslow`), edge-case table mapped to tests, regression tests, hardware-in-the-loop plan, what is not tested, measured coverage (97%, `pytest-cov`, report only). All tests in `tests/`; slow-test switch in `tests/conftest.py`. GUI bug fix (count at events of one instant): `src/gui/view_model.py`, `tests/test_gui_model.py`, `tests/test_gui_render.py` | Done |
| 10 | Output in the request-list format plus allocation, a line per stop | `docs/output_format.md` (requirement mapped to the format, real example, strict writing and lenient reading, interoperability, known limitation: a parking stop has no row). Format: `docs/CONTRACT.md` §12, `src/models/messages.py` (`OutputRow`), `src/models/io.py` (`write_output_csv`, `read_output_csv`, `check_output_rows`). Produced by the simulator: `python -m src.simulator run`. Tests on a real run of `data/requests.csv` with ETD, FCFS and SCAN, and a full-car run: `tests/test_output_format.py`; also `tests/test_io.py`, `tests/test_simulator.py`, `tests/test_simulator_cli.py`, `tests/test_external_fixtures.py`. Summary in `README.md` (Output format) | Done |
| 11 | Allocation method on an ESP32, connected to the PC simulator over BLE or WiFi | – | Pending – must not be skipped |
| 12 | Conclusions and short description of the results | – | Pending |
