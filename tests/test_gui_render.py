"""Headless smoke tests of the GUI window (SDL_VIDEODRIVER=dummy). Skipped without pygame."""

import os

import pytest

pygame = pytest.importorskip("pygame")

from src.gui import __main__ as gui_cli  # noqa: E402
from src.gui.sprites import CHARACTERS, SpriteBank, asset_files  # noqa: E402
from src.gui.view import SimulationView, run_live  # noqa: E402
from src.models.io import load_config, read_output_csv  # noqa: E402
from src.models.messages import Request  # noqa: E402
from tests.test_gui_model import CONFIG, EXTERNAL, small_requests  # noqa: E402


@pytest.fixture(autouse=True)
def headless(monkeypatch):
    monkeypatch.setenv("SDL_VIDEODRIVER", "dummy")
    monkeypatch.setenv("SDL_AUDIODRIVER", "dummy")
    yield
    pygame.quit()


def make_app(views, mode="race"):
    from src.gui.app import App
    return App(views, mode, "example.config.json")


def test_every_sprite_file_is_in_the_repository():
    files = asset_files()
    assert len(files) == 4 * 9
    missing = [str(f) for f in files if not f.is_file()]
    assert not missing


def test_race_renders_frames_and_screenshots(tmp_path):
    config = load_config(CONFIG)
    views = [run_live(config, small_requests(), name) for name in ("etd", "scan", "fcfs")]
    app = make_app(views)
    assert not app.sprites.missing
    app.show_lines = True
    for t in (0.0, 5.0, 30.0, app.end_time):
        path = tmp_path / "shot_{:.0f}.png".format(t)
        app.screenshot(path, t)
        assert path.stat().st_size > 0
    fps = app.run(max_frames=3)
    assert fps > 0


def test_replay_renders_with_full_detail(tmp_path):
    folder = EXTERNAL / "aviya_cohen"
    config = load_config(folder / "config" / "example-small.json")
    view = SimulationView(config.building)
    view.replay(read_output_csv(folder / "results" / "example-small.output.csv"))
    app = make_app([view], "replay")
    for t in (1.0, 4.5, 12.0, app.end_time):
        app.screenshot(tmp_path / "replay.png", t)
    assert view.renderer(app.sprites, app.text).layout.full_detail


def test_resize_recomputes_the_layout():
    config = load_config(CONFIG)
    app = make_app([run_live(config, [Request("R1", 0.0, 0, 3)], "etd")], "single")
    app.render()
    before = app.views[0].renderer(app.sprites, app.text).layout.floor_h
    app.screen = pygame.display.set_mode((900, 1400), pygame.RESIZABLE)
    app.render()
    after = app.views[0].renderer(app.sprites, app.text).layout.floor_h
    assert after > before


def test_keys_change_speed_pause_step_and_restart():
    config = load_config(CONFIG)
    app = make_app([run_live(config, small_requests(), "etd")], "single")

    def press(key):
        return app.handle(pygame.event.Event(pygame.KEYDOWN, key=key))

    speed = app.speed
    press(pygame.K_PLUS)
    assert app.speed == 2 * speed
    press(pygame.K_MINUS)
    assert app.speed == speed
    press(pygame.K_SPACE)
    assert app.paused
    press(pygame.K_RIGHT)
    first = app.t
    assert first in app.views[0].model.event_times
    press(pygame.K_RIGHT)
    assert app.t > first
    press(pygame.K_l)
    assert app.show_lines
    press(pygame.K_r)
    assert app.t == 0.0 and not app.paused
    assert press(pygame.K_ESCAPE) is False


def test_step_shows_each_event_of_one_instant_with_the_simulators_count():
    # Regression (Task 9): stepping used to jump from instant to instant, so the
    # car count at an instant with two events was one event ahead of the simulator.
    from tests.test_gui_model import doors_open_instant_view
    view, _ = doors_open_instant_view()
    app = make_app([view], "single")
    app.press("play")  # pause
    expected = [snapshot["E1"][1] for t, _, _, snapshot in view.recorder.events if t > 0.0]
    seen = []
    for _ in expected:
        app.press("step")
        app.render()
        seen.append(app._frames[0].elevators["E1"].persons)
    assert seen == expected


def test_empty_request_list_renders(tmp_path):
    config = load_config(CONFIG)
    app = make_app([run_live(config, [], name) for name in ("etd", "scan", "fcfs")])
    app.screenshot(tmp_path / "empty.png", 0.0)
    assert (tmp_path / "empty.png").stat().st_size > 0
    app.press("play")
    app.press("step")
    assert app.t == 0.0


def test_missing_sprites_fall_back_to_vector_people(tmp_path):
    pygame.display.init()
    pygame.display.set_mode((50, 50))
    bank = SpriteBank(asset_dir=tmp_path)
    assert bank.missing == [name for name, _ in CHARACTERS]
    bank.prepare([20])
    surface = pygame.Surface((50, 50), pygame.SRCALPHA)
    top = bank.draw(surface, 0, "walk3", 20, 25, 45, flip=True, alpha=128)
    assert top < 45
    assert surface.get_bounding_rect().h > 0


def test_cli_replay_needs_an_output_file():
    with pytest.raises(SystemExit):
        gui_cli.main(["--mode", "replay"])


def test_cli_reports_a_bad_config_loudly(tmp_path, capsys):
    bad = tmp_path / "bad.json"
    bad.write_text("{}", encoding="utf-8")
    assert gui_cli.main(["--mode", "single", "--config", str(bad)]) == 1
    assert "error:" in capsys.readouterr().err


def test_environment_is_headless():
    assert os.environ["SDL_VIDEODRIVER"] == "dummy"


# ---- window size ----

def test_window_fits_the_screen():
    from src.gui.app import fit_window
    w, h = fit_window((1366, 768))
    assert w <= 1366 and h <= 768 - 48
    assert (w, h) == (int(1366 * 0.9), int((768 - 48) * 0.9))
    assert fit_window((1366, 768), 2000, 1500) == (1366, 768)  # never larger than the screen
    assert fit_window((1920, 1080), 1000, 700) == (1000, 700)  # explicit size wins
    assert fit_window(None) == (int(1280 * 0.9), int(800 * 0.9))  # unknown screen: assume 1280x800


# ---- zoom, scroll, follow, buttons ----

def test_zoom_keys_and_ctrl_wheel_zoom_all_buildings_together():
    config = load_config(CONFIG)
    views = [run_live(config, small_requests(), name) for name in ("etd", "scan", "fcfs")]
    app = make_app(views)
    app.render()
    before = [v.renderer(app.sprites, app.text).layout.floor_h for v in views]
    app.handle(pygame.event.Event(pygame.KEYDOWN, key=pygame.K_z))
    app.handle(pygame.event.Event(pygame.KEYDOWN, key=pygame.K_z))
    app.render()
    after = [v.renderer(app.sprites, app.text).layout.floor_h for v in views]
    assert len(set(after)) == 1 and after[0] > before[0]
    scroll = [v.renderer(app.sprites, app.text).layout.scroll for v in views]
    assert len(set(scroll)) == 1
    app.handle(pygame.event.Event(pygame.MOUSEWHEEL, x=0, y=-3))
    app.render()
    assert views[0].renderer(app.sprites, app.text).layout.scroll != scroll[0]
    app.handle(pygame.event.Event(pygame.KEYDOWN, key=pygame.K_x))
    app.handle(pygame.event.Event(pygame.KEYDOWN, key=pygame.K_x))
    app.render()
    assert views[0].renderer(app.sprites, app.text).layout.floor_h == pytest.approx(before[0])


def test_follow_moves_towards_the_busiest_region():
    config = load_config(CONFIG)
    app = make_app([run_live(config, small_requests(), "etd")], "single")
    app.set_zoom(4.0)
    app.t = 10.0
    app.render()
    app.handle(pygame.event.Event(pygame.KEYDOWN, key=pygame.K_f))
    assert app.follow
    floor = app.busiest_floor()
    for _ in range(80):
        app.render()
    assert app.scroll == pytest.approx(app.layout().scroll_to_center(floor), abs=2)
    app.handle(pygame.event.Event(pygame.MOUSEWHEEL, x=0, y=1))
    assert not app.follow  # manual scrolling takes over


def test_buttons_are_in_the_bottom_bar_and_clickable():
    from src.gui import constants as C
    config = load_config(CONFIG)
    app = make_app([run_live(config, small_requests(), "etd")], "single")
    app.render()
    _, area = app.areas()[0]
    for rect in app._buttons.values():
        assert rect.top >= area.bottom  # never over the building

    def click(name):
        app.handle(pygame.event.Event(pygame.MOUSEBUTTONDOWN, button=1, pos=app._buttons[name].center))
        app.render()

    speed = app.speed
    click("slower")
    assert app.speed < speed
    click("faster")
    assert app.speed == speed
    click("play")
    assert app.paused
    click("step")
    assert app.t in app.views[0].model.event_times
    click("restart")
    assert app.t == 0 and not app.paused
    assert C.SPEEDS == (0.1, 0.25, 0.5, 1, 2, 4, 8, 16)


# ---- any contract-valid configuration ----

@pytest.mark.parametrize("kind", ["tiny", "tall", "many_elevators"])
def test_extreme_configs_render_in_race_mode(kind, tmp_path):
    from tests.test_gui_model import extreme_config, extreme_requests
    config = extreme_config(kind)
    requests = extreme_requests(config)
    views = [run_live(config, requests, name) for name in ("etd", "scan", "fcfs")]
    app = make_app(views)
    for t in (0.0, 30.0, app.end_time / 2):
        app.screenshot(tmp_path / "{}.png".format(kind), t)
    for key in (pygame.K_z, pygame.K_z, pygame.K_f):
        app.handle(pygame.event.Event(pygame.KEYDOWN, key=key))
        app.render()
    app.handle(pygame.event.Event(pygame.MOUSEWHEEL, x=0, y=-5))
    app.handle(pygame.event.Event(pygame.MOUSEWHEEL, x=3, y=0))
    app.screenshot(tmp_path / "{}_end.png".format(kind), app.end_time)
    layout = views[0].renderer(app.sprites, app.text).layout
    if kind == "tall":
        assert layout.max_scroll > 0
    if kind == "many_elevators":
        assert layout.max_scroll_x > 0


@pytest.mark.slow
def test_race_on_the_external_configuration(tmp_path):
    from tests.test_gui_model import external_replays
    config_path, requests_path, _ = [r for r in external_replays() if r[0].name == "simulation.json"][0]
    config = load_config(config_path)
    from src.models.io import read_requests_csv
    requests = read_requests_csv(requests_path)
    views = [run_live(config, requests, name) for name in ("etd", "scan", "fcfs")]
    app = make_app(views)
    for t in (0.0, 600.0, app.end_time):
        app.screenshot(tmp_path / "external.png", t)
    assert all(v.model.frame(app.end_time).delivered == len(requests) for v in views)
