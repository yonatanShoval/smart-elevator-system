"""Drawing of passengers: waiting with a speech bubble, walking, riding, leaving.

Bubble color by waiting time (simulated seconds): neutral below WAIT_AMBER_S,
amber from WAIT_AMBER_S, red from WAIT_RED_S. The walking frame follows the
distance walked, so the step rhythm looks the same at any speed.
"""

import pygame

from src.gui import constants as C
from src.gui.sprites import WALK_FRAMES
from src.gui.view_model import BOARDING, EXITING


def bubble_color(wait_s):
    if wait_s >= C.WAIT_RED_S:
        return C.BUBBLE_RED
    if wait_s >= C.WAIT_AMBER_S:
        return C.BUBBLE_AMBER
    return C.BUBBLE_NEUTRAL


def _walk_pose(distance, step_px):
    return "walk{}".format(int(abs(distance) / max(1.0, step_px)) % WALK_FRAMES)


def draw_riders(surface, inner, e, sprites, text, rider_h):
    """Passengers standing in the car; '+N' when more than fit."""
    if not e.riders:
        return
    w = rider_h * 0.62
    fit = max(1, int((inner.w - 2) // w))
    shown = e.riders if len(e.riders) <= fit else e.riders[:fit - 1]
    clip = surface.get_clip()
    surface.set_clip(inner.clip(clip))
    for k, p in enumerate(shown):
        x = inner.x + w * (k + 0.5) + 1
        sprites.draw(surface, p.character, "idle", rider_h, x, inner.bottom)
    surface.set_clip(clip)
    if len(shown) < len(e.riders):
        size = max(C.FONT_MIN, rider_h * 0.5)
        label = text.render("+{}".format(len(e.riders) - len(shown)), size, C.LOAD_TEXT)
        surface.blit(label, label.get_rect(midright=(inner.right - 2, inner.centery)))


def draw_people(surface, L, frame, building, sprites, text, color, show_lines, rider_h):
    index_of = dict((spec.id, i) for i, spec in enumerate(building.elevators))
    car_center = {}
    for spec in building.elevators:
        car = L.car_rect(index_of[spec.id], frame.elevators[spec.id].position)
        car_center[spec.id] = (car.center_x, car.y + car.h / 2.0)
    size = L.font_px
    lines = []
    for floor, waiting in frame.waiting.items():
        bottom = L.floor_bottom(floor)
        if not L.visible(bottom - L.floor_h, bottom):
            continue
        shown = waiting if len(waiting) <= L.queue_capacity else waiting[:L.queue_capacity - 1]
        for k, (p, wait_s, assigned) in enumerate(shown):
            x = L.queue_x(k)
            top = sprites.draw(surface, p.character, "idle", L.person_h, x, bottom)
            _bubble(surface, text, str(p.dst), size, bubble_color(wait_s), x + L.person_w * 0.35, top)
            if show_lines and assigned is not None:
                lines.append(((x, top + L.person_h * 0.3), car_center[assigned]))
        if len(shown) < len(waiting):
            x = L.queue_x(len(shown))
            label = text.render("+{}".format(len(waiting) - len(shown)), size, C.PANEL_TEXT)
            surface.blit(label, label.get_rect(midbottom=(int(x), int(bottom - L.person_h * 0.3))))
    for floor, count in frame.full_marks.items():
        bottom = L.floor_bottom(floor)
        label = text.render("FULL", size, C.FULL_MARK)
        surface.blit(label, label.get_rect(bottomright=(int(L.keypad_x - 2), int(bottom - L.floor_h * 0.62))))
    for walker in frame.walkers:
        _draw_walker(surface, L, walker, index_of, sprites)
    for start, end in lines:
        _dashed_line(surface, color, start, end, max(4, int(L.floor_h * 0.15)))


def _draw_walker(surface, L, walker, index_of, sprites):
    index = index_of[walker.elevator_id]
    bottom = L.floor_bottom(walker.floor)
    if not L.visible(bottom - L.floor_h, bottom):
        return
    car_x = L.opening(index, walker.floor).center_x
    queue_x = L.queue_x(0)
    step = L.person_w * 0.3
    if walker.kind == BOARDING:
        x = queue_x + (car_x - queue_x) * walker.progress
        sprites.draw(surface, walker.passenger.character, _walk_pose(x - queue_x, step),
                     L.person_h, x, bottom)
        return
    if walker.kind == EXITING:
        x = queue_x + (L.exit_x() - queue_x) * walker.progress
        alpha = int(255 * (1.0 - walker.progress))
    else:
        x = car_x + (queue_x - car_x) * walker.progress
        alpha = 255
    sprites.draw(surface, walker.passenger.character, _walk_pose(car_x - x, step),
                 L.person_h, x, bottom, flip=True, alpha=alpha)


def _bubble(surface, text, label, size, fill, x, head_top):
    """A small speech bubble with the destination floor, up and right of the head."""
    rendered = text.render(label, size, C.BUBBLE_TEXT)
    box = rendered.get_rect()
    box.inflate_ip(6, 2)
    box.bottomleft = (int(x), int(head_top + box.h * 0.35))
    tail = [(box.x + 2, box.bottom - 1), (box.x + 7, box.bottom - 1), (box.x - 1, box.bottom + 4)]
    pygame.draw.polygon(surface, fill, tail)
    pygame.draw.rect(surface, fill, box, border_radius=4)
    pygame.draw.rect(surface, C.BUBBLE_BORDER, box, 1, border_radius=4)
    surface.blit(rendered, rendered.get_rect(center=box.center))


def _dashed_line(surface, color, start, end, dash):
    x0, y0 = start
    x1, y1 = end
    length = ((x1 - x0) ** 2 + (y1 - y0) ** 2) ** 0.5
    if length < 1:
        return
    n = int(length // dash)
    for k in range(0, n, 2):
        a = k / float(n) if n else 0
        b = min(1.0, (k + 1) / float(n)) if n else 1
        pygame.draw.line(surface, color, (int(x0 + (x1 - x0) * a), int(y0 + (y1 - y0) * a)),
                         (int(x0 + (x1 - x0) * b), int(y0 + (y1 - y0) * b)), 1)
