# Testing Strategy (Task 9)

How the system is tested: the levels, what each level checks, where the tests are,
how to run them, which edge cases are covered, and what is deliberately not tested.

## 1. Principles

| Principle | How the tests apply it |
|---|---|
| Fail loudly | Invalid input must raise a clear error; tests check the error *and* its message (`pytest.raises(..., match=...)`). Nothing is silently fixed. |
| Contract first | Every file and message crossing a component boundary follows `docs/CONTRACT.md`. Readers are tested on files made by other groups, not only on ours (`tests/fixtures/external/`). |
| Reproducible | All randomness comes from `random.Random(config.seed)`. The same configuration and requests always give the same `output.csv`, so a failing test fails every time. |
| Known answers | Expected values come from documents written before the code: the worked example of `docs/allocation_method.md`, the contract examples (`docs/CONTRACT.md` §11–§13), and the motion formulas of the configuration. |
| Invariants on whole runs | Where no hand-computed answer exists (a 600 s run), the tests check properties that must always hold: everyone is delivered, the simulator's copy of each plan equals the allocator's model after every event, the GUI equals the simulator at every event. |
| A bug becomes a test | Every bug found gets a regression test that fails on the old code (§5). |

Test oracles used (the source of the expected answer):

| Oracle | Example |
|---|---|
| Hand-computed example | `tests/test_etd.py::test_worked_example_r1_goes_to_e1_with_contract_times` |
| Contract example | `tests/test_io.py::test_write_output_matches_contract_example` |
| Invariant | `tests/test_simulator.py::test_mirror_equals_the_allocator_model_after_every_event` |
| Same input, same output (metamorphic) | `tests/test_simulator.py::test_same_seed_gives_the_same_output`, `tests/test_generator.py::test_all_profiles_have_same_arrival_times` |
| Independent implementation | Other groups' `output.csv` files: `tests/test_external_fixtures.py`; the ESP32 against the PC (Mode B, §6) |

## 2. How to run

```powershell
python -m pytest tests -q                        # fast tests (about 10 s); full simulations skipped
python -m pytest tests -q --runslow              # everything (about 20 s); required before every commit
python -m pytest tests -q --runslow --durations=10   # also list the 10 slowest tests
python -m pytest tests/test_etd.py -q            # one file
```

A test that runs a full simulation (a whole requests file, external files, a CLI run or compare)
is marked `@pytest.mark.slow`. `tests/conftest.py` skips those tests unless `--runslow` is given.
GUI render tests need `pygame-ce` and are skipped without it (`pytest.importorskip`).
They run headless (`SDL_VIDEODRIVER=dummy`), so no window opens.

Coverage (optional, report only, §8):

```powershell
python -m pytest tests -q --runslow --cov=src --cov-report=term-missing
```

`pytest-cov` is not needed to run the tests: no option of the test configuration refers to it.

## 3. Test levels

| Level | What it checks | Where |
|---|---|---|
| Unit: models | Configuration rules and the motion model (`travel_time`, `motion_at`), message round trips and rejection of extra or missing keys, CSV and JSON reading and writing | `test_config.py`, `test_messages.py`, `test_io.py` |
| Unit: algorithm | ETD on the worked example, rules R1–R5, best insertion, tie-breaking, reports, fallback; FCFS and SCAN (LOOK) routing; MicroPython rules of `src/models` and `src/algorithm` (no `dataclasses`, no `abc`, allowed imports only) | `test_etd.py`, `test_baselines.py` |
| Unit: generator, metrics, parking | Generator reproducibility, mix and profiles; metrics, percentiles and full-car links; the parking window and choice | `test_generator.py`, `test_metrics.py`, `test_parking.py` |
| Integration | Simulator with allocator and routing policy: the event queue, assignment and boarding, full-car re-requests, rejected requests and responses, and the simulator's copy of each plan equal to the allocator's model after every event; the command lines (`python -m src.generator`, `python -m src.simulator`) | `test_simulator.py`, `test_generator_cli.py`, `test_simulator_cli.py`, `test_parking.py` |
| System (full simulation, `slow`) | A whole `data/requests*.csv` through ETD, FCFS and SCAN; heavy random load; same seed gives the same file; compare over seeds | Tests marked `slow` in the files above |
| Interoperability | Our readers accept every file in `tests/fixtures/external/`; our simulator serves every external request; external `output.csv` files give metrics and replay in the GUI | `test_external_fixtures.py` and the `external` tests in `test_simulator.py`, `test_baselines.py`, `test_metrics.py`, `test_simulator_cli.py`, `test_gui_model.py`, `test_gui_render.py` |
| Output format (Task 10) | `output.csv` is chronological, the rows of one stop are together (DROPOFF first), it round-trips, the reader rejects a wrong header or invalid rows, the simulator's output (with re-requests) is a valid file; on real runs of `data/requests.csv` with ETD, FCFS and SCAN, every request row reappears with its values, every request is assigned, picked up and dropped off on one elevator (or linked to a re-request), every stop matches a real door opening, and write-then-read keeps every row (`docs/output_format.md`) | `test_io.py` (`write_output`, `read_output` tests), `test_simulator.py::test_output_with_a_reissued_request_is_a_valid_output_csv`, `test_output_format.py` |
| GUI view model (pure, no pygame) | At every simulator event, car display floor and car count equal the simulator's snapshot; doors closed while moving; counterweight and pulley; keypad; final metrics; layout and zoom; replay of output files, conflicts and wrong files | `test_gui_model.py` |
| GUI headless render | Every mode renders and saves screenshots; keys, buttons, zoom, scroll, follow, resize; missing sprites fall back to vector people; extreme configurations; the window fits the screen | `test_gui_render.py` |
| Regression | One test per bug found (§5) | Marked by a comment in each test |
| Hardware in the loop (planned, Task 11) | The ESP32 gives the same assignments as the PC (§6) | A new test file in Task 11 |

Tests per file (`pytest --collect-only --runslow`, 2026-12-22; a parametrized test counts once per case):

| File | Tests | File | Tests |
|---|---|---|---|
| `test_baselines.py` | 32 | `test_io.py` | 48 |
| `test_config.py` | 22 | `test_messages.py` | 14 |
| `test_etd.py` | 47 | `test_metrics.py` | 30 |
| `test_external_fixtures.py` | 13 | `test_parking.py` | 35 |
| `test_generator.py` | 29 | `test_simulator.py` | 38 |
| `test_generator_cli.py` | 8 | `test_simulator_cli.py` | 11 |
| `test_gui_model.py` | 56 | `test_gui_render.py` | 19 |
| **Total** | **402**, of which 49 `slow` | | |

## 4. Edge cases

Each case from the Ex1 grading lessons, mapped to the tests that cover it (file `::` test).

| Edge case | Covered by |
|---|---|
| Empty file | `test_io.py::test_header_only_file_is_an_empty_request_list`; `test_io.py::test_read_rejects_invalid_file` (a 0-byte file: "wrong header"); `test_simulator.py::test_empty_request_list`; `test_metrics.py::test_empty_run`; `test_simulator_cli.py::test_run_on_a_header_only_file_writes_a_header_only_output`; `test_gui_model.py::test_empty_request_list_shows_an_idle_building`; `test_gui_render.py::test_empty_request_list_renders` |
| Single elevator | `test_etd.py::test_single_elevator`; `test_simulator.py::test_single_elevator`; `test_gui_model.py::test_extreme_configs_run_and_deliver[tiny]` |
| Negative floors | `test_etd.py::test_negative_floor`; `test_simulator.py::test_negative_floors`; `test_gui_model.py::small_requests` (R3 from floor −2, used by all view-model tests); `test_gui_model.py::test_extreme_configs_run_and_deliver[tall]` (floors −10 to 69) |
| Partial floor sets | `test_config.py::test_floors_from_range_and_from_list`; `test_config.py::test_eligible_elevators`; `test_etd.py::test_partial_floor_set`; `test_simulator.py::test_partial_floor_set_uses_only_elevators_that_serve_both_floors`; `test_generator.py::test_only_connected_floors_are_used`; `test_gui_model.py::test_e2_has_no_landing_door_in_its_express_zone`; `test_parking.py::test_an_elevator_that_does_not_serve_the_lobby_never_parks` |
| Equal times | `test_io.py::test_equal_times_are_ordered_by_id_as_string`; `test_io.py::test_equal_times_in_other_order_warn_and_keep_file_order`; `test_io.py::test_times_that_become_equal_after_rounding`; `test_etd.py::test_equal_request_times_share_one_stop`; `test_etd.py::test_equal_cost_goes_to_lower_id_whatever_the_order`; `test_baselines.py::test_equal_pickup_times_go_to_the_lower_id`; `test_simulator.py::test_event_queue_orders_by_time_and_keeps_insertion_order_for_ties`; `test_simulator.py::test_equal_times_share_one_stop`; `test_simulator.py::test_request_at_the_instant_the_doors_opened_boards_at_once`; `test_parking.py::test_a_call_at_the_instant_of_parking_opens_the_doors`; `test_gui_model.py::test_car_count_follows_the_simulator_at_each_event_of_one_instant`; `test_gui_render.py::test_step_shows_each_event_of_one_instant_with_the_simulators_count` |
| Very high load | `test_simulator.py::test_heavy_random_load_completes_and_stays_in_step` (slow); `test_baselines.py::test_scan_full_cars_under_heavy_load_count_from_the_original_request` (slow) |
| Full elevator | `test_etd.py::test_r5_capacity`; `test_etd.py::test_full_by_weight_gets_no_pickups`; `test_etd.py::test_full_flag_is_ignored_when_every_elevator_is_full`; `test_simulator.py::test_full_elevator_passenger_requests_again`; `test_simulator.py::test_output_with_a_reissued_request_is_a_valid_output_csv`; `test_simulator.py::test_endless_full_elevator_stops_the_run`; `test_simulator.py::test_reissued_id_that_already_exists_fails_loudly`; `test_metrics.py::test_full_elevator_counts_from_the_original_request`; `test_metrics.py::test_a_chain_of_re_requests_counts_once`; `test_gui_model.py::test_replay_shows_a_left_behind_request_until_its_stop_closes`; `test_parking.py::test_re_requests_are_not_counted_in_the_window` |
| External files | `test_external_fixtures.py` (every file: reader, configuration, output assigns every request once, our allocator serves every request, unknown header fails); `test_simulator.py::test_external_files_run_end_to_end`; `test_baselines.py::test_external_files_run_end_to_end_with_every_allocator`; `test_metrics.py::test_metrics_of_external_output_files`; `test_simulator_cli.py::test_metrics_of_an_external_output_file`; `test_gui_model.py::test_external_output_replays_to_the_end`; `test_gui_render.py::test_race_on_the_external_configuration` |
| Request no elevator can serve | `test_simulator.py::test_invalid_requests_are_rejected_before_the_run` (floors 3 and 15 served by different elevators; floor 99; nothing is simulated); `test_etd.py::test_no_eligible_elevator_fails_loudly`; `test_baselines.py::test_baselines_reject_requests_no_elevator_can_serve`; `test_simulator_cli.py::test_errors_fail_with_a_clear_message` |
| Invalid input | Configuration: `test_config.py::test_contract_rules_are_enforced`, `test_io.py::test_load_config_rejects_invalid_file`, `test_io.py::test_load_config_rejects_broken_json`. Requests file: `test_io.py::test_read_rejects_invalid_file`, `test_io.py::test_write_rejects_invalid_requests_without_creating_file`, `test_external_fixtures.py::test_unknown_csv_header_fails_loudly`. Output file: `test_io.py::test_read_output_rejects_wrong_header`, `test_io.py::test_read_output_rejects_invalid_file`, `test_io.py::test_write_output_rejects_invalid_rows_without_creating_file`. Messages: `test_messages.py::test_rejects_extra_key`, `test_messages.py::test_rejects_missing_key`. Allocator and simulator: `test_etd.py::test_src_equals_dst_fails_loudly`, `test_etd.py::test_report_from_unknown_elevator_fails_loudly`, `test_simulator.py::test_invalid_responses_fail_loudly`, `test_simulator.py::test_unknown_event_kind_fails_loudly`, `test_metrics.py::test_invalid_rows_fail_loudly`. Command lines: `test_generator.py::test_invalid_arguments`, `test_generator_cli.py::test_errors_are_reported_without_traceback`, `test_simulator_cli.py::test_errors_fail_with_a_clear_message`, `test_gui_render.py::test_cli_reports_a_bad_config_loudly`. Replay: `test_gui_model.py::test_replay_rejects_an_elevator_that_does_not_serve_the_floor`, `test_gui_model.py::test_replay_rejects_an_output_of_other_requests` |
| Extreme configurations in the GUI | `test_gui_model.py::test_extreme_configs_run_and_deliver` and `test_gui_render.py::test_extreme_configs_render_in_race_mode` (`tiny`: 2 floors, 1 elevator; `tall`: 80 floors with an express zone; `many_elevators`: 8 elevators, partial floor sets); `test_gui_model.py::test_layout_scrolls_below_the_minimum_floor_height`; `test_gui_model.py::test_many_elevators_keep_a_minimum_shaft_width_and_scroll_sideways`; `test_gui_render.py::test_window_fits_the_screen` |

## 5. Regression tests

| Bug | Found in | Tests |
|---|---|---|
| Request R108: the allocator's model got out of step with reality under stress, and no insertion was valid | Step 8.3, stress test | `test_etd.py::test_r108_model_out_of_step_with_reality_still_answers`, `test_etd.py::test_after_a_report_only_reports_remove_stops`, `test_etd.py::test_a_late_stop_cannot_end_before_now`, `test_etd.py::test_r5_counts_only_an_excess_the_new_passenger_creates`, `test_etd.py::test_fallback_appends_when_no_insertion_is_valid` |
| GUI car count one event off when a request arrives at the instant the doors open | Step 8.6, fixed in Task 9 | `test_gui_render.py::test_step_shows_each_event_of_one_instant_with_the_simulators_count`, `test_gui_model.py::test_car_count_follows_the_simulator_at_each_event_of_one_instant` |

The GUI bug: the simulator handles several events at one instant one after the other, each
with its own state (R2 arrives: nobody in the car; then the doors open: two passengers board).
The GUI frame was a function of time only, so at the first of these events it already showed
the state after the last one, and stepping jumped over the events of an instant.
The fix ties each output row to the event that wrote it, and the GUI clock to a cursor
`(t, step)` (`src/gui/view_model.py`, `docs/low_level_design.md` §8.3).
Both tests were run on the old code (commit `08afee9`) and fail there. The render test fails with `[2, 2, 2, 1, 1, 1, …] != [0, 2, 2, 2, 1, 1, …]`.
The view-model test fails with a `TypeError`, because the old `frame(t)` has no step.

## 6. Hardware in the loop (planned, Task 11)

`docs/high_level_design.md` §5.3: the same configuration and requests in Mode A (allocator on the PC)
and Mode B (`RemoteAllocator`, allocator on the ESP32) must give the same assignments.

| Test | Needs | Checks |
|---|---|---|
| Protocol with a fake transport | PC only | `RemoteAllocator` encodes `Request` and `ElevatorState` and decodes `Response` exactly as `docs/CONTRACT.md`; timeouts and malformed replies fail loudly |
| Mode A against Mode B | An ESP32 on BLE or WiFi | A short requests file and then `data/requests.csv`: every `ASSIGN` row equal; the rest of `output.csv` follows, because the simulator moves the elevators with its own copy of the plan |
| Round-trip time | An ESP32 | Measured and reported per allocation (mean, max); not a pass or fail condition |

The hardware tests will get their own marker and run only when a device is given on the command line,
so the normal run stays independent of hardware. The rule check of `src/models` and `src/algorithm` for
MicroPython already runs on the PC (`test_etd.py::test_micropython_rules`).

## 7. What is not tested, and why

| Not tested | Why |
|---|---|
| How the GUI looks (colors, sprites, proportions) | A matter of judgement; checked by eye and by the screenshots in `docs/images/`. The tests check what the drawing *means*: car count, floor, doors and passengers equal the simulator. |
| GUI frame rate | Depends on the machine. The render test only checks that frames are drawn (FPS > 0). |
| The window's main loop and `python -m src.gui` launching a window | Needs a real display and a person; the parts it calls (argument parsing, building the views, rendering, keys) are tested separately. This is most of the uncovered lines of `src/gui/__main__.py`. |
| Allocation time in milliseconds | Wall-clock time differs on every run; it is measured and reported, never compared. It never affects `output.csv`. |
| That ETD is optimal | ETD is a heuristic (`docs/allocation_method.md`). The tests check that it follows its rules and the worked example; its quality is measured against FCFS and SCAN (`python -m src.simulator compare`), not asserted. |
| The ESP32 and the radio link | Until Task 11 there is no hardware or firmware; §6 is the plan. |
| MicroPython itself on the PC | Only the rules are checked (imports, no `dataclasses` or `abc`). Running on MicroPython is part of the Task 11 hardware tests. |
| Defensive errors that cannot be reached through public use | A few internal consistency checks (for example "arrived at a floor that is not the next stop") guard against future bugs; the tests that would reach them would need to break the simulator's internals. |

## 8. Code coverage

Measured on 2026-12-22, with `pytest-cov` 7.1, on Windows, Python 3.14, `pygame-ce` installed:

```powershell
python -m pytest tests -q --runslow --cov=src --cov-report=term-missing
```

| Package | Statements | Missed | Coverage |
|---|---|---|---|
| `src/models` | 321 | 0 | 100% |
| `src/algorithm` | 384 | 6 | 98% |
| `src/simulator` | 572 | 12 | 98% |
| `src/generator` | 81 | 2 | 98% |
| `src/gui` | 1804 | 64 | 96% |
| **Total** | **3162** | **84** | **97%** |

This is statement coverage: a line counts as covered if any test ran it.
It is a report, not a gate (no failing threshold): a high number does not prove the tests check the right thing,
so the edge-case table (§4) and the invariants (§1) carry the weight. The uncovered lines are listed by
`--cov-report=term-missing`; most are the window launch (§7) and defensive errors.
