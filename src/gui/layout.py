"""Geometry of one building on screen. Pure: no pygame.

Everything comes from the configuration: the floor range, the elevators and the
floors each one serves. Floor height shrinks to fit the area, down to
MIN_FLOOR_PX; below that the building scrolls (mouse wheel). Zoom (> 1) makes
floors taller than the fit, up to MAX_ZOOMED_FLOOR_PX. Many elevators shrink
the shafts down to SHAFT_MIN_W; past that the building scrolls sideways.

Screen x, left to right:  floor labels | wall | corridor (people, keypad) | shafts | wall
Screen y, top to bottom:  machine room | highest floor ... lowest floor
"""

from src.gui.constants import (
    FONT_MIN, LABEL_W, LOD_FLOOR_PX, MACHINE_ROOM_MAX_H, MACHINE_ROOM_MIN_H, MAX_FLOOR_PX,
    MAX_ZOOMED_FLOOR_PX, MIN_FLOOR_PX, PERSON_FLOOR_FRACTION, PERSON_SPACING, SHAFT_MAX_W,
    SHAFT_MIN_W, CORRIDOR_MIN_W, WALL_W,
)

# The corridor is at most this many floor heights wide.
CORRIDOR_MAX_FLOORS = 9
# The queue starts this many person widths left of the keypad, leaving room for
# the keypad message above it.
QUEUE_OFFSET = 2.4


def landing_doors(building):
    """{(elevator_id, floor)} where a landing door is drawn: only floors the elevator serves.

    Every other floor of the shaft is drawn as solid wall (for example E2's
    express zone 1..9 in the example configuration).
    """
    doors = set()
    for spec in building.elevators:
        for floor in building.floors.values:
            if spec.serves(floor):
                doors.add((spec.id, floor))
    return doors


def display_floors(layout, car_floor):
    """Floors whose landing display is drawn for one elevator.

    Full detail: every floor. Simplified: only the lobby and the car's current
    floor (its display floor), so small floors stay readable.
    """
    if layout.full_detail:
        return layout.floors
    floors = [car_floor]
    if layout.lobby_floor is not None and layout.lobby_floor != car_floor:
        floors.append(layout.lobby_floor)
    return floors


def _clamp(x, low, high):
    return max(low, min(high, x))


class Rect:
    """A plain rectangle (x, y, w, h) in float pixels."""

    def __init__(self, x, y, w, h):
        self.x, self.y, self.w, self.h = x, y, w, h

    @property
    def right(self):
        return self.x + self.w

    @property
    def bottom(self):
        return self.y + self.h

    @property
    def center_x(self):
        return self.x + self.w / 2.0

    def tuple(self):
        return (int(round(self.x)), int(round(self.y)), int(round(self.w)), int(round(self.h)))


class BuildingLayout:
    """Where every part of one building is drawn, inside area (x, y, w, h)."""

    def __init__(self, building, area, scroll=0.0, zoom=1.0, scroll_x=0.0):
        self.building = building
        self.area = Rect(*area)
        self.floors = list(building.floors.values)
        self.lowest = self.floors[0]
        self.highest = self.floors[-1]
        self.elevator_ids = [spec.id for spec in building.elevators]
        lobby = building.metadata.lobby_floor if building.metadata is not None else None
        self.lobby_floor = lobby

        rows = self.highest - self.lowest + 1
        self.rows = rows
        fit = self.area.h / (rows + 1.0)  # first guess: the machine room is about one floor high
        for _ in range(3):  # converge on the floor height that fits exactly
            machine_h = _clamp(fit * 1.1, MACHINE_ROOM_MIN_H, MACHINE_ROOM_MAX_H)
            fit = (self.area.h - machine_h - 2) / (rows + 0.08)
        base = _clamp(fit, MIN_FLOOR_PX, MAX_FLOOR_PX)
        # zoom 1 = fit; zooming in makes floors taller and the building scrolls.
        self.zoom = max(1.0, zoom)
        self.floor_h = min(base * self.zoom, max(base, MAX_ZOOMED_FLOOR_PX))
        self.machine_h = _clamp(self.floor_h * 1.1, MACHINE_ROOM_MIN_H, MACHINE_ROOM_MAX_H)
        self.slab_h = max(2.0, self.floor_h * 0.08)
        self.content_h = self.machine_h + rows * self.floor_h + self.slab_h
        self.max_scroll = max(0.0, self.content_h - self.area.h)
        self.scroll = _clamp(scroll, 0.0, self.max_scroll)
        self.full_detail = self.floor_h >= LOD_FLOOR_PX

        self.top = self.area.y - self.scroll
        self.machine_bottom = self.top + self.machine_h
        self.ground = self.machine_bottom + rows * self.floor_h  # top of the lowest slab

        n = len(self.elevator_ids)
        # A wide area does not stretch the corridor: the building is capped and centered.
        widest = LABEL_W + 2 * WALL_W + n * (SHAFT_MAX_W * 1.1) + CORRIDOR_MAX_FLOORS * self.floor_h
        width = min(self.area.w, widest)
        inner_w = width - LABEL_W - 2 * WALL_W
        shaft = _clamp(inner_w * 0.42 / n, SHAFT_MIN_W, SHAFT_MAX_W)
        self.gap = max(3.0, shaft * 0.08)
        room = (inner_w - CORRIDOR_MIN_W - (n - 1) * self.gap) / n
        self.shaft_w = max(SHAFT_MIN_W, min(shaft, room))
        shafts_w = n * self.shaft_w + (n - 1) * self.gap
        # Many elevators: shafts stop at SHAFT_MIN_W and the building scrolls sideways.
        needed = LABEL_W + 2 * WALL_W + CORRIDOR_MIN_W + shafts_w + 4
        width = max(width, needed)
        self.content_w = width
        self.max_scroll_x = max(0.0, width - self.area.w)
        self.scroll_x = _clamp(scroll_x, 0.0, self.max_scroll_x)
        self.label_x = self.area.x + max(0.0, (self.area.w - width) / 2.0) - self.scroll_x
        self.inner_x = self.label_x + LABEL_W + WALL_W
        self.inner_w = width - LABEL_W - 2 * WALL_W
        self.shafts_x = self.inner_x + self.inner_w - shafts_w - 4
        self.corridor_x = self.inner_x
        self.corridor_w = self.shafts_x - self.inner_x

        self.person_h = self.floor_h * PERSON_FLOOR_FRACTION
        self.person_w = self.person_h * 0.75
        self.person_gap = self.person_w * PERSON_SPACING
        # Building text: at least FONT_MIN, larger with taller floors.
        self.font_px = max(FONT_MIN, min(26, int(self.floor_h * 0.38)))
        self.keypad_w = max(8.0, self.floor_h * 0.22)
        self.keypad_h = max(10.0, self.floor_h * 0.32)
        self.keypad_x = self.shafts_x - self.keypad_w - max(4.0, self.floor_h * 0.12)
        queue_w = self.keypad_x - self.corridor_x - self.person_w * QUEUE_OFFSET
        self.queue_capacity = max(1, int(queue_w // self.person_gap))

    # ---- vertical ----

    def floor_bottom(self, floor):
        """y of the top of the slab under floor (floor may be fractional, for the car)."""
        return self.ground - (floor - self.lowest) * self.floor_h

    def scroll_to_center(self, floor):
        """The scroll that puts floor (may be fractional) in the middle of the area."""
        center = self.machine_h + (self.highest - floor + 0.5) * self.floor_h
        return _clamp(center - self.area.h / 2.0, 0.0, self.max_scroll)

    def floor_rect(self, floor):
        bottom = self.floor_bottom(floor)
        return Rect(self.inner_x, bottom - self.floor_h + self.slab_h, self.inner_w,
                    self.floor_h - self.slab_h)

    def visible(self, y_top, y_bottom):
        return y_bottom >= self.area.y and y_top <= self.area.bottom

    # ---- shafts ----

    def shaft_rect(self, index):
        x = self.shafts_x + index * (self.shaft_w + self.gap)
        return Rect(x, self.machine_bottom, self.shaft_w, self.ground - self.machine_bottom)

    def opening(self, index, floor):
        """The landing door opening of shaft index at floor (doors and car share it)."""
        shaft = self.shaft_rect(index)
        w = shaft.w * 0.64
        h = (self.floor_h - self.slab_h) * 0.66
        return Rect(shaft.x + shaft.w * 0.07, self.floor_bottom(floor) - h, w, h)

    def display_rect(self, index, floor):
        opening = self.opening(index, floor)
        h = max(FONT_MIN * 0.95, (self.floor_h - self.slab_h) * 0.2)
        w = min(opening.w, max(30.0, h * 2.8))
        return Rect(opening.center_x - w / 2.0, opening.y - h - max(1.0, self.floor_h * 0.04), w, h)

    def car_rect(self, index, position):
        """The car at a (fractional) floor position: its doors line up with the opening."""
        opening = self.opening(index, position)
        frame = max(2.0, opening.w * 0.06)
        roof = max(3.0, self.floor_h * 0.08)
        return Rect(opening.x - frame, opening.y - roof, opening.w + 2 * frame, opening.h + roof)

    def counterweight_rect(self, index, counterweight_fraction):
        """The counterweight, in the strip at the shaft's right side.

        Its travel mirrors the car's: fraction 0 at the bottom, 1 at the top.
        """
        shaft = self.shaft_rect(index)
        w = shaft.w * 0.14
        h = max(10.0, self.floor_h * 0.9)
        top_y = shaft.y + 4.0
        bottom_y = shaft.bottom - h - 2.0
        y = bottom_y - counterweight_fraction * (bottom_y - top_y)
        return Rect(shaft.x + shaft.w * 0.80, y, w, h)

    def pulley(self, index):
        """(center x, center y, radius) of the shaft's pulley in the machine room."""
        shaft = self.shaft_rect(index)
        r = min(self.machine_h * 0.36, shaft.w * 0.3)
        return shaft.x + shaft.w * 0.55, self.top + self.machine_h * 0.5, r

    # ---- corridor ----

    def queue_x(self, slot):
        """x of the center of waiting slot (0 = nearest the shafts)."""
        return self.keypad_x - self.person_w * QUEUE_OFFSET - (slot + 0.5) * self.person_gap

    def exit_x(self):
        """Where a passenger leaving a car has walked to when the fade ends."""
        return self.corridor_x + self.person_w
