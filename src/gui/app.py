"""The GUI window: main loop, simulation clock, keys, buttons, and the layout of the views.

The clock is advanced in fixed real-time steps (FIXED_STEP_S), each adding
FIXED_STEP_S * speed simulated seconds, and the screen is drawn at up to
TARGET_FPS. Every frame is a pure function of the clock (ViewModel.frame), so
the animation is smooth at any speed and identical on every replay.

All buildings share one zoom and one scroll, so in race mode they zoom and
scroll together.

Stepping (paused) moves one simulator event per press, also between events at
one instant (view_model.py: the cursor (t, step)). Each view keeps its own step;
a press advances every view whose next event is the earliest one. Playing shows
the state after every event at t.
"""

import os
import time

import pygame

from src.gui import constants as C
from src.gui import hud
from src.gui.layout import BuildingLayout
from src.gui.sprites import SpriteBank
from src.gui.text import Text


def fit_window(desktop, requested_w=None, requested_h=None):
    """Window size: SCREEN_FRACTION of the screen minus the taskbar, never larger than it.

    desktop is (width, height) of the screen, or None if unknown. A requested
    width or height overrides the fit (still capped at the screen size).
    """
    if desktop is None or desktop[0] <= 0 or desktop[1] <= 0:
        screen_w, screen_h = C.WINDOW_SIZE
        usable_w, usable_h = screen_w, screen_h
    else:
        screen_w, screen_h = desktop
        usable_w, usable_h = screen_w, screen_h - C.TASKBAR_PX
    w = requested_w if requested_w else int(usable_w * C.SCREEN_FRACTION)
    h = requested_h if requested_h else int(usable_h * C.SCREEN_FRACTION)
    w = max(min(w, screen_w), min(C.MIN_WINDOW[0], screen_w))
    h = max(min(h, screen_h), min(C.MIN_WINDOW[1], screen_h))
    return int(w), int(h)


def desktop_size():
    """The primary screen's size, or None if the video driver does not know it."""
    try:
        sizes = pygame.display.get_desktop_sizes()
    except (AttributeError, pygame.error):
        return None
    return tuple(sizes[0]) if sizes else None


class App:
    """One window showing one or more SimulationViews on one clock."""

    def __init__(self, views, mode, config_name, warning=None, size=None, speed=C.DEFAULT_SPEED):
        os.environ.setdefault("SDL_VIDEO_CENTERED", "1")
        pygame.init()
        if size is None or not size[0] or not size[1]:
            requested = size or (None, None)
            size = fit_window(desktop_size(), requested[0], requested[1])
        self.screen = pygame.display.set_mode(size, pygame.RESIZABLE)
        pygame.display.set_caption("Smart elevator allocation - {}".format(mode))
        self.views = views
        self.mode = mode
        self.config_name = config_name
        self.warning = warning
        self.text = Text()
        self.sprites = SpriteBank()
        self.speed_index = C.SPEEDS.index(speed) if speed in C.SPEEDS else C.SPEEDS.index(C.DEFAULT_SPEED)
        self.t = 0.0
        self.steps = [None] * len(views)  # per view: the event shown at t, None = after all
        self.paused = False
        self.show_lines = False
        self.follow = False
        self.zoom = 1.0
        self.scroll = 0.0
        self.scroll_x = 0.0
        self.end_time = max(view.model.end_time for view in views)
        self.frames = 0
        self._buttons = {}
        self._frames = []
        self._scroll_started = False
        if self.sprites.missing:
            print("sprites missing, drawn as vector people: {}".format(", ".join(self.sprites.missing)))

    @property
    def speed(self):
        return C.SPEEDS[self.speed_index]

    # ---- layout ----

    def areas(self):
        """[(score panel rect, building area rect)] per view, side by side."""
        w, h = self.screen.get_size()
        n = len(self.views)
        column_w = (w - C.MARGIN * (n + 1)) / float(n)
        top = C.TOP_BAR_H + C.MARGIN
        result = []
        for i in range(n):
            x = int(C.MARGIN + i * (column_w + C.MARGIN))
            panel = pygame.Rect(x, top, int(column_w), C.SCORE_PANEL_H)
            area_top = panel.bottom + C.MARGIN
            area = pygame.Rect(x, area_top, int(column_w),
                               max(40, h - area_top - C.BOTTOM_BAR_H - C.MARGIN // 2))
            result.append((panel, area))
        return result

    def layout(self, zoom=None, scroll=None):
        """The layout of the first building (all share it) at this zoom and scroll."""
        _, area = self.areas()[0]
        return BuildingLayout(self.views[0].building, (0, 0, area.w, area.h),
                              self.scroll if scroll is None else scroll,
                              self.zoom if zoom is None else zoom, self.scroll_x)

    # ---- drawing ----

    def render(self):
        if not self._scroll_started:
            # Start with the lobby in view (most trips begin or end there).
            layout = self.layout()
            lobby = layout.lobby_floor if layout.lobby_floor is not None else layout.lowest
            self.scroll = layout.scroll_to_center(lobby)
            self._scroll_started = True
        if self.follow:
            self._follow_step()
        self.screen.fill(C.BACKGROUND)
        frames = []
        max_scroll = max_scroll_x = 0.0
        for view, step, (_, area) in zip(self.views, self.steps, self.areas()):
            frame = view.frame(self.t, step)
            frames.append(frame)
            renderer = view.renderer(self.sprites, self.text)
            layout = renderer.set_area(area.size, self.scroll, self.zoom, self.scroll_x)
            max_scroll = max(max_scroll, layout.max_scroll)
            max_scroll_x = max(max_scroll_x, layout.max_scroll_x)
            self.screen.blit(renderer.draw(frame, self.show_lines), area.topleft)
            hud.draw_scrollbars(self.screen, area, layout)
        self.scroll = min(self.scroll, max_scroll)
        self.scroll_x = min(self.scroll_x, max_scroll_x)
        self._frames = frames
        lead = hud.leader(frames) if len(self.views) > 1 else None
        for i, (view, (panel, _)) in enumerate(zip(self.views, self.areas())):
            hud.draw_score_panel(self.screen, self.text, panel, view.name, view.color, frames[i], i == lead)
        status = self.warning
        if self.follow:
            status = "follow on (F)" + ("   " + status if status else "")
        hud.draw_top_bar(self.screen, self.text, self.t, self.speed, self.paused, self.mode,
                         self.config_name, status)
        self._buttons = hud.draw_bottom_bar(self.screen, self.text, self.paused, self.speed,
                                            self.paused, pygame.mouse.get_pos())
        if self.t >= self.end_time:
            hud.draw_summary(self.screen, self.text, self.summary_title(),
                             [(v.name, v.color, v.model.final_metrics()) for v in self.views])
        self.frames += 1

    def summary_title(self):
        if all(view.links_known for view in self.views):
            return "Final metrics, with re-request links (as python -m src.simulator run)"
        return "Final metrics, without re-request links (as python -m src.simulator metrics)"

    def screenshot(self, path, t):
        """Render the state at simulated time t and save it as an image."""
        self.t = min(max(0.0, t), self.end_time)
        self.steps = [None] * len(self.views)
        self.render()
        pygame.image.save(self.screen, str(path))

    # ---- zoom, scroll, follow ----

    def set_zoom(self, zoom):
        """Zoom all buildings, keeping the floor in the middle of the view in place."""
        zoom = max(1.0, min(C.MAX_ZOOM, zoom))
        old = self.layout()
        middle = old.highest - (old.scroll + old.area.h / 2.0 - old.machine_h) / old.floor_h + 0.5
        self.zoom = zoom
        self.scroll = self.layout(zoom=zoom).scroll_to_center(middle)

    def scroll_by(self, dy=0.0, dx=0.0):
        self.follow = False if dy else self.follow
        self.scroll = max(0.0, self.scroll + dy)
        self.scroll_x = max(0.0, self.scroll_x + dx)

    def busiest_floor(self):
        """Where the action is: the mean floor of the cars (weighted by riders) and of waiting people."""
        total = weight = 0.0
        for frame in self._frames:
            for e in frame.elevators.values():
                w = 1.0 + len(e.riders) if (e.moving or e.riders) else 0.2
                total += w * e.position
                weight += w
            for floor, waiting in frame.waiting.items():
                total += len(waiting) * floor
                weight += len(waiting)
        return total / weight if weight else None

    def _follow_step(self):
        floor = self.busiest_floor()
        if floor is None:
            return
        target = self.layout().scroll_to_center(floor)
        self.scroll += (target - self.scroll) * C.FOLLOW_SMOOTHING

    # ---- input and clock ----

    def press(self, action):
        """A button or key action."""
        if action == "play":
            self.paused = not self.paused
        elif action == "step" and self.paused:
            self.step_event()
        elif action == "faster":
            self.speed_index = min(len(C.SPEEDS) - 1, self.speed_index + 1)
        elif action == "slower":
            self.speed_index = max(0, self.speed_index - 1)
        elif action == "restart":
            self.t = 0.0
            self.steps = [None] * len(self.views)
            self.paused = False

    def step_event(self):
        """One event forward: every view whose next event is the earliest one moves to it."""
        nxt = [v.model.next_step(self.t, s) for v, s in zip(self.views, self.steps)]
        times = [c[0] for c in nxt if c is not None]
        if not times:
            return
        t = min(times)
        self.t = t
        self.steps = [c[1] if c is not None and c[0] == t else None for c in nxt]

    KEYS = {
        pygame.K_SPACE: "play", pygame.K_RIGHT: "step", pygame.K_PLUS: "faster",
        pygame.K_EQUALS: "faster", pygame.K_KP_PLUS: "faster", pygame.K_MINUS: "slower",
        pygame.K_KP_MINUS: "slower", pygame.K_r: "restart",
    }

    def handle(self, event):
        """Returns False when the window should close."""
        if event.type == pygame.QUIT:
            return False
        if event.type == pygame.MOUSEWHEEL:
            if pygame.key.get_mods() & pygame.KMOD_CTRL:
                self.set_zoom(self.zoom * (C.ZOOM_STEP if event.y > 0 else 1.0 / C.ZOOM_STEP))
            elif pygame.key.get_mods() & pygame.KMOD_SHIFT:
                self.scroll_by(dx=-event.y * C.SCROLL_STEP_PX)
            else:
                self.scroll_by(dy=-event.y * C.SCROLL_STEP_PX, dx=event.x * C.SCROLL_STEP_PX)
            return True
        if event.type == pygame.MOUSEBUTTONDOWN and event.button == 1:
            for name, rect in self._buttons.items():
                if rect.collidepoint(event.pos):
                    self.press(name)
            return True
        if event.type != pygame.KEYDOWN:
            return True
        key = event.key
        if key == pygame.K_ESCAPE:
            return False
        if key in self.KEYS:
            self.press(self.KEYS[key])
        elif key == pygame.K_l:
            self.show_lines = not self.show_lines
        elif key == pygame.K_z:
            self.set_zoom(self.zoom * C.ZOOM_STEP)
        elif key == pygame.K_x:
            self.set_zoom(self.zoom / C.ZOOM_STEP)
        elif key == pygame.K_f:
            self.follow = not self.follow
        return True

    def advance(self, steps):
        if not self.paused:
            self.t = min(self.end_time, self.t + steps * C.FIXED_STEP_S * self.speed)
            self.steps = [None] * len(self.views)

    def run(self, max_frames=None):
        """The main loop. Returns the average FPS (also printed)."""
        clock = pygame.time.Clock()
        started = time.perf_counter()
        last = started
        accumulator = 0.0
        self.frames = 0
        running = True
        while running:
            for event in pygame.event.get():
                running = self.handle(event) and running
            now = time.perf_counter()
            accumulator += min(C.MAX_FRAME_S, now - last)
            last = now
            steps = int(accumulator / C.FIXED_STEP_S)
            accumulator -= steps * C.FIXED_STEP_S
            self.advance(steps)
            self.render()
            pygame.display.flip()
            clock.tick(C.TARGET_FPS)
            if max_frames is not None and self.frames >= max_frames:
                break
        elapsed = time.perf_counter() - started
        fps = self.frames / elapsed if elapsed > 0 else 0.0
        print("Average FPS: {:.1f} ({} frames in {:.1f} s)".format(fps, self.frames, elapsed))
        pygame.quit()
        return fps
