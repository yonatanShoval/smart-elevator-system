"""People sprites: Kenney "Toon Characters" (CC0), with a vector fallback.

Only the 4 human characters, and only these poses (PNG/Poses, 96x128):

    idle   -- waiting on a floor, and standing inside the car
    walk0..walk7 -- walking into and out of the car

Images are loaded, cropped to their visible pixels and scaled once: at startup
and when the layout changes size (prepare). Drawing only looks them up.
If a file is missing, that character is drawn as a vector person, so headless
tests and machines without the assets still work.
"""

from pathlib import Path

import pygame

from src.gui.constants import FALLBACK_BODY, FALLBACK_SKIN

PROJECT_ROOT = Path(__file__).resolve().parents[2]
ASSET_DIR = PROJECT_ROOT / "assets" / "kenney_toon_characters_1"
CHARACTERS = (
    ("Female adventurer", "femaleAdventurer"),
    ("Female person", "femalePerson"),
    ("Male adventurer", "maleAdventurer"),
    ("Male person", "malePerson"),
)
POSES = ("idle",) + tuple("walk{}".format(i) for i in range(8))
WALK_FRAMES = 8


def pose_path(asset_dir, character):
    folder, name = CHARACTERS[character]
    return [Path(asset_dir) / folder / "PNG" / "Poses" / "character_{}_{}.png".format(name, pose)
            for pose in POSES]


def asset_files(asset_dir=ASSET_DIR):
    """Every sprite file the GUI uses (for the repository check)."""
    files = []
    for character in range(len(CHARACTERS)):
        files.extend(pose_path(asset_dir, character))
    return files


class SpriteBank:
    """Loaded poses per character, and their scaled copies per height."""

    def __init__(self, asset_dir=ASSET_DIR):
        self.originals = []  # per character: {pose: Surface} or None (fallback)
        for character in range(len(CHARACTERS)):
            self.originals.append(self._load(asset_dir, character))
        self._scaled = {}

    @staticmethod
    def _load(asset_dir, character):
        paths = pose_path(asset_dir, character)
        if not all(p.is_file() for p in paths):
            return None
        poses = {}
        for pose, path in zip(POSES, paths):
            image = pygame.image.load(str(path))
            if pygame.display.get_surface() is not None:
                image = image.convert_alpha()
            box = image.get_bounding_rect()
            poses[pose] = image.subsurface(box).copy()
        return poses

    @property
    def missing(self):
        return [CHARACTERS[i][0] for i, poses in enumerate(self.originals) if poses is None]

    def prepare(self, heights):
        """Scale every pose to each height (pixels) once; facing right and left."""
        for height in heights:
            height = max(4, int(round(height)))
            for character, poses in enumerate(self.originals):
                if poses is None or (character, "idle", height, False) in self._scaled:
                    continue
                for pose, image in poses.items():
                    w = max(1, int(round(image.get_width() * height / image.get_height())))
                    scaled = pygame.transform.smoothscale(image, (w, height))
                    self._scaled[(character, pose, height, False)] = scaled
                    self._scaled[(character, pose, height, True)] = pygame.transform.flip(
                        scaled, True, False)

    def draw(self, surface, character, pose, height, center_x, bottom_y, flip=False, alpha=255):
        """Draw a person standing on bottom_y. Returns its top y (for a speech bubble)."""
        height = max(4, int(round(height)))
        image = self._scaled.get((character, pose, height, flip))
        if image is None:
            return _draw_vector_person(surface, character, pose, height, center_x, bottom_y, alpha)
        rect = image.get_rect(midbottom=(int(round(center_x)), int(round(bottom_y))))
        if alpha < 255:
            image = image.copy()
            image.set_alpha(alpha)
        surface.blit(image, rect)
        return rect.top


def _draw_vector_person(surface, character, pose, height, center_x, bottom_y, alpha):
    """Fallback person: head, body and legs; legs swing on walk frames."""
    body = FALLBACK_BODY[character % len(FALLBACK_BODY)]
    w = max(4, int(height * 0.42))
    layer = pygame.Surface((w * 2, height + 2), pygame.SRCALPHA)
    head_r = max(2, int(height * 0.14))
    cx = w
    pygame.draw.circle(layer, FALLBACK_SKIN, (cx, head_r + 1), head_r)
    torso = pygame.Rect(cx - w // 2, head_r * 2 + 1, w, int(height * 0.42))
    pygame.draw.rect(layer, body, torso, border_radius=max(1, w // 4))
    leg_top = torso.bottom
    swing = 0
    if pose.startswith("walk"):
        swing = (int(pose[4:]) % 4 - 1.5) * w * 0.15
    leg_w = max(1, w // 4)
    pygame.draw.line(layer, (60, 60, 70), (cx - w // 4, leg_top), (cx - w // 4 - swing, height), leg_w)
    pygame.draw.line(layer, (60, 60, 70), (cx + w // 4, leg_top), (cx + w // 4 + swing, height), leg_w)
    if alpha < 255:
        layer.set_alpha(alpha)
    rect = layer.get_rect(midbottom=(int(round(center_x)), int(round(bottom_y))))
    surface.blit(layer, rect)
    return rect.top
