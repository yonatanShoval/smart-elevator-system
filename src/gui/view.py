"""SimulationView (low_level_design.md 8.1): the GUI's observer of a simulation.

Live:   the view is added to a Simulator as a SimulationListener. on_event hands
        every event and snapshot to its TraceRecorder and notes how many rows the
        simulator has written so far (watch_rows); after run, finish(rows,
        reissued) builds the ViewModel. The GUI then plays the recording on its
        own clock (record, then replay). The simulator does not know pygame.
Replay: replay(rows) builds the same ViewModel from output.csv rows alone.

This module does not import pygame; the renderer is created on first draw, so
tests and the simulator can use the view without pygame installed.
"""

import bisect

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
        self._rows = None
        self._written = []

    # ---- SimulationListener ----

    def watch_rows(self, rows):
        """The simulator's row list (it only grows). Its length is read after every event,
        so each row is tied to the event that wrote it, and the GUI can step through
        several events at one instant."""
        self._rows = rows

    def on_event(self, event, snapshot):
        self.recorder.on_event(event, snapshot)
        self._written.append(len(self._rows) if self._rows is not None else None)

    def finish(self, rows, reissued):
        """After Simulator.run: build the view model from the recording and the rows.

        Without watch_rows, the rows of an instant appear after its last event.
        """
        traces = self.recorder.finish()
        times = [e[0] for e in self.recorder.events]
        written = self._written
        if any(w is None for w in written):
            # Unknown: every row at time t counts as written by the last event at t.
            row_times = [r.time_s for r in rows]  # chronological, as Simulator.run returns them
            written = [bisect.bisect_right(row_times, t) for t in times]
        self.model = ViewModel(self.building, traces, rows, reissued, list(zip(times, written)))
        self.links_known = True

    def replay(self, rows):
        """Build the view model from output.csv rows (any group's). Returns the timing conflicts."""
        traces, self.conflicts = build_replay_traces(self.building, rows)
        self.model = ViewModel(self.building, traces, rows, None)
        self.links_known = False
        return self.conflicts

    # ---- drawing ----

    def frame(self, t, step=None):
        return self.model.frame(t, step)

    def renderer(self, sprites, text):
        if self._renderer is None:
            from src.gui.draw_building import BuildingRenderer  # pygame only from here on
            self._renderer = BuildingRenderer(self.building, self.color, sprites, text)
        return self._renderer


def run_live(config, requests, algorithm, parking=False, allocator=None):
    """Simulate one allocator with a SimulationView listening; returns the finished view.

    With parking, idle elevators park at the lobby under up-peak traffic; those
    moves have no output.csv row and are drawn from the snapshots.
    allocator: an Allocator object instead of ALLOCATORS[algorithm] (RemoteAllocator).
    """
    view = SimulationView(config.building, algorithm)
    if allocator is None:
        allocator = ALLOCATORS[algorithm](config)
    simulator = Simulator(config, requests, allocator, parking)
    simulator.add_listener(view)
    view.watch_rows(simulator.rows)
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
