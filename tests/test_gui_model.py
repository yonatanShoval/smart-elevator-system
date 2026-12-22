"""The GUI's pure state (trace, view model, layout): no pygame, no window.

Checks that what the GUI would draw matches the simulator: car display floor
and passenger count at every event, doors closed while moving, counterweight
opposite to the car, no landing door where an elevator does not stop, and
replay of output files (ours and other groups').
"""

import subprocess
import sys
from pathlib import Path

import pytest

from src.gui.constants import WAIT_AMBER_S, WAIT_RED_S
from src.gui.layout import BuildingLayout, landing_doors
from src.gui.trace import build_replay_traces
from src.gui.view import SimulationView, check_replay_inputs, run_live
from src.gui.view_model import character_of
from src.models.io import load_config, read_output_csv, read_requests_csv
from src.models.messages import OutputRow, Request
from src.simulator.metrics import Metrics

ROOT = Path(__file__).resolve().parents[1]
CONFIG = ROOT / "config" / "example.config.json"
EXTERNAL = ROOT / "tests" / "fixtures" / "external"


@pytest.fixture(scope="module")
def config():
    return load_config(CONFIG)


def small_requests():
    """Both elevators, a basement trip, an express-zone trip and a shared stop."""
    return [
        Request("R1", 0.0, 0, 15),
        Request("R2", 1.0, 12, 0),
        Request("R3", 2.5, -2, 5),
        Request("R4", 3.0, 0, 15),
        Request("R5", 20.0, 18, 10),
        Request("R6", 21.0, 7, 0),
    ]


@pytest.fixture(scope="module", params=["etd", "scan", "fcfs"])
def small_view(request, config):
    return run_live(config, small_requests(), request.param)


def assert_matches_simulator(view):
    """At every event: display floor == snapshot floor, persons == snapshot persons.

    Each event is compared at its own step, so two events at one instant are
    compared separately.
    """
    model = view.model
    for j, (t, kind, _, snapshot) in enumerate(view.recorder.events):
        frame = model.frame(t, j)
        for elevator_id, (floor, persons) in snapshot.items():
            e = frame.elevators[elevator_id]
            assert e.display_floor == floor, (t, kind, elevator_id)
            assert e.persons == persons, (t, kind, elevator_id)


def samples(model, step=0.05):
    t = 0.0
    while t <= model.end_time:
        yield t
        t += step


# ---- import rule ----

def test_pure_modules_do_not_import_pygame():
    code = ("import sys; import src.gui, src.gui.constants, src.gui.trace, src.gui.view_model, "
            "src.gui.layout, src.gui.view; assert 'pygame' not in sys.modules, 'pygame imported'")
    result = subprocess.run([sys.executable, "-c", code], cwd=ROOT, capture_output=True, text=True)
    assert result.returncode == 0, result.stderr


# ---- live: the view model follows the simulator ----

def test_view_model_matches_simulator_events(small_view):
    assert_matches_simulator(small_view)


# ---- regression (Task 9): several events at one instant ----

def doors_open_instant_view():
    """(view, t): E1 opens its doors for R1 at t, and R2 arrives at that very instant.

    One elevator, idle at floor 0: R1 at t=0 opens the doors at t = door_open_s,
    and R2 is called from floor 0 exactly then. The simulator handles R2's
    arrival first (nobody inside yet), then the doors open (both board).
    """
    from tests.test_parking import one_elevator_config
    config = one_elevator_config()
    spec = config.building.elevators[0]
    t = spec.door_open_s
    requests = [Request("R1", 0.0, spec.initial_floor, 5), Request("R2", t, spec.initial_floor, 3)]
    return run_live(config, requests, "etd"), t


def test_car_count_follows_the_simulator_at_each_event_of_one_instant():
    # Bug found in step 8.6: the car count was a function of t only, so at the
    # REQUEST_ARRIVAL event it already showed the passengers of the DOORS_OPENED
    # event at the same instant, one event ahead of the simulator.
    view, t = doors_open_instant_view()
    at_t = [(j, e) for j, e in enumerate(view.recorder.events) if e[0] == t]
    assert [e[1] for _, e in at_t] == ["REQUEST_ARRIVAL", "DOORS_OPENED"]
    assert [e[3]["E1"][1] for _, e in at_t] == [0, 2]  # the simulator's persons
    model = view.model
    assert [model.frame(t, j).elevators["E1"].persons for j, _ in at_t] == [0, 2]
    assert len(model.frame(t, at_t[0][0]).waiting[0]) == 2  # both still on the landing
    opened = model.frame(t, at_t[1][0])                     # doors open: the first walks in,
    assert len(opened.waiting[0]) == 1 and len(opened.walkers) == 1  # the second waits its turn
    assert model.frame(t).elevators["E1"].persons == 2      # playing: after every event at t
    assert model.next_step(t, at_t[0][0]) == (t, at_t[1][0])
    assert_matches_simulator(view)


def test_without_watched_rows_an_instant_shows_its_last_event():
    from src.gui.view import SimulationView
    from src.simulator.simulator import Simulator
    from src.algorithm.etd import ETDAllocator
    from tests.test_parking import one_elevator_config
    config = one_elevator_config()
    spec = config.building.elevators[0]
    view = SimulationView(config.building, "etd")
    simulator = Simulator(config, [Request("R1", 0.0, 0, 5), Request("R2", spec.door_open_s, 0, 3)],
                          ETDAllocator(config))
    simulator.add_listener(view)
    view.finish(simulator.run(), simulator.reissued)
    assert view.model.frame(spec.door_open_s).elevators["E1"].persons == 2


def test_empty_request_list_shows_an_idle_building(config):
    view = run_live(config, [], "etd")
    model = view.model
    frame = model.frame(0.0)
    assert model.end_time == 0.0 and frame.finished
    assert frame.passengers == frame.delivered == 0 and frame.mean_wait is None
    assert not frame.waiting and not frame.walkers and not frame.keypads
    assert model.next_step(0.0) is None
    assert model.final_metrics()["passengers"] == 0


def test_every_passenger_is_delivered_at_the_end(small_view):
    model = small_view.model
    frame = model.frame(model.end_time)
    assert frame.delivered == frame.passengers == len(small_requests())
    assert frame.finished
    assert not frame.waiting and not any(e.riders for e in frame.elevators.values())


def test_doors_are_closed_while_the_car_moves(small_view):
    model = small_view.model
    moved = 0
    for t in samples(model):
        for e in model.frame(t).elevators.values():
            if e.moving:
                moved += 1
                assert e.openness == 0.0, (t, e.elevator_id)
    assert moved > 0


def test_doors_open_fully_when_the_simulator_opens_them(small_view):
    model = small_view.model
    for t, kind, elevator_id, _ in small_view.recorder.events:
        if kind == "DOORS_OPENED":
            assert model.frame(t).elevators[elevator_id].openness == 1.0


def test_counterweight_moves_opposite_to_the_car(small_view, config):
    model = small_view.model
    layout = BuildingLayout(config.building, (0, 0, 400, 700))
    ids = [spec.id for spec in config.building.elevators]
    checked = 0
    previous = model.frame(0.0)
    for t in samples(model, 0.25):
        frame = model.frame(t)
        for index, elevator_id in enumerate(ids):
            a, b = previous.elevators[elevator_id], frame.elevators[elevator_id]
            car_dy = layout.car_rect(index, b.position).y - layout.car_rect(index, a.position).y
            cw_dy = (layout.counterweight_rect(index, b.counterweight_fraction).y
                     - layout.counterweight_rect(index, a.counterweight_fraction).y)
            if abs(car_dy) > 1e-6:
                checked += 1
                assert car_dy * cw_dy < 0, (t, elevator_id)
            else:
                assert abs(cw_dy) < 1e-6
        previous = frame
    assert checked > 0


def test_pulley_turns_only_while_the_car_moves(small_view):
    model = small_view.model
    previous = model.frame(0.0)
    for t in samples(model, 0.5):
        frame = model.frame(t)
        for elevator_id, e in frame.elevators.items():
            turned = e.pulley_angle - previous.elevators[elevator_id].pulley_angle
            moved = e.position - previous.elevators[elevator_id].position
            assert (abs(turned) > 1e-9) == (abs(moved) > 1e-9)
        previous = frame


def test_keypad_shows_the_real_assignment(small_view):
    model = small_view.model
    for row in model.rows:
        if row.event == "ASSIGN":
            frame = model.frame(row.time_s)
            assert frame.keypads[row.floor] == (row.elevator_id, row.dst)


def test_final_metrics_are_the_simulator_metrics(config):
    view = run_live(config, small_requests(), "etd")
    expected = Metrics.compute(view.model.rows, {})
    assert view.model.final_metrics() == expected
    frame = view.model.frame(view.model.end_time)
    assert frame.mean_total == pytest.approx(expected["total_s"]["mean"])
    assert frame.mean_wait == pytest.approx(expected["waiting_s"]["mean"])


# ---- building drawn from the configuration ----

def test_e2_has_no_landing_door_in_its_express_zone(config):
    doors = landing_doors(config.building)
    for floor in range(1, 10):
        assert ("E2", floor) not in doors
    for floor in [0] + list(range(10, 21)):
        assert ("E2", floor) in doors
    for floor in range(-2, 21):
        assert ("E1", floor) in doors


def test_layout_fits_the_example_building_and_simplifies():
    building = load_config(CONFIG).building
    layout = BuildingLayout(building, (0, 0, 400, 640))
    assert layout.max_scroll == 0
    assert layout.floor_bottom(-2) <= 640
    assert not layout.full_detail  # 23 floors in 640 px: below LOD_FLOOR_PX


def test_layout_scrolls_below_the_minimum_floor_height():
    building = load_config(CONFIG).building
    layout = BuildingLayout(building, (0, 0, 400, 300), scroll=10_000)
    assert layout.max_scroll > 0
    assert layout.scroll == layout.max_scroll
    assert layout.floor_bottom(-2) + layout.slab_h == pytest.approx(300, abs=1)


def test_layout_has_full_detail_with_few_floors():
    building = load_config(EXTERNAL / "aviya_cohen" / "config" / "example-small.json").building
    assert BuildingLayout(building, (0, 0, 1260, 640)).full_detail


def test_zoom_makes_floors_taller_and_the_building_scroll():
    building = load_config(CONFIG).building
    fit = BuildingLayout(building, (0, 0, 400, 640))
    zoomed = BuildingLayout(building, (0, 0, 400, 640), zoom=3.0)
    assert zoomed.floor_h == pytest.approx(3 * fit.floor_h)
    assert zoomed.full_detail and zoomed.max_scroll > 0
    assert BuildingLayout(building, (0, 0, 400, 640), zoom=0.2).floor_h == fit.floor_h  # never below fit


def test_scroll_to_center_puts_the_floor_in_the_middle():
    building = load_config(CONFIG).building
    layout = BuildingLayout(building, (0, 0, 400, 640), zoom=4.0)
    centered = BuildingLayout(building, (0, 0, 400, 640), layout.scroll_to_center(10), zoom=4.0)
    middle = centered.floor_bottom(10) - centered.floor_h / 2
    assert middle == pytest.approx(320, abs=1)


def test_many_elevators_keep_a_minimum_shaft_width_and_scroll_sideways():
    from src.gui.constants import SHAFT_MIN_W
    layout = BuildingLayout(extreme_config("many_elevators").building, (0, 0, 300, 600))
    assert layout.shaft_w >= SHAFT_MIN_W
    assert layout.max_scroll_x > 0
    assert layout.shaft_rect(7).right <= layout.content_w + layout.label_x + 1


def test_simplified_layout_shows_displays_only_at_lobby_and_car_floor():
    from src.gui.layout import display_floors
    building = load_config(CONFIG).building
    small = BuildingLayout(building, (0, 0, 400, 640))
    assert not small.full_detail
    assert sorted(display_floors(small, 7)) == [0, 7]
    assert display_floors(small, 0) == [0]
    big = BuildingLayout(building, (0, 0, 400, 640), zoom=4.0)
    assert display_floors(big, 7) == big.floors


def test_text_and_people_scale_with_floor_height():
    from src.gui.constants import FONT_MIN, PERSON_FLOOR_FRACTION
    building = load_config(CONFIG).building
    for zoom in (1.0, 2.0, 5.0):
        layout = BuildingLayout(building, (0, 0, 400, 640), zoom=zoom)
        assert layout.font_px >= FONT_MIN
        assert layout.person_h == pytest.approx(PERSON_FLOOR_FRACTION * layout.floor_h)
        assert layout.person_gap > layout.person_w  # waiting people never overlap


# ---- demo building ----

DEMO_CONFIG = ROOT / "config" / "demo.config.json"
DEMO_REQUESTS = ROOT / "data" / "requests_demo.csv"


def test_demo_config_is_contract_valid_with_an_express_zone():
    config = load_config(DEMO_CONFIG)  # validates against the schema and contract rules
    assert config.building.floors.values == list(range(0, 10))
    doors = landing_doors(config.building)
    assert not any(("E2", f) in doors for f in range(1, 5))
    assert min(spec.max_persons for spec in config.building.elevators) <= 5


def test_demo_requests_are_the_documented_generator_output(tmp_path):
    # python -m src.generator --config config/demo.config.json --duration 300 --rate 8
    #     --out data/requests_demo.csv
    from src.generator.__main__ import main as generate
    out = tmp_path / "requests_demo.csv"
    assert generate(["--config", str(DEMO_CONFIG), "--duration", "300", "--rate", "8",
                     "--out", str(out)]) == 0
    assert out.read_text(encoding="utf-8") == DEMO_REQUESTS.read_text(encoding="utf-8")


def test_cli_demo_sets_config_requests_and_speed():
    from src.gui.__main__ import apply_defaults, build_parser
    from src.gui.constants import DEFAULT_SPEED, DEMO_SPEED
    parser = build_parser()
    demo = apply_defaults(parser, parser.parse_args(["--demo"]))
    assert (demo.config, demo.requests, demo.speed) == (
        "config/demo.config.json", "data/requests_demo.csv", DEMO_SPEED)
    plain = apply_defaults(parser, parser.parse_args([]))
    assert (plain.config, plain.requests, plain.speed) == (
        "config/example.config.json", "data/requests.csv", DEFAULT_SPEED)
    with pytest.raises(SystemExit):
        apply_defaults(parser, parser.parse_args(["--demo", "--config", "x.json"]))


# ---- extreme configurations (a grader may bring his own) ----

def _elevator(eid, floors, initial):
    return {"id": eid, "floors": floors, "initial_floor": initial, "max_weight_kg": 600,
            "max_persons": 6, "door_open_s": 2.0, "door_close_s": 2.0,
            "max_speed_floors_per_s": 1.5, "acceleration_floors_per_s2": 0.6,
            "boarding_time_s": {"mean": 1.0, "std": 0.2, "min": 0.3}}


def extreme_config(kind):
    """Contract-valid configurations at the edges: built here, validated by from_json."""
    from src.models.config import SimulationConfig
    if kind == "tiny":
        building = {"name": "Tiny", "floors": {"min": 0, "max": 1},
                    "elevators": [_elevator("E1", {"min": 0, "max": 1}, 0)]}
    elif kind == "tall":
        building = {"name": "Tall", "floors": {"min": -10, "max": 69},
                    "metadata": {"lobby_floor": 0},
                    "elevators": [_elevator("E1", {"min": -10, "max": 69}, 0),
                                  _elevator("E2", [0] + list(range(40, 70)), 0)]}
    else:
        sets = [{"min": -3, "max": 30}, [0, 10, 20, 30], {"min": 0, "max": 15},
                list(range(15, 31)) + [0], {"min": -3, "max": 0}, [0, 5, 10, 15, 20, 25, 30],
                {"min": 0, "max": 30}, [-3, 0, 30]]
        building = {"name": "Many", "floors": {"min": -3, "max": 30},
                    "metadata": {"lobby_floor": 0},
                    "elevators": [_elevator("E{}".format(i + 1), s, 0) for i, s in enumerate(sets)]}
    return SimulationConfig.from_json({"seed": 5, "building": building})


def extreme_requests(config, count=25):
    from src.generator.request_generator import RequestGenerator
    return RequestGenerator(config).generate(count * 6, 10)[:count]


@pytest.mark.parametrize("kind", ["tiny", "tall", "many_elevators"])
def test_extreme_configs_run_and_deliver(kind):
    config = extreme_config(kind)
    view = run_live(config, extreme_requests(config), "etd")
    frame = view.model.frame(view.model.end_time)
    assert frame.delivered == frame.passengers > 0
    assert_matches_simulator(view)


# ---- passengers ----

def test_character_is_deterministic_by_request_id():
    assert character_of("R1") == character_of("R1")
    assert {character_of("R{}".format(i)) for i in range(1, 20)} == {0, 1, 2, 3}


def test_wait_thresholds_are_ordered():
    assert 0 < WAIT_AMBER_S < WAIT_RED_S


def test_passengers_walk_inside_the_boarding_window(small_view):
    model = small_view.model
    for p in model.passengers:
        stop = model.traces[p.elevator_id].find_stop(p.src, p.t_pickup)
        assert stop.t_opened <= p.board[0] <= p.board[1] <= stop.t_close_start + 1e-9
        stop = model.traces[p.elevator_id].find_stop(p.dst, p.t_dropoff)
        assert stop.t_opened <= p.alight[0] <= p.alight[1] <= stop.t_close_start + 1e-9


# ---- replay ----

def test_replay_of_our_own_output_has_no_conflicts(config):
    live = run_live(config, small_requests(), "etd")
    traces, conflicts = build_replay_traces(config.building, live.model.rows)
    assert conflicts == 0
    for t, kind, elevator_id, _ in live.recorder.events:
        if kind == "DOORS_OPENED":
            stop = traces[elevator_id].find_stop(live.model.frame(t).elevators[elevator_id].stop_floor, t)
            assert stop.t_opened == pytest.approx(t)


def test_replay_counts_timing_conflicts_instead_of_failing(config):
    # E1 cannot travel 0 -> 20 in 1 second with the example motion model.
    rows = [
        OutputRow("R1", 0.0, 0, 20, "E1", "ASSIGN", 0),
        OutputRow("R1", 2.0, 0, 20, "E1", "PICKUP", 0),
        OutputRow("R1", 3.0, 0, 20, "E1", "DROPOFF", 20),
    ]
    view = SimulationView(config.building)
    assert view.replay(rows) == 1
    frame = view.model.frame(view.model.end_time)
    assert frame.delivered == 1


def test_replay_rejects_an_elevator_that_does_not_serve_the_floor(config):
    rows = [OutputRow("R1", 0.0, 0, 5, "E2", "ASSIGN", 0)]
    with pytest.raises(ValueError, match="does not serve floor 5"):
        build_replay_traces(config.building, rows)


def test_replay_rejects_an_output_of_other_requests(config):
    requests = [Request("R1", 0.0, 0, 5)]
    rows = [OutputRow("R1", 1.0, 0, 5, "E1", "ASSIGN", 0)]
    with pytest.raises(ValueError, match="does not match"):
        check_replay_inputs(config, requests, rows)


def test_replay_shows_a_left_behind_request_until_its_stop_closes(config):
    # R2 found the car full (ASSIGN only); with no links, it is a passenger of its own.
    rows = [
        OutputRow("R1", 0.0, 0, 5, "E1", "ASSIGN", 0),
        OutputRow("R2", 0.0, 0, 5, "E1", "ASSIGN", 0),
        OutputRow("R1", 2.0, 0, 5, "E1", "PICKUP", 0),
        OutputRow("R1", 20.0, 0, 5, "E1", "DROPOFF", 5),
    ]
    view = SimulationView(config.building)
    view.replay(rows)
    r2 = [p for p in view.model.passengers if p.pid == "R2"][0]
    assert r2.vanish_at is not None
    assert view.model.passenger_state(r2, r2.vanish_at - 0.1)[0] == "waiting"
    assert view.model.passenger_state(r2, r2.vanish_at + 0.1)[0] is None


# ---- full runs (slow) ----

@pytest.mark.slow
@pytest.mark.parametrize("algorithm", ["etd", "scan", "fcfs"])
def test_view_model_matches_simulator_on_the_requests_file(config, algorithm):
    view = run_live(config, read_requests_csv(ROOT / "data" / "requests.csv"), algorithm)
    assert_matches_simulator(view)
    frame = view.model.frame(view.model.end_time)
    assert frame.delivered == frame.passengers
    for t in samples(view.model, 0.5):
        for e in view.model.frame(t).elevators.values():
            assert not (e.moving and e.openness > 0)


def external_replays():
    """(config, requests, output) of every external output file: X.csv <-> X.output.csv."""
    from tests.test_external_fixtures import runs
    triples = []
    for requests_path, config_path in runs():
        output = requests_path.parents[2] / "results" / (requests_path.stem + ".output.csv")
        if output.is_file():
            triples.append((config_path, requests_path, output))
    return triples


@pytest.mark.slow
@pytest.mark.parametrize("config_path, requests_path, output_path", external_replays(),
                         ids=lambda p: p.name)
def test_external_output_replays_to_the_end(config_path, requests_path, output_path):
    config = load_config(config_path)
    rows = read_output_csv(output_path)
    check_replay_inputs(config, read_requests_csv(requests_path), rows)
    view = SimulationView(config.building)
    view.replay(rows)
    model = view.model
    for t in samples(model, 2.0):
        model.frame(t)
    frame = model.frame(model.end_time)
    assert frame.finished
    assert frame.delivered == frame.passengers == Metrics.compute(rows)["passengers"]
