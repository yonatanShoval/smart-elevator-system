"""SimulationView (low_level_design.md 8.1): the GUI's observer of a simulation.

Live:   the view is added to a Simulator as a SimulationListener. on_event hands
        every event and snapshot to its TraceRecorder; after run, finish(rows,
        reissued) builds the ViewModel. The GUI then plays the recording on its
        own clock (record, then replay). The simulator does not know pygame.
Replay: replay(rows) builds the same ViewModel from output.csv rows alone.

This module does not import pygame; the renderer is created on first draw, so
tests and the simulator can use the view without pygame installed.
"""

from src.algorithm.baselines import FCFSAllocator, ScanAllocator
from src.algorithm.etd import ETDAllocator
from src.gui.constants import ALGORITHM_COLORS, ALGORITHM_NAMES
from src.gui.trace import TraceRecorder, build_replay_traces
from src.gui.view_model import ViewModel
from src.simulator.simulator import SimulationListener, Simulator

ALLOCATORS = {"etd": ETDAllocator, "scan": ScanAllocator, "fcfs": FCFSAllocator}


class SimulationView(SimulationListener):
    """One building on screen: records a run (or loads output rows) and draws it."""

    def __init__(self, building, algorithm="replay"):
        self.building = building
        self.algorithm = algorithm
        self.name = ALGORITHM_NAMES.get(algorithm, algorithm)
        self.color = ALGORITHM_COLORS.get(algorithm, ALGORITHM_COLORS["replay"])
        self.recorder = TraceRecorder(building)
        self.model = None
        self.conflicts = 0
        self.links_known = False
        self._renderer = None

    # ---- SimulationListener ----

    def on_event(self, event, snapshot):
        self.recorder.on_event(event, snapshot)

    def finish(self, rows, reissued):
        """After Simulator.run: build the view model from the recording and the rows."""
        traces = self.recorder.finish()
        self.model = ViewModel(self.building, traces, rows, reissued, self.recorder.event_times())
        self.links_known = True

    def replay(self, rows):
        """Build the view model from output.csv rows (any group's). Returns the timing conflicts."""
        traces, self.conflicts = build_replay_traces(self.building, rows)
        self.model = ViewModel(self.building, traces, rows, None)
        self.links_known = False
        return self.conflicts

    # ---- drawing ----

    def frame(self, t):
        return self.model.frame(t)

    def renderer(self, sprites, text):
        if self._renderer is None:
            from src.gui.draw_building import BuildingRenderer  # pygame only from here on
            self._renderer = BuildingRenderer(self.building, self.color, sprites, text)
        return self._renderer


def run_live(config, requests, algorithm, parking=False):
    """Simulate one allocator with a SimulationView listening; returns the finished view.

    With parking, idle elevators park at the lobby under up-peak traffic; those
    moves have no output.csv row and are drawn from the snapshots.
    """
    view = SimulationView(config.building, algorithm)
    simulator = Simulator(config, requests, ALLOCATORS[algorithm](config), parking)
    simulator.add_listener(view)
    rows = simulator.run()
    view.finish(rows, simulator.reissued)
    return view


def check_replay_inputs(config, requests, rows):
    """Fail loudly if output rows do not belong to the requests file.

    Every request must have exactly one ASSIGN row with its time, src and dst.
    Extra requests in the output (re-requests of passengers who found the car
    full) are allowed. Returns the number of extra requests.
    """
    assigns = {}
    for row in rows:
        if row.event == "ASSIGN":
            assigns[row.request_id] = row
    for r in requests:
        row = assigns.get(r.request_id)
        if row is None:
            raise ValueError("request {} has no ASSIGN row in the output".format(r.request_id))
        if (abs(row.time_s - r.time_s) > 0.006) or row.src != r.src or row.dst != r.dst:
            raise ValueError("request {}: the output's ASSIGN row does not match the requests file".format(
                r.request_id))
    return len(assigns) - len(requests)
