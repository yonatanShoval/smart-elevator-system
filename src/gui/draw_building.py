"""Drawing of one building: walls, floors, shafts, landings, displays and keypads.

BuildingRenderer draws into its own canvas (the building's area), with a layout
at the canvas origin. Everything that does not change over time (walls, floor
bands, slabs, labels, rails, solid shaft walls, closed landing doors, keypad
bodies) is drawn once into a cached static layer; only the moving parts are
drawn every frame.

Draw order per frame:
    static layer -> pulleys, cables, counterweights -> cars (seen through the
    cut-away front) -> the landing doors of each stopped car, over it, opening
    in sync with its car doors -> floor displays -> people -> keypad screens.
"""

import math

import pygame

from src.gui import constants as C
from src.gui import draw_elevator, draw_people
from src.gui.layout import BuildingLayout, display_floors, landing_doors


def ipt(x, y):
    return int(round(x)), int(round(y))


class BuildingRenderer:
    """Draws one building for a ViewModel frame."""

    def __init__(self, building, color, sprites, text):
        self.building = building
        self.color = color
        self.sprites = sprites
        self.text = text
        self.doors = landing_doors(building)
        self.canvas = None
        self.layout = None
        self._static = None
        self._static_key = None

    def set_area(self, size, scroll, zoom=1.0, scroll_x=0.0):
        """Recompute the layout for a canvas of this size; returns the layout."""
        w, h = int(size[0]), int(size[1])
        if self.canvas is None or self.canvas.get_size() != (w, h):
            self.canvas = pygame.Surface((max(1, w), max(1, h)))
        self.layout = BuildingLayout(self.building, (0, 0, w, h), scroll, zoom, scroll_x)
        key = (w, h, round(self.layout.scroll, 2), round(self.layout.floor_h, 3),
               round(self.layout.scroll_x, 2))
        if key != self._static_key:
            self._static = self._draw_static()
            self._static_key = key
            heights = (self.layout.person_h, self._rider_h())
            self.sprites.prepare(heights)
        return self.layout

    def _rider_h(self):
        opening = self.layout.opening(0, self.layout.lowest)
        return opening.h * 0.78

    # ---- static layer ----

    def _draw_static(self):
        L = self.layout
        surface = pygame.Surface(self.canvas.get_size())
        surface.fill(C.BACKGROUND)
        # Floor bands, slabs and labels.
        for floor in L.floors:
            band = L.floor_rect(floor)
            if not L.visible(band.y - L.slab_h, band.bottom + L.slab_h):
                continue
            if floor == L.lobby_floor:
                color = C.LOBBY_COLOR
            elif floor < 0:
                color = C.BASEMENT_COLOR
            else:
                color = C.FLOOR_COLOR if floor % 2 == 0 else C.FLOOR_ALT_COLOR
            pygame.draw.rect(surface, color, band.tuple())
            slab_y = L.floor_bottom(floor)
            pygame.draw.rect(surface, C.SLAB, (int(L.inner_x), int(slab_y), int(L.inner_w) + 1,
                                               int(math.ceil(L.slab_h))))
            pygame.draw.line(surface, C.SLAB_TOP, ipt(L.inner_x, slab_y),
                             ipt(L.inner_x + L.inner_w, slab_y))
            label_color = C.LOBBY_LABEL if floor == L.lobby_floor else C.FLOOR_LABEL
            size = max(C.FONT_MIN, min(28, L.floor_h * 0.5))
            self.text.draw(surface, str(floor), size, label_color,
                           (L.label_x + C.LABEL_W - 4, band.y + band.h / 2), "midright")
        # Top slab (under the machine room) and outer walls.
        top_slab = L.floor_bottom(L.highest + 1)
        pygame.draw.rect(surface, C.SLAB, (int(L.inner_x), int(top_slab), int(L.inner_w) + 1,
                                           int(math.ceil(L.slab_h))))
        self._draw_machine_room(surface)
        wall_top = int(L.top)
        wall_h = int(L.ground + L.slab_h - L.top) + 1
        pygame.draw.rect(surface, C.OUTER_WALL, (int(L.inner_x - C.WALL_W), wall_top, C.WALL_W, wall_h))
        pygame.draw.rect(surface, C.OUTER_WALL, (int(L.inner_x + L.inner_w), wall_top, C.WALL_W, wall_h))
        pygame.draw.rect(surface, C.OUTER_WALL, (int(L.inner_x - C.WALL_W), int(L.ground + L.slab_h),
                                                 int(L.inner_w + 2 * C.WALL_W), C.WALL_W))
        # Shafts: dark, two guide rails; solid wall where the elevator does not stop;
        # a closed landing door where it does.
        for index, spec in enumerate(self.building.elevators):
            shaft = L.shaft_rect(index)
            pygame.draw.rect(surface, C.SHAFT, shaft.tuple())
            for fx in (0.03, 0.75):
                x = shaft.x + shaft.w * fx
                pygame.draw.line(surface, C.RAIL, ipt(x, shaft.y), ipt(x, shaft.bottom), 2)
            for floor in L.floors:
                opening = L.opening(index, floor)
                if not L.visible(opening.y - L.floor_h, opening.bottom):
                    continue
                if (spec.id, floor) in self.doors:
                    draw_landing_frame(surface, opening, L.full_detail)
                    draw_landing_doors(surface, opening, 0.0, L.full_detail)
                else:
                    draw_solid_wall(surface, L, index, floor)
            # Keypads (destination dispatch panels) only exist where some elevator stops.
        for floor in L.floors:
            if any((spec.id, floor) in self.doors for spec in self.building.elevators):
                draw_keypad_body(surface, L, floor)
        return surface

    def _draw_machine_room(self, surface):
        L = self.layout
        room = pygame.Rect(int(L.inner_x - C.WALL_W), int(L.top), int(L.inner_w + 2 * C.WALL_W),
                           int(L.machine_h))
        pygame.draw.rect(surface, C.MACHINE_ROOM, room)
        pygame.draw.line(surface, C.MACHINE_ROOM_LINE, room.topleft, room.topright, 2)
        for index in range(len(self.building.elevators)):
            cx, cy, r = L.pulley(index)
            motor = pygame.Rect(0, 0, int(r * 1.5), int(r * 1.3))
            motor.midleft = ipt(cx + r * 1.35, cy + r * 0.2)
            pygame.draw.rect(surface, C.MOTOR, motor, border_radius=3)
            pygame.draw.rect(surface, C.MOTOR_DARK, motor, 1, border_radius=3)
            pygame.draw.line(surface, C.MOTOR_DARK, ipt(cx, cy), motor.midleft, max(2, int(r * 0.25)))

    # ---- per frame ----

    def draw(self, frame, show_lines):
        L = self.layout
        canvas = self.canvas
        canvas.blit(self._static, (0, 0))
        specs = self.building.elevators
        for index, spec in enumerate(specs):
            draw_elevator.draw_hoist(canvas, L, index, frame.elevators[spec.id])
        for index, spec in enumerate(specs):
            e = frame.elevators[spec.id]
            draw_elevator.draw_car(canvas, L, index, e, self.color, self.sprites, self.text,
                                   self._rider_h())
            resting = self._resting_floor(e)
            if resting is not None and (spec.id, resting) in self.doors:
                opening = L.opening(index, resting)
                draw_landing_doors(canvas, opening, e.openness, L.full_detail)
        for index, spec in enumerate(specs):
            e = frame.elevators[spec.id]
            for floor in display_floors(L, e.display_floor):
                if (spec.id, floor) in self.doors:
                    draw_display(canvas, L, index, floor, e, self.text)
        for index, spec in enumerate(specs):
            draw_elevator.draw_load(canvas, L, index, frame.elevators[spec.id], self.text)
        draw_people.draw_people(canvas, L, frame, self.building, self.sprites, self.text,
                                self.color, show_lines, self._rider_h())
        for floor in L.floors:  # after the people, so a speech bubble never hides it
            message = frame.keypads.get(floor)
            if message is not None:
                draw_keypad_message(canvas, L, floor, message, self.color, self.text)
        return canvas

    @staticmethod
    def _resting_floor(e):
        """The floor a stopped car stands at (its landing doors are drawn over it), or None."""
        if e.stop_floor is not None:
            return e.stop_floor
        if not e.moving and abs(e.position - round(e.position)) < 1e-6:
            return int(round(e.position))
        return None


# ---- landing parts ----

def draw_landing_frame(surface, opening, full_detail):
    """Door jamb (frame) around the opening, and the sill."""
    t = max(2, int(opening.w * 0.07))
    outer = pygame.Rect(int(opening.x) - t, int(opening.y) - t, int(opening.w) + 2 * t,
                        int(opening.h) + t)
    pygame.draw.rect(surface, C.JAMB, outer)
    pygame.draw.rect(surface, C.JAMB_DARK, outer, 1)
    pygame.draw.rect(surface, C.SHAFT, opening.tuple())


def draw_landing_doors(surface, opening, openness, full_detail):
    """The landing doors: the same panels as the car doors, plus the sill."""
    draw_elevator.draw_door_panels(surface, opening, openness, full_detail)
    x, y, w, h = opening.tuple()
    pygame.draw.line(surface, C.JAMB_DARK, (x, y + h - 1), (x + w, y + h - 1))


def draw_solid_wall(surface, L, index, floor):
    """A floor the elevator does not serve: solid shaft wall, no landing door."""
    shaft = L.shaft_rect(index)
    top = L.floor_bottom(floor) - L.floor_h + L.slab_h
    rect = pygame.Rect(int(shaft.x), int(top), int(shaft.w * 0.76), int(L.floor_h - L.slab_h) + 1)
    pygame.draw.rect(surface, C.SHAFT_SOLID_WALL, rect)
    step = max(6, int(L.floor_h * 0.3))
    clip = surface.get_clip()
    surface.set_clip(rect.clip(clip) if clip else rect)
    for k in range(-rect.h, rect.w, step):
        pygame.draw.line(surface, C.SHAFT_SOLID_HATCH, (rect.x + k, rect.bottom),
                         (rect.x + k + rect.h, rect.y))
    surface.set_clip(clip)


def draw_display(surface, L, index, floor, e, text):
    """Digital floor display above a landing door: car floor and direction, green on dark."""
    rect = L.display_rect(index, floor)
    if not L.visible(rect.y, rect.bottom):
        return
    r = pygame.Rect(rect.tuple())
    pygame.draw.rect(surface, C.DISPLAY_BG, r, border_radius=2)
    size = max(C.FONT_MIN, r.h * 1.1)
    label = text.render(str(e.display_floor), size, C.DISPLAY_TEXT)
    gap = max(2, r.h // 4)
    a = max(2, r.h // 3)
    total = label.get_width() + gap + a * 2
    x0 = r.centerx - total // 2
    surface.blit(label, label.get_rect(midleft=(x0, r.centery + 1)))
    ax = x0 + label.get_width() + gap + a
    cy = r.centery
    if e.direction > 0:
        pygame.draw.polygon(surface, C.DISPLAY_TEXT, [(ax - a, cy + a // 2 + 1), (ax + a, cy + a // 2 + 1),
                                                      (ax, cy - a)])
    elif e.direction < 0:
        pygame.draw.polygon(surface, C.DISPLAY_TEXT, [(ax - a, cy - a // 2 - 1), (ax + a, cy - a // 2 - 1),
                                                      (ax, cy + a)])
    else:
        pygame.draw.circle(surface, C.DISPLAY_TEXT, (ax, cy), max(1, a // 2))


def keypad_rect(L, floor):
    bottom = L.floor_bottom(floor)
    y = bottom - (L.floor_h - L.slab_h) * 0.72
    return pygame.Rect(int(L.keypad_x), int(y), int(L.keypad_w), int(L.keypad_h))


def draw_keypad_body(surface, L, floor):
    """Destination dispatch keypad: a panel with a screen (no up/down buttons)."""
    r = keypad_rect(L, floor)
    pygame.draw.rect(surface, C.KEYPAD_BODY, r, border_radius=2)
    screen = r.inflate(-max(2, r.w // 4), -max(2, r.h // 2))
    screen.top = r.top + max(1, r.h // 8)
    pygame.draw.rect(surface, C.KEYPAD_SCREEN, screen)
    if r.h >= 14:
        for k in range(3):
            y = screen.bottom + 2 + k * max(2, (r.bottom - screen.bottom - 3) // 3)
            pygame.draw.line(surface, C.KEYPAD_TEXT, (r.x + 2, y), (r.right - 3, y))


def draw_keypad_message(surface, L, floor, message, color, text):
    """The keypad screen lights up, and a label next to it shows 'E2 > 14'."""
    elevator_id, dst = message
    r = keypad_rect(L, floor)
    screen = r.inflate(-max(2, r.w // 4), -max(2, r.h // 2))
    screen.top = r.top + max(1, r.h // 8)
    pygame.draw.rect(surface, C.KEYPAD_ACTIVE, screen)
    size = L.font_px
    left = text.render(elevator_id, size, C.KEYPAD_TEXT)
    right = text.render(str(dst), size, C.KEYPAD_TEXT)
    arrow = max(3, left.get_height() // 3)
    pad = 3
    w = left.get_width() + right.get_width() + arrow * 2 + pad * 4
    h = left.get_height() + 2
    box = pygame.Rect(0, 0, w, h)
    box.bottomright = (r.right, r.top - 1)
    pygame.draw.rect(surface, C.KEYPAD_SCREEN, box, border_radius=3)
    pygame.draw.rect(surface, color, box, 1, border_radius=3)
    x = box.x + pad
    surface.blit(left, (x, box.y + 1))
    x += left.get_width() + pad
    cy = box.centery
    pygame.draw.polygon(surface, C.KEYPAD_ACTIVE, [(x, cy - arrow), (x, cy + arrow), (x + arrow * 2 - 1, cy)])
    x += arrow * 2 + pad
    surface.blit(right, (x, box.y + 1))
