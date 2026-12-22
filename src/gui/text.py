"""Antialiased text with cached fonts and rendered strings (no per-frame font loading)."""

import pygame

from src.gui.constants import FONT_MIN


class Text:
    """Fonts by pixel size (pygame's default font) and rendered strings by (text, size, color)."""

    MAX_CACHED = 4000

    def __init__(self):
        self._fonts = {}
        self._rendered = {}

    def font(self, size):
        size = max(FONT_MIN, int(size))
        font = self._fonts.get(size)
        if font is None:
            font = pygame.font.Font(None, size)
            self._fonts[size] = font
        return font

    def render(self, text, size, color):
        key = (text, max(FONT_MIN, int(size)), tuple(color))
        surface = self._rendered.get(key)
        if surface is None:
            if len(self._rendered) > self.MAX_CACHED:
                self._rendered.clear()
            surface = self.font(size).render(text, True, color)
            self._rendered[key] = surface
        return surface

    def draw(self, target, text, size, color, pos, anchor="topleft"):
        """Draw text with its anchor ('topleft', 'center', 'midleft', ...) at pos. Returns the rect."""
        surface = self.render(text, size, color)
        rect = surface.get_rect(**{anchor: (int(round(pos[0])), int(round(pos[1])))})
        target.blit(surface, rect)
        return rect
