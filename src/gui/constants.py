"""Every color, size, font size and threshold of the GUI, in one place.

Plain values only: no pygame import, so the pure modules (trace, view_model,
layout) and their tests run without pygame installed.
"""

# ---- window and timing ----

WINDOW_SIZE = (1280, 800)  # the screen assumed when its size is unknown
# The window takes this fraction of the screen's width and height, after leaving
# TASKBAR_PX for the taskbar and the window title bar; never larger than the screen.
SCREEN_FRACTION = 0.9
TASKBAR_PX = 48
MIN_WINDOW = (640, 480)
TARGET_FPS = 60
# The simulation clock advances in fixed real-time steps (fixed timestep),
# each moving it by FIXED_STEP_S * speed simulated seconds.
FIXED_STEP_S = 1.0 / 120
# A long frame (window dragged, breakpoint) advances the clock by at most this.
MAX_FRAME_S = 0.25
SPEEDS = (0.1, 0.25, 0.5, 1, 2, 4, 8, 16)
DEFAULT_SPEED = 4       # example building
DEMO_SPEED = 1          # demo building (--demo)
DEMO_CONFIG = "config/demo.config.json"
DEMO_REQUESTS = "data/requests_demo.csv"

# ---- zoom and scroll ----

ZOOM_STEP = 1.25        # Z / X / Ctrl+wheel multiply or divide the floor height by this
MAX_ZOOM = 8.0          # zoom 1 = the floors fit the window (or MIN_FLOOR_PX)
MAX_ZOOMED_FLOOR_PX = 160
SCROLL_STEP_PX = 40
FOLLOW_SMOOTHING = 0.12  # F: fraction of the way to the busiest region per frame

# ---- thresholds (documented in README and LLD section 8) ----

# Waiting-time color of the speech bubble: neutral below WAIT_AMBER_S,
# amber from WAIT_AMBER_S, red from WAIT_RED_S (simulated seconds).
WAIT_AMBER_S = 30.0
WAIT_RED_S = 60.0
# Below this floor height (pixels) the elevator is drawn simplified: no mirror,
# handrail or highlight stripes, and floor displays only at the lobby and at the
# car's current floor.
LOD_FLOOR_PX = 40
# Below this floor height the building does not shrink further; it scrolls.
MIN_FLOOR_PX = 22
MAX_FLOOR_PX = 90
# The keypad screen shows an assignment for this long after ASSIGN.
KEYPAD_SHOW_S = 3.0
# A passenger who left the car walks on and fades out over this time.
EXIT_FADE_S = 2.0
# Pulley rotation, radians per floor the car travels: rotation speed is
# proportional to car speed.
PULLEY_RAD_PER_FLOOR = 1.4
# Replay: output.csv times have 2 decimals; a gap smaller than this is not a conflict.
REPLAY_TOLERANCE_S = 0.011

# ---- algorithms ----

ALGORITHM_ORDER = ("etd", "scan", "fcfs")
ALGORITHM_NAMES = {"etd": "ETD", "scan": "SCAN (LOOK)", "fcfs": "FCFS", "replay": "Replay",
                   "remote": "ETD on ESP32"}
REMOTE = "remote"  # single mode only: ETD on the ESP32 (or the fake ESP) through RemoteAllocator
ALGORITHM_COLORS = {
    "etd": (46, 116, 240),
    "remote": (46, 116, 240),  # the same method as etd, so the same color
    "scan": (240, 136, 32),
    "fcfs": (146, 84, 210),
    "replay": (30, 160, 130),
}

# ---- palette ----

BACKGROUND = (232, 236, 242)
TOP_BAR = (30, 36, 48)
TOP_BAR_TEXT = (236, 240, 246)
TOP_BAR_WARNING = (255, 196, 64)
HINT_TEXT = (90, 98, 112)

OUTER_WALL = (70, 74, 84)
MACHINE_ROOM = (58, 62, 72)
MACHINE_ROOM_LINE = (88, 94, 106)
MOTOR = (120, 128, 142)
MOTOR_DARK = (84, 90, 102)
PULLEY = (176, 182, 194)
PULLEY_HUB = (60, 64, 72)

FLOOR_COLOR = (246, 244, 238)
FLOOR_ALT_COLOR = (240, 238, 231)
LOBBY_COLOR = (250, 232, 204)
BASEMENT_COLOR = (206, 208, 214)
SLAB = (150, 150, 146)
SLAB_TOP = (186, 186, 180)
FLOOR_LABEL = (64, 70, 82)
LOBBY_LABEL = (176, 98, 24)

SHAFT = (38, 41, 48)
SHAFT_SOLID_WALL = (176, 172, 164)
SHAFT_SOLID_HATCH = (160, 156, 148)
RAIL = (96, 102, 114)
CABLE = (24, 24, 26)
CABLE_LIGHT = (140, 140, 146)
COUNTERWEIGHT = (92, 96, 104)
COUNTERWEIGHT_LINE = (66, 70, 78)

JAMB = (120, 126, 136)
JAMB_DARK = (88, 92, 102)
DOOR_STEEL = (186, 192, 200)
DOOR_STEEL_DARK = (150, 156, 166)
DOOR_HIGHLIGHT = (222, 228, 236)
DOOR_SEAM = (96, 100, 110)

DISPLAY_BG = (18, 22, 20)
DISPLAY_TEXT = (64, 236, 112)

KEYPAD_BODY = (96, 102, 112)
KEYPAD_SCREEN = (20, 28, 36)
KEYPAD_TEXT = (120, 220, 255)
KEYPAD_ACTIVE = (255, 232, 120)

CAR_FRAME = (70, 74, 82)
CAR_ROOF = (52, 56, 64)
CAR_INTERIOR = (255, 246, 222)
CAR_LIGHT = (255, 255, 240)
CAR_MIRROR = (196, 214, 226)
CAR_MIRROR_SHINE = (226, 238, 246)
CAR_HANDRAIL = (150, 154, 160)
LOAD_TEXT = (40, 44, 52)

BUBBLE_NEUTRAL = (255, 255, 255)
BUBBLE_AMBER = (255, 196, 64)
BUBBLE_RED = (232, 72, 64)
BUBBLE_BORDER = (70, 74, 84)
BUBBLE_TEXT = (30, 32, 38)
FULL_MARK = (232, 72, 64)

BOTTOM_BAR = (214, 220, 230)
BUTTON = (250, 251, 253)
BUTTON_HOVER = (226, 236, 252)
BUTTON_BORDER = (150, 160, 176)
BUTTON_TEXT = (30, 36, 48)
BUTTON_DISABLED_TEXT = (160, 166, 178)
SPEED_LABEL = (30, 36, 48)

PANEL = (255, 255, 255)
PANEL_BORDER = (200, 206, 216)
PANEL_TEXT = (36, 40, 50)
PANEL_MUTED = (110, 118, 132)
PROGRESS_BG = (226, 230, 238)
CROWN = (250, 196, 36)
CROWN_DARK = (196, 140, 16)
OVERLAY_SHADE = (16, 20, 28, 170)

# Fallback (vector) people, one body color per character.
FALLBACK_BODY = ((214, 84, 84), (84, 150, 214), (96, 176, 96), (200, 150, 64))
FALLBACK_SKIN = (240, 200, 160)

# ---- layout sizes (pixels) ----

TOP_BAR_H = 30
BOTTOM_BAR_H = 38
BUTTON_H = 28
SCORE_PANEL_H = 62
MARGIN = 8
LABEL_W = 30
WALL_W = 6
MACHINE_ROOM_MIN_H = 30
MACHINE_ROOM_MAX_H = 64
# Shafts shrink with many elevators down to SHAFT_MIN_W; if they still do not
# fit, the building scrolls horizontally (Shift+wheel).
SHAFT_MIN_W = 30
SHAFT_MAX_W = 124
CORRIDOR_MIN_W = 120

# ---- fonts (pixel sizes; pygame's default font, antialiased) ----

FONT_TOP_BAR = 21
FONT_HINT = 17
FONT_BUTTON = 19
FONT_PANEL_TITLE = 23
FONT_PANEL = 17
FONT_OVERLAY_TITLE = 30
FONT_OVERLAY = 20
FONT_MIN = 12           # no text is smaller; building text scales up with floor height
# A standing person is this fraction of the floor height.
PERSON_FLOOR_FRACTION = 0.7
# Waiting people stand this many person widths apart (no overlap); "+N" past the corridor.
PERSON_SPACING = 1.2

HINT_TEXT_LINE = ("Keys: Space pause  Right step  +/- speed  R restart  L lines  "
                  "Z/X or Ctrl+wheel zoom  wheel scroll  F follow  Esc quit")
