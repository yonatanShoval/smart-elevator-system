"""Drawing of one elevator: pulley, hoist cables, counterweight, car and car doors.

Every moving part follows the ElevatorFrame (view_model.py):

    car y            -- layout.car_rect(position): position from spec.motion_at
    pulley rotation  -- pulley_angle = position * PULLEY_RAD_PER_FLOOR, so it turns
                        at a speed proportional to the car's speed, and stops with it
    counterweight    -- counterweight_fraction = 1 - car_fraction: opposite to the car
    car doors        -- openness, eased, from door_open_s / door_close_s
"""

import math

import pygame

from src.gui import constants as C
from src.gui import draw_people


def ipt(x, y):
    return int(round(x)), int(round(y))


def draw_door_panels(surface, rect, openness, full_detail):
    """Two brushed-steel panels sliding apart from a center seam (0 closed .. 1 open)."""
    x, y, w, h = rect.tuple()
    half = w / 2.0
    panel_w = half * (1.0 - openness)
    if panel_w < 0.5:
        return
    for side in (0, 1):
        left = x if side == 0 else int(x + w - panel_w)
        panel = pygame.Rect(left, y, int(math.ceil(panel_w)), h)
        pygame.draw.rect(surface, C.DOOR_STEEL, panel)
        pygame.draw.line(surface, C.DOOR_STEEL_DARK, panel.topleft, panel.bottomleft)
        pygame.draw.line(surface, C.DOOR_STEEL_DARK, panel.topright, panel.bottomright)
        if full_detail and panel.w > 6:
            stripe_x = panel.x + panel.w * (0.3 if side == 0 else 0.62)
            pygame.draw.line(surface, C.DOOR_HIGHLIGHT, ipt(stripe_x, panel.y + 2),
                             ipt(stripe_x, panel.bottom - 3), max(1, int(panel.w * 0.12)))
    if openness <= 0.0:
        pygame.draw.line(surface, C.DOOR_SEAM, ipt(x + half, y), ipt(x + half, y + h - 1))


def draw_hoist(surface, L, index, e):
    """Pulley (rotating), motor shaft, double hoist cable to the car roof, counterweight."""
    car = L.car_rect(index, e.position)
    cw = L.counterweight_rect(index, e.counterweight_fraction)
    cx, cy, r = L.pulley(index)
    car_cx = car.center_x
    # Double cable from the pulley down to the car roof; one cable over to the counterweight.
    for dx in (-2, 2):
        pygame.draw.line(surface, C.CABLE_LIGHT, ipt(car_cx + dx, cy), ipt(car_cx + dx, car.y), 1)
    cw_cx = cw.center_x
    pygame.draw.line(surface, C.CABLE_LIGHT, ipt(cw_cx - 1, cy), ipt(cw_cx - 1, cw.y), 1)
    pygame.draw.line(surface, C.CABLE_LIGHT, ipt(cw_cx + 1, cy), ipt(cw_cx + 1, cw.y), 1)
    # Rope over the pulley top, between the two hanging sides.
    pygame.draw.line(surface, C.CABLE_LIGHT, ipt(car_cx, cy - r * 0.95), ipt(cw_cx, cy - r * 0.95), 2)
    # Counterweight: stacked plates in a frame.
    rect = pygame.Rect(cw.tuple())
    pygame.draw.rect(surface, C.COUNTERWEIGHT, rect)
    plates = max(2, rect.h // 6)
    for k in range(1, plates):
        y = rect.y + k * rect.h // plates
        pygame.draw.line(surface, C.COUNTERWEIGHT_LINE, (rect.x, y), (rect.right - 1, y))
    pygame.draw.rect(surface, C.COUNTERWEIGHT_LINE, rect, 1)
    # Pulley with spokes at the current angle.
    pygame.draw.circle(surface, C.PULLEY, ipt(cx, cy), int(r))
    pygame.draw.circle(surface, C.PULLEY_HUB, ipt(cx, cy), int(r), max(1, int(r * 0.12)))
    for k in range(4):
        a = e.pulley_angle + k * math.pi / 2
        pygame.draw.line(surface, C.PULLEY_HUB, ipt(cx, cy),
                         ipt(cx + math.cos(a) * r * 0.85, cy + math.sin(a) * r * 0.85),
                         max(1, int(r * 0.12)))
    pygame.draw.circle(surface, C.PULLEY_HUB, ipt(cx, cy), max(2, int(r * 0.22)))


def draw_car(surface, L, index, e, color, sprites, text, rider_h):
    """Car roof, steel frame in the algorithm color, lit interior, riders and car doors."""
    car = L.car_rect(index, e.position)
    opening = L.opening(index, e.position)
    if not L.visible(car.y, car.bottom):
        return
    outer = pygame.Rect(car.tuple())
    pygame.draw.rect(surface, C.CAR_FRAME, outer)
    roof_h = max(3, int(opening.y - car.y))
    roof = pygame.Rect(outer.x, outer.y, outer.w, roof_h)
    pygame.draw.rect(surface, C.CAR_ROOF, roof)
    pygame.draw.rect(surface, color, (roof.x, roof.bottom - max(2, roof_h // 3), roof.w, max(2, roof_h // 3)))
    pygame.draw.rect(surface, color, outer, max(1, int(L.floor_h * 0.035)))
    inner = pygame.Rect(opening.tuple())
    pygame.draw.rect(surface, C.CAR_INTERIOR, inner)
    light_h = max(1, inner.h // 14)
    pygame.draw.rect(surface, C.CAR_LIGHT, (inner.x + inner.w // 6, inner.y + 1, inner.w * 2 // 3, light_h))
    if L.full_detail:
        mirror = pygame.Rect(0, 0, int(inner.w * 0.5), int(inner.h * 0.55))
        mirror.midtop = (inner.centerx, inner.y + light_h + max(2, inner.h // 12))
        pygame.draw.rect(surface, C.CAR_MIRROR, mirror)
        pygame.draw.line(surface, C.CAR_MIRROR_SHINE, (mirror.x + mirror.w // 5, mirror.bottom - 2),
                         (mirror.x + mirror.w // 2, mirror.y + 2), max(1, mirror.w // 10))
        rail_y = inner.y + int(inner.h * 0.6)
        pygame.draw.line(surface, C.CAR_HANDRAIL, (inner.x + 2, rail_y), (inner.right - 3, rail_y),
                         max(2, inner.h // 30))
    draw_people.draw_riders(surface, inner, e, sprites, text, rider_h)
    draw_door_panels(surface, opening, e.openness, L.full_detail)


def draw_load(surface, L, index, e, text):
    """'persons/capacity' right of the car (the simulator's count, from the rows).

    Beside the car, not above it, so it never covers the floor display.
    """
    car = L.car_rect(index, e.position)
    if not L.visible(car.y - 20, car.bottom):
        return
    size = L.font_px
    label = text.render("{}/{}".format(e.persons, e.capacity), size, C.LOAD_TEXT)
    box = label.get_rect()
    box.inflate_ip(4, 0)
    box.midleft = (int(car.right) + 2, int(car.y + car.h * 0.35))
    pygame.draw.rect(surface, (255, 255, 255), box, border_radius=3)
    surface.blit(label, label.get_rect(center=box.center))
