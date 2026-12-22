"""Top bar, key hints, score panels, the leader's crown and the final summary overlay."""

import pygame

from src.gui import constants as C

# (header, metric path, format): the same metrics as python -m src.simulator.
SUMMARY_COLUMNS = (
    ("Passengers", ("passengers",), "n"),
    ("Full car", ("full_car_events",), "n"),
    ("Wait mean", ("waiting_s", "mean"), "s"),
    ("Wait p95", ("waiting_s", "p95"), "s"),
    ("Wait max", ("waiting_s", "max"), "s"),
    ("Travel mean", ("travel_s", "mean"), "s"),
    ("Total mean", ("total_s", "mean"), "s"),
    ("Total p95", ("total_s", "p95"), "s"),
    ("Total max", ("total_s", "max"), "s"),
    ("J", ("objective_j_s",), "s"),
)


def metric(metrics, path):
    for key in path:
        if metrics is None:
            return None
        metrics = metrics[key]
    return metrics


def format_metric(value, kind):
    if value is None:
        return "-"
    if kind == "n":
        return str(int(value))
    return "{:.2f}".format(value)


def seconds(value):
    return "-" if value is None else "{:.1f} s".format(value)


def draw_top_bar(surface, text, t, speed, paused, mode, config_name, warning):
    w = surface.get_width()
    pygame.draw.rect(surface, C.TOP_BAR, (0, 0, w, C.TOP_BAR_H))
    y = C.TOP_BAR_H // 2
    clock = "t = {:.1f} s".format(t)
    parts = [clock, "speed x{:g}".format(speed) + ("  (paused)" if paused else ""),
             "mode: {}".format(mode), "config: {}".format(config_name)]
    x = C.MARGIN
    for part in parts:
        rect = text.draw(surface, part, C.FONT_TOP_BAR, C.TOP_BAR_TEXT, (x, y), "midleft")
        x = rect.right + 28
    if warning:
        text.draw(surface, warning, C.FONT_TOP_BAR, C.TOP_BAR_WARNING, (w - C.MARGIN, y), "midright")


def draw_scrollbars(surface, area, layout):
    """Thin scrollbars on a building that does not fit (vertical, and sideways)."""
    if layout.max_scroll > 0:
        track = pygame.Rect(area.right - 6, area.y + 2, 4, area.h - 4)
        thumb_h = max(16, int(track.h * area.h / layout.content_h))
        y = track.y + int((track.h - thumb_h) * layout.scroll / layout.max_scroll)
        pygame.draw.rect(surface, C.PROGRESS_BG, track, border_radius=2)
        pygame.draw.rect(surface, C.PANEL_MUTED, (track.x, y, track.w, thumb_h), border_radius=2)
    if layout.max_scroll_x > 0:
        track = pygame.Rect(area.x + 2, area.bottom - 6, area.w - 12, 4)
        thumb_w = max(16, int(track.w * area.w / layout.content_w))
        x = track.x + int((track.w - thumb_w) * layout.scroll_x / layout.max_scroll_x)
        pygame.draw.rect(surface, C.PROGRESS_BG, track, border_radius=2)
        pygame.draw.rect(surface, C.PANEL_MUTED, (x, track.y, thumb_w, track.h), border_radius=2)


BUTTONS = (("play", "Pause"), ("slower", "Slower"), ("faster", "Faster"),
           ("step", "Step"), ("restart", "Restart"))


def button_rects(surface, text):
    """{name: Rect} of the buttons in the bottom bar (they never cover a building)."""
    w, h = surface.get_size()
    font = text.font(C.FONT_BUTTON)
    widest = max(font.size(label)[0] for _, label in BUTTONS + (("play", "Play"),))
    rects = {}
    x = C.MARGIN
    y = h - C.BOTTOM_BAR_H + (C.BOTTOM_BAR_H - C.BUTTON_H) // 2
    for name, label in BUTTONS:
        bw = (widest if name == "play" else font.size(label)[0]) + 20
        rects[name] = pygame.Rect(x, y, bw, C.BUTTON_H)
        x += bw + 6
    return rects


def draw_bottom_bar(surface, text, paused, speed, can_step, mouse):
    """Clickable buttons, the speed label, and the key hints (when there is room)."""
    w, h = surface.get_size()
    pygame.draw.rect(surface, C.BOTTOM_BAR, (0, h - C.BOTTOM_BAR_H, w, C.BOTTOM_BAR_H))
    rects = button_rects(surface, text)
    for name, label in BUTTONS:
        rect = rects[name]
        if name == "play":
            label = "Play" if paused else "Pause"
        enabled = can_step if name == "step" else True
        fill = C.BUTTON_HOVER if enabled and rect.collidepoint(mouse) else C.BUTTON
        pygame.draw.rect(surface, fill, rect, border_radius=6)
        pygame.draw.rect(surface, C.BUTTON_BORDER, rect, 1, border_radius=6)
        color = C.BUTTON_TEXT if enabled else C.BUTTON_DISABLED_TEXT
        text.draw(surface, label, C.FONT_BUTTON, color, rect.center, "center")
    last = rects[BUTTONS[-1][0]]
    speed_rect = text.draw(surface, "Speed x{:g}".format(speed), C.FONT_BUTTON + 3, C.SPEED_LABEL,
                           (last.right + 16, last.centery), "midleft")
    hint = text.render(C.HINT_TEXT_LINE, C.FONT_HINT, C.HINT_TEXT)
    if speed_rect.right + 20 + hint.get_width() <= w - C.MARGIN:
        surface.blit(hint, hint.get_rect(midright=(w - C.MARGIN, last.centery)))
    return rects


def leader(frames):
    """Index of the leader: most delivered; tie -> lower mean total so far. None before any delivery."""
    best = None
    best_key = None
    for i, frame in enumerate(frames):
        if frame.delivered == 0:
            continue
        key = (-frame.delivered, frame.mean_total if frame.mean_total is not None else float("inf"))
        if best_key is None or key < best_key:
            best, best_key = i, key
    return best


def draw_score_panel(surface, text, rect, name, color, frame, crown):
    """Algorithm name, delivered x/N, progress bar, mean wait and mean total so far."""
    rect = pygame.Rect(rect)
    pygame.draw.rect(surface, C.PANEL, rect, border_radius=6)
    pygame.draw.rect(surface, C.PANEL_BORDER, rect, 1, border_radius=6)
    pygame.draw.rect(surface, color, (rect.x, rect.y + 6, 5, rect.h - 12), border_radius=2)
    x = rect.x + 14
    title = text.draw(surface, name, C.FONT_PANEL_TITLE, color, (x, rect.y + 6))
    if crown:
        draw_crown(surface, title.right + 8, title.y - 1, title.h)
    done = "  done" if frame.finished else ""
    text.draw(surface, "delivered {}/{}{}".format(frame.delivered, frame.passengers, done),
              C.FONT_PANEL, C.PANEL_TEXT, (rect.right - 10, rect.y + 9), "topright")
    bar = pygame.Rect(x, rect.y + 28, rect.w - 24, 9)
    pygame.draw.rect(surface, C.PROGRESS_BG, bar, border_radius=5)
    if frame.passengers:
        filled = bar.copy()
        filled.w = int(bar.w * frame.delivered / float(frame.passengers))
        if filled.w > 0:
            pygame.draw.rect(surface, color, filled, border_radius=5)
    line = "mean wait {}    mean total {}".format(seconds(frame.mean_wait), seconds(frame.mean_total))
    text.draw(surface, line, C.FONT_PANEL, C.PANEL_MUTED, (x, rect.y + 42))


def draw_crown(surface, x, y, h):
    """A gold crown, drawn (no image file)."""
    w = int(h * 1.3)
    base = y + h
    points = [(x, base), (x, y + h * 0.35), (x + w * 0.25, y + h * 0.65), (x + w * 0.5, y),
              (x + w * 0.75, y + h * 0.65), (x + w, y + h * 0.35), (x + w, base)]
    points = [(int(px), int(py)) for px, py in points]
    pygame.draw.polygon(surface, C.CROWN, points)
    pygame.draw.polygon(surface, C.CROWN_DARK, points, 1)
    for px in (x, x + w * 0.5, x + w):
        py = y + h * 0.35 if px != x + w * 0.5 else y
        pygame.draw.circle(surface, C.CROWN_DARK, (int(px), int(py)), max(2, h // 8))


def draw_summary(surface, text, title, results):
    """Final metrics overlay. results: [(name, color, metrics dict)]."""
    w, h = surface.get_size()
    shade = pygame.Surface((w, h), pygame.SRCALPHA)
    shade.fill(C.OVERLAY_SHADE)
    surface.blit(shade, (0, 0))
    font = text.font(C.FONT_OVERLAY)
    headers = ["Algorithm"] + [header for header, _, _ in SUMMARY_COLUMNS]
    rows = [[name] + [format_metric(metric(m, path), kind) for _, path, kind in SUMMARY_COLUMNS]
            for name, _, m in results]
    widths = [max(font.size(row[i])[0] for row in [headers] + rows) + 22 for i in range(len(headers))]
    table_w = sum(widths)
    row_h = font.get_linesize() + 10
    title_surface = text.render(title, C.FONT_OVERLAY_TITLE, C.PANEL_TEXT)
    box_w = max(table_w, title_surface.get_width()) + 48
    box_h = 70 + row_h * (len(rows) + 1) + 34
    box = pygame.Rect(0, 0, box_w, box_h)
    box.center = (w // 2, h // 2)
    pygame.draw.rect(surface, C.PANEL, box, border_radius=10)
    pygame.draw.rect(surface, C.PANEL_BORDER, box, 1, border_radius=10)
    surface.blit(title_surface, (box.x + 24, box.y + 20))
    y = box.y + 70
    x0 = box.x + 24
    for r, row in enumerate([headers] + rows):
        x = x0
        for i, cell in enumerate(row):
            color = C.PANEL_MUTED if r == 0 else C.PANEL_TEXT
            if r > 0 and i == 0:
                color = results[r - 1][1]
            anchor = "midleft" if i == 0 else "midright"
            px = x if i == 0 else x + widths[i] - 10
            text.draw(surface, cell, C.FONT_OVERLAY, color, (px, y + row_h // 2), anchor)
            x += widths[i]
        if r == 0:
            pygame.draw.line(surface, C.PANEL_BORDER, (x0, y + row_h - 2), (x0 + table_w, y + row_h - 2))
        y += row_h
    text.draw(surface, "Times in seconds.  R restart   Esc quit", C.FONT_HINT, C.PANEL_MUTED,
              (box.x + 24, box.bottom - 24))
