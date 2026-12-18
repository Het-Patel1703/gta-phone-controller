"""
GTA V phone controller  (PUBG / Free Fire style touch layout)
=============================================================
Run this on the Windows PC that runs the game. Open the printed URL (or scan
the QR code) on your phone, same Wi-Fi. The phone becomes a touch gamepad:

  * left side   : floating joystick -> W A S D  (push to the edge = Sprint)
  * right side  : drag anywhere empty = mouse look (camera)
  * FIRE buttons: hold + drag at the same time to shoot AND aim, like PUBG
  * layouts     : On foot / Car-Bike-Boat / Aircraft / Parachute / Submersible /
                  Phone / More  (pick from the dropdown at the top)

Input is sent with Windows SendInput (scan codes + relative mouse), so GTA
sees a real keyboard and mouse.

Setup:  python -m pip install aiohttp qrcode
Run:    python gta_phone_controller.py        (as Administrator if GTA is)
Gamepad (if the game ignores keyboard/mouse injection):
        python -m pip install vgamepad       (installs a virtual-controller driver)
        python gta_phone_controller.py --gamepad
Stop:   Ctrl+C  (all held keys are released automatically)

Key map below = read from your in-game Settings screenshots.
Notes:
  * Jump and Handbrake are Caps Lock in your setup. Windows will toggle the
    Caps Lock light as you jump; GTA doesn't care.
  * Aircraft / submarine use the numpad: keep NumLock ON.
  * "Vehicle Camera" (V) wasn't in your screenshots, so I kept the default.
"""
import argparse
import asyncio
import ctypes
import json
import math
import secrets
import socket
import sys
import time
from ctypes import wintypes

try:
    from aiohttp import WSMsgType, web
except ImportError:
    sys.exit("Missing dependency. Run:  python -m pip install aiohttp qrcode")

# ==========================================================================
# KEY MAPPING   action -> key name | "mouse_left" | "mouse_right" | ("wheel", +1 up / -1 down)
# Key names: see SCANCODES further down.
# ==========================================================================
BINDINGS = {
    # --- Movement (Settings > Movement) -----------------------------------
    "move_forward": "w", "move_back": "s", "move_left": "a", "move_right": "d",
    "sprint": "lshift",
    "jump": "capslock",
    "enter_vehicle": "f",
    "stealth": "lctrl",
    "look_behind": "c",
    # --- Combat -----------------------------------------------------------
    "aim": "mouse_right",
    "cover": "q",
    "grenade": "g",
    "melee": "r",             # light melee (same key as Reload)
    "heavy_melee": "q",
    "dodge": "capslock",
    "fire": "mouse_left",
    "reload": "r",
    "weapon_accessory": "e",
    "zoom_in": ("wheel", 1),
    "zoom_out": ("wheel", -1),
    # --- Weapons Select ---------------------------------------------------
    "weapon_wheel": "tab",
    "next_weapon": ("wheel", -1),
    "prev_weapon": ("wheel", 1),
    "w_unarmed": "1", "w_melee": "2", "w_shotgun": "3", "w_heavy": "4", "w_special": "5",
    "w_pistol": "6", "w_smg": "7", "w_rifle": "8", "w_sniper": "9",
    # --- Vehicle General --------------------------------------------------
    "exit_vehicle": "f",
    "veh_next_weapon": "tab",
    "veh_prev_weapon": "lbracket",
    "next_radio": "period", "prev_radio": "comma",
    "next_track": "equals", "prev_track": "minus",
    "cinematic": "r",
    "radio_wheel": "q",
    "slowmo": "l",
    "duck": "x",
    "stunt_slow_up": "pageup", "stunt_slow_down": "pagedown",
    "headlights": "h",
    "vehicle_camera": "v",
    # --- Cars / Bikes / Boats --------------------------------------------
    "lean_fwd": "lshift", "lean_back": "lctrl",
    "drive_fire": "mouse_left", "drive_aim": "mouse_right",
    "handbrake": "capslock",
    "horn": "e",
    "bike_sprint": "b",
    "bike_brake": "q",
    # --- Aircraft ---------------------------------------------------------
    "roll_left": "kp4", "roll_right": "kp6", "pitch_fwd": "kp8", "pitch_back": "kp5",
    "air_fire": "mouse_left",
    "target_left": "kp7", "target_right": "kp9",
    "landing_gear": "g",
    "grapple": "e",
    "weapon_cam": "insert",
    # --- Submersibles -----------------------------------------------------
    "sub_turn_left": "kp4", "sub_turn_right": "kp6",
    "sub_pitch_fwd": "kp8", "sub_pitch_back": "kp5",
    "sub_ascend": "lshift", "sub_descend": "lctrl",
    # --- Parachute --------------------------------------------------------
    "chute_deploy": "mouse_left", "chute_detach": "f",
    "brake_left": "q", "brake_right": "e",
    "precision": "lshift", "smoke": "x",
    # --- General ----------------------------------------------------------
    "pause": "p", "back": "esc",
    "radar_zoom": "z",
    "special": "space",
    "char_select": "lalt",
    "to_michael": "f5", "to_franklin": "f6", "to_trevor": "f7", "to_online": "f8",
    "interaction": "m",
    "record": "f1", "replay": "f2", "cancel_rec": "f3",
    "rockstar": "home",
    "context": "e",
    # --- Cellphone --------------------------------------------------------
    "phone": "up",
    "phone_up": "up", "phone_down": "down", "phone_left": "left", "phone_right": "right",
    "phone_select": "enter", "phone_cancel": "backspace", "phone_option": "delete",
    "phone_scroll_fwd": ("wheel", -1), "phone_scroll_back": ("wheel", 1),
    "phone_expression": "x", "phone_grid": "g", "phone_dof": "f",
}


# ==========================================================================
# TOUCH LAYOUTS
#   x, y = centre in % of screen   s = size in vh (height)   w = width in vh
#   (omit w for a round button)   latch=True: tap to toggle   look=True: drag
#   while holding to also move the camera
# ==========================================================================
def B(label, a, x, y, s=11, w=None, **kw):
    d = {"label": label, "a": a, "x": x, "y": y, "s": s}
    if w:
        d["w"] = w
    d.update(kw)
    return d


_SLOTS = [("Fist", "w_unarmed"), ("Melee", "w_melee"), ("Shot", "w_shotgun"), ("Heavy", "w_heavy"),
          ("Spec", "w_special"), ("Pistol", "w_pistol"), ("SMG", "w_smg"), ("Rifle", "w_rifle"),
          ("Sniper", "w_sniper")]
WEAPON_BAR = [B(n, a, 56 + i * 5.1, 9, s=8, w=10, cls="slot") for i, (n, a) in enumerate(_SLOTS)]

LAYOUTS = {
    "foot": WEAPON_BAR + [
        # --- right thumb (Free Fire style) ---
        B("FIRE", "fire", 83, 70, 23, cls="fire", look=True, icon="🔫"),
        B("Jump", "jump", 95, 47, 13, icon="⤴"),
        B("Aim", "aim", 71, 56, 12, latch=True, icon="🎯"),
        B("Crouch", "stealth", 95, 82, 11, latch=True, icon="🧎"),
        B("Reload", "reload", 66, 82, 11, icon="🔄"),
        B("Prev", "prev_weapon", 60, 42, 8, icon="◀"),
        B("Next", "next_weapon", 60, 58, 8, icon="▶"),
        # --- left thumb ---
        B("FIRE", "fire", 7, 46, 15, cls="fire", look=True, icon="🔫"),
        B("Sprint", "sprint", 21, 44, 12, latch=True, icon="🏃"),
        B("Cover", "cover", 35, 44, 11, icon="🧱"),
        B("Nade", "grenade", 4, 66, 10, icon="💣"),
        B("Enter", "enter_vehicle", 5, 91, 10, icon="🚗"),
        B("Look back", "look_behind", 21, 30, 9, icon="👀"),
        B("Wheel", "weapon_wheel", 44, 90, 9, icon="🎡"),
        B("Phone", "phone", 56, 90, 9, icon="📱"),
    ],
    "car": [
        B("HANDBRAKE", "handbrake", 88, 74, 18, cls="brake", icon="🛑"),
        B("SHOOT", "drive_fire", 76, 52, 13, cls="fire", look=True, icon="🔫"),
        B("Aim", "drive_aim", 92, 48, 11, icon="🎯"),
        B("Horn", "horn", 72, 82, 11, icon="📯"),
        B("Lights", "headlights", 94, 25, 9),
        B("B-Sprint", "bike_sprint", 84, 30, 9),
        B("B-Brake", "bike_brake", 73, 32, 9),
        B("Lean F", "lean_fwd", 62, 50, 9),
        B("Lean B", "lean_back", 62, 68, 9),
        B("Radio", "radio_wheel", 50, 84, 10),
        B("Next ♪", "next_radio", 50, 62, 9),
        B("Prev ♪", "prev_radio", 50, 42, 9),
        B("Exit", "exit_vehicle", 9, 44, 12),
        B("Behind", "look_behind", 30, 44, 10),
        B("Camera", "vehicle_camera", 30, 26, 10),
        B("Cinema", "cinematic", 9, 26, 10),
        B("Duck", "duck", 9, 62, 9),
        B("Slowmo", "slowmo", 30, 62, 9),
    ],
    "air": [
        B("FIRE", "air_fire", 94, 52, 14, cls="fire", look=True),
        B("Pitch ▼", "pitch_fwd", 78, 48, 12),
        B("Pitch ▲", "pitch_back", 78, 82, 12),
        B("Roll ◀", "roll_left", 69, 65, 12),
        B("Roll ▶", "roll_right", 87, 65, 12),
        B("Tgt ◀", "target_left", 66, 28, 9),
        B("Tgt ▶", "target_right", 76, 28, 9),
        B("Gear", "landing_gear", 94, 28, 10),
        B("Grapple", "grapple", 9, 44, 11),
        B("WpnCam", "weapon_cam", 30, 44, 11),
        B("Exit", "exit_vehicle", 9, 26, 10),
        B("Camera", "vehicle_camera", 30, 26, 10),
        B("Radio", "radio_wheel", 50, 84, 10),
        B("Look back", "look_behind", 50, 62, 10),
    ],
    "chute": [
        B("DEPLOY", "chute_deploy", 88, 70, 20, cls="fire"),
        B("Detach", "chute_detach", 94, 40, 11),
        B("Brake L", "brake_left", 72, 60, 11),
        B("Brake R", "brake_right", 72, 80, 11),
        B("Precision", "precision", 60, 70, 11, latch=True),
        B("Smoke", "smoke", 76, 36, 10),
    ],
    "sub": [
        B("Ascend", "sub_ascend", 88, 40, 13),
        B("Descend", "sub_descend", 88, 72, 13),
        B("Pitch ▼", "sub_pitch_fwd", 62, 48, 11),
        B("Pitch ▲", "sub_pitch_back", 62, 80, 11),
        B("Turn ◀", "sub_turn_left", 51, 64, 11),
        B("Turn ▶", "sub_turn_right", 73, 64, 11),
        B("Exit", "exit_vehicle", 9, 44, 11),
    ],
    "phone": [
        B("▲", "phone_up", 82, 44, 13),
        B("▼", "phone_down", 82, 80, 13),
        B("◀", "phone_left", 70, 62, 13),
        B("▶", "phone_right", 94, 62, 13),
        B("Select", "phone_select", 55, 80, 12),
        B("Cancel", "phone_cancel", 55, 60, 12),
        B("Option", "phone_option", 55, 40, 11),
        B("Scroll ▲", "phone_scroll_back", 30, 70, 10),
        B("Scroll ▼", "phone_scroll_fwd", 30, 86, 10),
        B("Phone", "phone", 9, 44, 11),
        B("Expr", "phone_expression", 30, 40, 9),
        B("Grid", "phone_grid", 30, 22, 9),
        B("DoF", "phone_dof", 9, 24, 9),
    ],
}

_MORE = [
    ("Special", "special"), ("Radar zoom", "radar_zoom"), ("Interact", "interaction"), ("Context", "context"),
    ("Char sel", "char_select"), ("Michael", "to_michael"), ("Franklin", "to_franklin"), ("Trevor", "to_trevor"),
    ("Online", "to_online"), ("Record", "record"), ("Replay", "replay"), ("Cancel rec", "cancel_rec"),
    ("Rockstar", "rockstar"), ("Dodge", "dodge"), ("Heavy melee", "heavy_melee"), ("Accessory", "weapon_accessory"),
    ("Zoom +", "zoom_in"), ("Zoom -", "zoom_out"), ("Next track", "next_track"), ("Prev track", "prev_track"),
]
LAYOUTS["more"] = [B(n, a, 20 + (i % 5) * 15, 28 + (i // 5) * 20, 12, w=26, cls="slot")
                   for i, (n, a) in enumerate(_MORE)]

MODE_NAMES = {"foot": "On foot", "car": "Car / Bike / Boat", "air": "Aircraft", "chute": "Parachute",
              "sub": "Submersible", "phone": "Phone", "more": "More keys"}

LOOK_SENSITIVITY = 1.6    # mouse counts per touch pixel (also adjustable on the phone)
INVERT_Y = False
STICK_DEADZONE = 0.35     # how far the stick must move to press a key
SPRINT_ON_EDGE = True     # on foot: pushing the stick to its edge holds Sprint

# ==========================================================================
# Windows input injection
# ==========================================================================
if sys.platform != "win32":
    sys.exit("This script injects Windows input; run it on the Windows PC with GTA V.")

# name -> (scancode, extended)
SCANCODES = {
    "esc": (0x01, 0), "1": (0x02, 0), "2": (0x03, 0), "3": (0x04, 0), "4": (0x05, 0),
    "5": (0x06, 0), "6": (0x07, 0), "7": (0x08, 0), "8": (0x09, 0), "9": (0x0A, 0),
    "0": (0x0B, 0), "minus": (0x0C, 0), "equals": (0x0D, 0), "backspace": (0x0E, 0), "tab": (0x0F, 0),
    "q": (0x10, 0), "w": (0x11, 0), "e": (0x12, 0), "r": (0x13, 0), "t": (0x14, 0),
    "y": (0x15, 0), "u": (0x16, 0), "i": (0x17, 0), "o": (0x18, 0), "p": (0x19, 0),
    "lbracket": (0x1A, 0), "rbracket": (0x1B, 0), "enter": (0x1C, 0), "lctrl": (0x1D, 0),
    "a": (0x1E, 0), "s": (0x1F, 0), "d": (0x20, 0), "f": (0x21, 0), "g": (0x22, 0),
    "h": (0x23, 0), "j": (0x24, 0), "k": (0x25, 0), "l": (0x26, 0),
    "lshift": (0x2A, 0), "z": (0x2C, 0), "x": (0x2D, 0), "c": (0x2E, 0), "v": (0x2F, 0),
    "b": (0x30, 0), "n": (0x31, 0), "m": (0x32, 0), "comma": (0x33, 0), "period": (0x34, 0),
    "rshift": (0x36, 0), "lalt": (0x38, 0), "space": (0x39, 0), "capslock": (0x3A, 0),
    "f1": (0x3B, 0), "f2": (0x3C, 0), "f3": (0x3D, 0), "f4": (0x3E, 0), "f5": (0x3F, 0),
    "f6": (0x40, 0), "f7": (0x41, 0), "f8": (0x42, 0), "f9": (0x43, 0), "f10": (0x44, 0),
    # numpad (NumLock on)
    "kp7": (0x47, 0), "kp8": (0x48, 0), "kp9": (0x49, 0), "kp4": (0x4B, 0), "kp5": (0x4C, 0),
    "kp6": (0x4D, 0), "kp1": (0x4F, 0), "kp2": (0x50, 0), "kp3": (0x51, 0),
    # extended keys
    "up": (0x48, 1), "left": (0x4B, 1), "right": (0x4D, 1), "down": (0x50, 1),
    "home": (0x47, 1), "pageup": (0x49, 1), "pagedown": (0x51, 1), "insert": (0x52, 1),
    "delete": (0x53, 1), "rctrl": (0x1D, 1), "ralt": (0x38, 1),
}

INPUT_KEYBOARD, INPUT_MOUSE = 1, 0
KEYEVENTF_EXTENDEDKEY, KEYEVENTF_KEYUP, KEYEVENTF_SCANCODE = 0x1, 0x2, 0x8
MOUSEEVENTF = {
    "move": 0x0001,
    "mouse_left": (0x0002, 0x0004),
    "mouse_right": (0x0008, 0x0010),
    "mouse_middle": (0x0020, 0x0040),
    "wheel": 0x0800,
}
ULONG_PTR = ctypes.c_size_t


class KEYBDINPUT(ctypes.Structure):
    _fields_ = [("wVk", wintypes.WORD), ("wScan", wintypes.WORD), ("dwFlags", wintypes.DWORD),
                ("time", wintypes.DWORD), ("dwExtraInfo", ULONG_PTR)]


class MOUSEINPUT(ctypes.Structure):
    _fields_ = [("dx", wintypes.LONG), ("dy", wintypes.LONG), ("mouseData", wintypes.DWORD),
                ("dwFlags", wintypes.DWORD), ("time", wintypes.DWORD), ("dwExtraInfo", ULONG_PTR)]


class HARDWAREINPUT(ctypes.Structure):
    _fields_ = [("uMsg", wintypes.DWORD), ("wParamL", wintypes.WORD), ("wParamH", wintypes.WORD)]


class _INPUTUNION(ctypes.Union):
    _fields_ = [("ki", KEYBDINPUT), ("mi", MOUSEINPUT), ("hi", HARDWAREINPUT)]


class INPUT(ctypes.Structure):
    _anonymous_ = ("u",)
    _fields_ = [("type", wintypes.DWORD), ("u", _INPUTUNION)]


_user32 = ctypes.windll.user32
_user32.SendInput.argtypes = (wintypes.UINT, ctypes.POINTER(INPUT), ctypes.c_int)
_user32.SendInput.restype = wintypes.UINT


def _send(inp):
    _user32.SendInput(1, ctypes.byref(inp), ctypes.sizeof(INPUT))


DRY = False      # --test: nothing is sent to Windows, events are shown on the phone instead


def emit(kind, text):
    print("  [test]", text)


def raw_key(name, down):
    if DRY:
        return emit("key", f"KEY {name} {'DOWN' if down else 'up'}")
    scan, ext = SCANCODES[name]
    flags = KEYEVENTF_SCANCODE | (KEYEVENTF_EXTENDEDKEY if ext else 0) | (0 if down else KEYEVENTF_KEYUP)
    _send(INPUT(type=INPUT_KEYBOARD, ki=KEYBDINPUT(0, scan, flags, 0, 0)))


def raw_mouse_button(name, down):
    if DRY:
        return emit("key", f"MOUSE {name[6:]} {'DOWN' if down else 'up'}")
    flag = MOUSEEVENTF[name][0 if down else 1]
    _send(INPUT(type=INPUT_MOUSE, mi=MOUSEINPUT(0, 0, 0, flag, 0, 0)))


def raw_mouse_move(dx, dy):
    if DRY:
        return emit("move", f"MOUSE move {dx:+d},{dy:+d}")
    _send(INPUT(type=INPUT_MOUSE, mi=MOUSEINPUT(dx, dy, 0, MOUSEEVENTF["move"], 0, 0)))


def raw_wheel(ticks):
    if DRY:
        return emit("key", f"WHEEL {'up' if ticks > 0 else 'down'}")
    data = (120 * ticks) & 0xFFFFFFFF
    _send(INPUT(type=INPUT_MOUSE, mi=MOUSEINPUT(0, 0, data, MOUSEEVENTF["wheel"], 0, 0)))


# ==========================================================================
# Input state: a key stays down while ANY source (stick / button) holds it
# ==========================================================================
class Controller:
    def __init__(self):
        self.held = {}           # key name -> set of sources
        self.mode = "foot"
        self.rx = self.ry = 0.0  # sub-pixel remainder for mouse look

    @staticmethod
    def _down(key, down):
        if isinstance(MOUSEEVENTF.get(key), tuple):
            raw_mouse_button(key, down)
        else:
            raw_key(key, down)

    def press(self, key, src):
        s = self.held.setdefault(key, set())
        first = not s
        s.add(src)
        if first:
            self._down(key, True)

    def release(self, key, src):
        s = self.held.get(key)
        if not s or src not in s:
            return
        s.discard(src)
        if not s:
            self._down(key, False)

    def release_all(self):
        for key, s in list(self.held.items()):
            if s:
                s.clear()
                self._down(key, False)
        self.rx = self.ry = 0.0

    def action(self, name, down):
        b = BINDINGS.get(name)
        if b is None:
            return
        if isinstance(b, tuple):          # ("wheel", n)
            if down and b[0] == "wheel":
                raw_wheel(b[1])
            return
        (self.press if down else self.release)(b, "act:" + name)

    def stick(self, x, y, edge):
        t = STICK_DEADZONE
        want = {
            "move_right": x > t, "move_left": x < -t,
            "move_forward": y > t, "move_back": y < -t,
            "sprint": SPRINT_ON_EDGE and edge and self.mode == "foot",
        }
        for act, on in want.items():
            (self.press if on else self.release)(BINDINGS[act], "stick:" + act)

    def look(self, dx, dy):
        self.rx += dx * LOOK_SENSITIVITY
        self.ry += dy * LOOK_SENSITIVITY * (-1 if INVERT_Y else 1)
        ix, iy = int(self.rx), int(self.ry)
        self.rx -= ix
        self.ry -= iy
        if ix or iy:
            raw_mouse_move(ix, iy)

    def set_mode(self, mode):
        if mode in LAYOUTS:
            self.release_all()
            self.mode = mode


ctl = Controller()


# ==========================================================================
# VIRTUAL XBOX 360 CONTROLLER MODE  (python gta_phone_controller.py --gamepad)
# Windows/GTA sees a real XInput gamepad, so no key-injection problems.
# GTA V PC cannot rebind controller buttons in-game, so these follow GTA's
# default Xbox layout (written from memory: check Settings > Controls and
# fix any wrong ones here). Actions not listed are hidden in gamepad mode.
# Names: A B X Y LB RB L3 R3 START BACK DPAD_UP/DOWN/LEFT/RIGHT LT RT
# ==========================================================================
PAD_BINDINGS = {
    # on foot
    "fire": ("RT",), "aim": ("LT",), "weapon_wheel": ("LB",), "cover": ("RB",),
    "reload": ("B",), "melee": ("B",), "jump": ("X",), "sprint": ("A",),
    "enter_vehicle": ("Y",), "exit_vehicle": ("Y",),
    "stealth": ("L3",), "look_behind": ("R3",), "special": ("L3", "R3"),
    "phone": ("DPAD_UP",), "pause": ("START",), "back": ("B",),
    "char_select": ("DPAD_DOWN",), "interaction": ("BACK",),
    # vehicles (the stick's up/down becomes accelerate/brake, left/right steers)
    "handbrake": ("RB",), "horn": ("L3",), "radio_wheel": ("LB",),
    "next_radio": ("DPAD_RIGHT",), "prev_radio": ("DPAD_LEFT",),
    "vehicle_camera": ("BACK",), "cinematic": ("BACK",),
    # parachute
    "chute_deploy": ("A",), "chute_detach": ("Y",),
    # phone
    "phone_up": ("DPAD_UP",), "phone_down": ("DPAD_DOWN",),
    "phone_left": ("DPAD_LEFT",), "phone_right": ("DPAD_RIGHT",),
    "phone_select": ("A",), "phone_cancel": ("B",),
}
PAD_LOOK_GAIN = 0.04      # right-stick deflection per touch pixel per frame (x look sensitivity)
PAD_LOOK_BOOST = 0.12     # skips the game's stick dead zone so small drags still move
PAD_THROTTLE_MODES = ("car", "air")   # stick up/down -> RT/LT instead of left-stick Y

_BTN_ATTR = {
    "A": "XUSB_GAMEPAD_A", "B": "XUSB_GAMEPAD_B", "X": "XUSB_GAMEPAD_X", "Y": "XUSB_GAMEPAD_Y",
    "LB": "XUSB_GAMEPAD_LEFT_SHOULDER", "RB": "XUSB_GAMEPAD_RIGHT_SHOULDER",
    "L3": "XUSB_GAMEPAD_LEFT_THUMB", "R3": "XUSB_GAMEPAD_RIGHT_THUMB",
    "START": "XUSB_GAMEPAD_START", "BACK": "XUSB_GAMEPAD_BACK",
    "DPAD_UP": "XUSB_GAMEPAD_DPAD_UP", "DPAD_DOWN": "XUSB_GAMEPAD_DPAD_DOWN",
    "DPAD_LEFT": "XUSB_GAMEPAD_DPAD_LEFT", "DPAD_RIGHT": "XUSB_GAMEPAD_DPAD_RIGHT",
}


class _FakeButtons:
    pass


for _n, _a in _BTN_ATTR.items():
    setattr(_FakeButtons, _a, _n)


class FakeVG:
    """Stand-in for vgamepad used by --test: prints instead of creating a controller."""
    XUSB_BUTTON = _FakeButtons

    class VX360Gamepad:
        def __init__(self):
            self.btn, self.last = set(), None
            self.v = {"lt": 0.0, "rt": 0.0, "ls": (0.0, 0.0), "rs": (0.0, 0.0)}

        def press_button(self, button):
            self.btn.add(button)

        def release_button(self, button):
            self.btn.discard(button)

        def left_trigger_float(self, value_float):
            self.v["lt"] = value_float

        def right_trigger_float(self, value_float):
            self.v["rt"] = value_float

        def left_joystick_float(self, x_value_float, y_value_float):
            self.v["ls"] = (x_value_float, y_value_float)

        def right_joystick_float(self, x_value_float, y_value_float):
            self.v["rs"] = (x_value_float, y_value_float)

        def update(self):
            s = (tuple(sorted(self.btn)), round(self.v["lt"], 2), round(self.v["rt"], 2),
                 tuple(round(c, 2) for c in self.v["ls"]), tuple(round(c, 2) for c in self.v["rs"]))
            if s != self.last:
                self.last = s
                print(f"  [test] PAD buttons={list(s[0])} LT={s[1]} RT={s[2]} LS={s[3]} RS={s[4]}")


class PadController:
    """Same interface as Controller, but drives a virtual Xbox 360 pad."""

    def __init__(self, vg):
        self.vg = vg
        self.pad = vg.VX360Gamepad()
        self.held = {}                 # pad input name -> set of sources
        self.mode = "foot"
        self.sx = self.sy = 0.0        # left stick from the phone joystick
        self.rx = self.ry = 0.0        # right stick from touch-look
        self.look_t = 0.0
        self._apply()

    def _apply(self):
        p, active = self.pad, {n for n, s in self.held.items() if s}
        for name, attr in _BTN_ATTR.items():
            btn = getattr(self.vg.XUSB_BUTTON, attr)
            (p.press_button if name in active else p.release_button)(button=btn)
        lt = 1.0 if "LT" in active else 0.0
        rt = 1.0 if "RT" in active else 0.0
        lsy = self.sy
        if self.mode in PAD_THROTTLE_MODES:
            rt = max(rt, self.sy if self.sy > 0.15 else 0.0)
            lt = max(lt, -self.sy if self.sy < -0.15 else 0.0)
            lsy = 0.0
        p.left_trigger_float(value_float=lt)
        p.right_trigger_float(value_float=rt)
        p.left_joystick_float(x_value_float=self.sx, y_value_float=lsy)
        p.right_joystick_float(x_value_float=self.rx, y_value_float=self.ry)
        p.update()

    def action(self, name, down):
        for n in PAD_BINDINGS.get(name, ()):
            s = self.held.setdefault(n, set())
            (s.add if down else s.discard)("act:" + name)
        self._apply()

    def stick(self, x, y, edge):
        self.sx, self.sy = x, y
        self._apply()

    def look(self, dx, dy):
        def conv(v):
            v *= PAD_LOOK_GAIN * LOOK_SENSITIVITY
            if not v:
                return 0.0
            return math.copysign(min(1.0, PAD_LOOK_BOOST + abs(v)), v)
        self.rx = conv(dx)
        self.ry = -conv(dy) * (-1 if INVERT_Y else 1)
        self.look_t = time.monotonic()
        self._apply()

    def tick(self):
        """Called ~60x/s: centre the right stick when the finger stops moving."""
        if (self.rx or self.ry) and time.monotonic() - self.look_t > 0.05:
            self.rx = self.ry = 0.0
            self._apply()

    def release_all(self):
        self.held.clear()
        self.sx = self.sy = self.rx = self.ry = 0.0
        self._apply()

    def set_mode(self, mode):
        if mode in LAYOUTS:
            self.release_all()
            self.mode = mode


def make_pad_controller():
    if DRY:
        return PadController(FakeVG)
    try:
        import vgamepad as vg
    except ImportError:
        sys.exit("Gamepad mode needs:  python -m pip install vgamepad\n"
                 "(it installs a small virtual-controller driver; allow it when Windows asks)")
    try:
        return PadController(vg)
    except Exception as e:  # driver missing / not loaded
        sys.exit(f"Could not create the virtual controller ({e}).\n"
                 "The ViGEmBus driver is probably not installed: reinstall vgamepad "
                 "(python -m pip install --force-reinstall vgamepad), accept the driver "
                 "prompt, then restart Windows if it asks.")

# ==========================================================================
# Web UI (single page, served from memory)
# ==========================================================================
PAGE = r"""<!doctype html>
<html><head><meta charset="utf-8">
<meta name="viewport" content="width=device-width,initial-scale=1,maximum-scale=1,user-scalable=no,viewport-fit=cover">
<meta name="apple-mobile-web-app-capable" content="yes">
<meta name="mobile-web-app-capable" content="yes">
<title>GTA Controller</title>
<style>
*{box-sizing:border-box;-webkit-tap-highlight-color:transparent;-webkit-touch-callout:none;user-select:none}
html,body{margin:0;height:100%;overflow:hidden;background:#0b0f14;color:#dfe7ef;font-family:system-ui,sans-serif;touch-action:none;overscroll-behavior:none}
#stick,#look{position:absolute;top:0;bottom:0}
#stick{left:0;width:42%}
#look{right:0;width:58%}
#base{position:absolute;width:150px;height:150px;margin:-75px 0 0 -75px;border-radius:50%;border:2px solid #ffffff44;background:#ffffff0d;display:none;pointer-events:none}
#base.show{display:block}
#knob{position:absolute;left:50%;top:50%;width:68px;height:68px;margin:-34px 0 0 -34px;border-radius:50%;background:#ffffff55;border:2px solid #fff8}
#bar{position:absolute;top:max(6px,env(safe-area-inset-top));left:max(8px,env(safe-area-inset-left));z-index:6;display:flex;gap:6px;align-items:center;padding:5px 8px;background:#000a;border-radius:10px;font-size:12px}
#bar button,#bar select{background:#1d2733;color:#dfe7ef;border:1px solid #334;border-radius:7px;padding:6px 9px;font-size:12px}
#bar input{width:70px}
#st{opacity:.7;min-width:48px;text-align:right}
#ui{position:absolute;inset:0;pointer-events:none;z-index:3}
.btn{position:absolute;transform:translate(-50%,-50%);pointer-events:auto;touch-action:none;border:2px solid #ffffffa0;background:#161c2470;color:#fff;
  font-weight:700;padding:0;line-height:1;white-space:pre-line;display:flex;flex-direction:column;align-items:center;justify-content:center;gap:.2vh;
  text-shadow:0 1px 3px #000;box-shadow:inset 0 0 12px #0006}
.btn .lb{opacity:.85}
.btn.on{background:#ffffff55;border-color:#ffc23a;box-shadow:0 0 0 3px #ffc23a88,inset 0 0 12px #0006}
.btn.fire{background:#2b313b99;border-color:#ffffffc0}
.btn.fire.on{background:#ffc23a55}
.btn.brake{background:#7a541480;border-color:#ffd27a}
.btn.slot{background:#0d1218a0;border-radius:6px;border-color:#ffffff55;font-size:11px}
#ghost{position:absolute;left:42%;top:74%;width:150px;height:150px;margin:-75px 0 0 -75px;border-radius:50%;border:2px solid #ffffff55;
  background:#ffffff10;pointer-events:none}
#ghost::after{content:"";position:absolute;left:50%;top:50%;width:62px;height:62px;margin:-31px 0 0 -31px;border-radius:50%;background:#ffffff40;border:2px solid #ffffff90}
#base.show ~ #ghost{display:none}
#rot{display:none;position:absolute;inset:0;background:#0b0f14;z-index:10;align-items:center;justify-content:center;font-size:20px;text-align:center}
@media (orientation:portrait){#rot{display:flex}}
</style></head><body>
<div id="rot">Rotate your phone<br>to landscape</div>
<div id="stick"><div id="base"><div id="knob"></div></div><div id="ghost"></div></div>
<div id="look"></div>
<div id="ui"></div>
<div id="bar">
  <select id="mode"></select>
  <button id="back">Esc</button>
  <button id="map">Map</button>
  <label>Sens <input id="sens" type="range" min="0.3" max="3" step="0.1" value="1"></label>
  <button id="fs">&#x26F6;</button>
  <span id="st">...</span>
</div>
<script>
const CFG = __CFG__;
const $ = id => document.getElementById(id);
const token = new URLSearchParams(location.search).get('t') || '';
let ws, mode = 'foot', sens = 1;
let ax = 0, ay = 0;                       // pending look deltas (shared by touchpad + fire buttons)

function send(o){ if(ws && ws.readyState === 1) ws.send(JSON.stringify(o)); }
function connect(){
  ws = new WebSocket((location.protocol === 'https:' ? 'wss://' : 'ws://') + location.host + '/ws?t=' + encodeURIComponent(token));
  ws.onopen = () => { $('st').textContent = 'ok'; send({t:'mode', m:mode}); };
  ws.onclose = () => { $('st').textContent = 'retry'; setTimeout(connect, 1000); };
  ws.onmessage = e => {
    const m = JSON.parse(e.data);
    if(m.t === 'pong') $('st').textContent = Math.round(performance.now() - m.c) + 'ms';
  };
}
connect();
setInterval(() => send({t:'ping', c: performance.now()}), 2000);

/* ---------- buttons ---------- */
const buzz = () => navigator.vibrate && navigator.vibrate(8);
function bindButton(el, b){
  let on = false, pid = null, lx = 0, ly = 0;
  const set = v => { if(on === v) return; on = v; el.classList.toggle('on', v); send({t:'act', a:b.a, d:v?1:0}); if(v) buzz(); };
  if(b.latch){
    el.addEventListener('pointerdown', e => { e.preventDefault(); set(!on); });
    return;
  }
  el.addEventListener('pointerdown', e => {
    e.preventDefault(); el.setPointerCapture(e.pointerId);
    pid = e.pointerId; lx = e.clientX; ly = e.clientY; set(true);
  });
  if(b.look){
    el.addEventListener('pointermove', e => {
      if(e.pointerId !== pid) return;
      ax += e.clientX - lx; ay += e.clientY - ly; lx = e.clientX; ly = e.clientY;
    });
  }
  const up = () => { pid = null; set(false); };
  ['pointerup','pointercancel','lostpointercapture'].forEach(ev => el.addEventListener(ev, up));
}
function buildButtons(){
  const ui = $('ui'); ui.innerHTML = '';
  for(const b of CFG.layouts[mode]){
    const el = document.createElement('button');
    el.className = 'btn ' + (b.cls || '');
    const w = b.w || b.s;
    el.style.left = b.x + '%'; el.style.top = b.y + '%';
    el.style.width = w + 'vh'; el.style.height = b.s + 'vh';
    if(!b.cls || b.cls !== 'slot') el.style.borderRadius = b.w ? '10px' : '50%';
    const n = Math.max(b.label.length, 3);
    if(b.icon){
      const ic = document.createElement('span'); ic.className = 'ic'; ic.textContent = b.icon;
      ic.style.fontSize = (b.s * 0.38) + 'vh';
      const lb = document.createElement('span'); lb.className = 'lb'; lb.textContent = b.label;
      lb.style.fontSize = Math.max(1.8, Math.min(b.s * 0.16, 1.5 * w / n)) + 'vh';
      el.append(ic, lb);
    } else {
      el.textContent = b.label;
      el.style.fontSize = Math.min(b.s * 0.26, 1.5 * Math.min(w, b.s * 1.4) / n) + 'vh';
    }
    bindButton(el, b);
    ui.appendChild(el);
  }
}
function setMode(m){ mode = m; $('mode').value = m; send({t:'mode', m}); buildButtons(); }
for(const k of Object.keys(CFG.layouts)){
  const o = document.createElement('option'); o.value = k; o.textContent = CFG.names[k] || k; $('mode').appendChild(o);
}
$('mode').onchange = e => setMode(e.target.value);
buildButtons();

/* top bar */
$('sens').oninput = e => sens = parseFloat(e.target.value);
function tapBtn(id, action){
  const b = $(id);
  b.addEventListener('pointerdown', e => { e.preventDefault(); send({t:'act', a:action, d:1}); });
  ['pointerup','pointerleave','pointercancel'].forEach(ev => b.addEventListener(ev, () => send({t:'act', a:action, d:0})));
}
tapBtn('back', 'back'); tapBtn('map', 'pause');
$('fs').onclick = async () => {
  try { await document.documentElement.requestFullscreen(); await screen.orientation.lock('landscape'); } catch(e){}
};

/* ---------- joystick (floating) ---------- */
const zone = $('stick'), base = $('base'), knob = $('knob');
const R = 70; let sp = null, so = {x:0, y:0}, last = '';
function stickUpdate(e){
  let dx = e.clientX - so.x, dy = e.clientY - so.y;
  const d = Math.hypot(dx, dy);
  if(d > R){ dx *= R/d; dy *= R/d; }
  knob.style.transform = `translate(${dx}px,${dy}px)`;
  const x = +(dx/R).toFixed(2), y = +(-dy/R).toFixed(2), edge = d > R*0.95;
  const key = x + ',' + y + ',' + edge;
  if(key !== last){ last = key; send({t:'stick', x, y, edge}); }
}
function stickEnd(){
  sp = null; base.classList.remove('show'); knob.style.transform = '';
  last = ''; send({t:'stick', x:0, y:0, edge:false});
}
zone.addEventListener('pointerdown', e => {
  if(sp !== null) return;
  sp = e.pointerId; zone.setPointerCapture(sp);
  so = {x:e.clientX, y:e.clientY};
  base.style.left = so.x + 'px'; base.style.top = so.y + 'px'; base.classList.add('show');
  stickUpdate(e);
});
zone.addEventListener('pointermove', e => { if(e.pointerId === sp) stickUpdate(e); });
['pointerup','pointercancel'].forEach(ev => zone.addEventListener(ev, e => { if(e.pointerId === sp) stickEnd(); }));

/* ---------- touchpad (mouse look) ---------- */
const lk = $('look'); let lp = null, lx = 0, ly = 0;
lk.addEventListener('pointerdown', e => { if(lp !== null) return; lp = e.pointerId; lk.setPointerCapture(lp); lx = e.clientX; ly = e.clientY; });
lk.addEventListener('pointermove', e => {
  if(e.pointerId !== lp) return;
  ax += e.clientX - lx; ay += e.clientY - ly; lx = e.clientX; ly = e.clientY;
});
['pointerup','pointercancel'].forEach(ev => lk.addEventListener(ev, e => { if(e.pointerId === lp) lp = null; }));
(function flush(){
  if(ax || ay){ send({t:'look', dx: ax*sens, dy: ay*sens}); ax = ay = 0; }
  requestAnimationFrame(flush);
})();

['contextmenu','gesturestart','selectstart'].forEach(ev => document.addEventListener(ev, e => { if(e.target.id !== 'mode') e.preventDefault(); }));
</script></body></html>
"""


# ==========================================================================
# Server
# ==========================================================================
def make_app(token):
    layouts = LAYOUTS
    if isinstance(ctl, PadController):      # only show buttons that exist on an Xbox pad
        layouts = {m: [b for b in bl if b["a"] in PAD_BINDINGS] for m, bl in LAYOUTS.items()}
        layouts = {m: bl for m, bl in layouts.items() if bl}
    page = PAGE.replace("__CFG__", json.dumps({"layouts": layouts, "names": MODE_NAMES, "dry": DRY}))

    async def index(request):
        if request.query.get("t") != token:
            return web.Response(status=403, text="Open the exact URL printed by the script (it contains ?t=...).")
        return web.Response(text=page, content_type="text/html")

    async def ws_handler(request):
        if request.query.get("t") != token:
            raise web.HTTPForbidden()
        ws = web.WebSocketResponse(heartbeat=10)
        await ws.prepare(request)
        print("phone connected:", request.remote)
        try:
            async for msg in ws:
                if msg.type != WSMsgType.TEXT:
                    continue
                try:
                    m = json.loads(msg.data)
                    t = m.get("t")
                    if t == "stick":
                        ctl.stick(float(m["x"]), float(m["y"]), bool(m.get("edge")))
                    elif t == "look":
                        ctl.look(float(m["dx"]), float(m["dy"]))
                    elif t == "act":
                        ctl.action(m["a"], bool(m["d"]))
                    elif t == "mode":
                        ctl.set_mode(m["m"])
                    elif t == "ping":
                        await ws.send_json({"t": "pong", "c": m.get("c")})
                except (KeyError, ValueError, TypeError) as e:
                    print("bad message:", e)
                except OSError as e:
                    print("input error:", e)
        finally:
            ctl.release_all()       # never leave keys stuck
            print("phone disconnected")
        return ws

    app = web.Application()
    app.add_routes([web.get("/", index), web.get("/ws", ws_handler)])

    if isinstance(ctl, PadController):
        async def pad_tick(app):
            async def loop():
                while True:
                    await asyncio.sleep(1 / 60)
                    ctl.tick()
            app["pad_tick"] = asyncio.create_task(loop())

        async def pad_stop(app):
            app["pad_tick"].cancel()

        app.on_startup.append(pad_tick)
        app.on_cleanup.append(pad_stop)
    return app


def lan_ip():
    s = socket.socket(socket.AF_INET, socket.SOCK_DGRAM)
    try:
        s.connect(("10.255.255.255", 1))   # UDP connect: no packet is actually sent
        return s.getsockname()[0]
    except OSError:
        return "127.0.0.1"
    finally:
        s.close()


def main():
    global LOOK_SENSITIVITY, DRY, ctl
    ap = argparse.ArgumentParser(description="Use your phone as a GTA V touch controller.")
    ap.add_argument("--gamepad", action="store_true",
                    help="act as a virtual Xbox 360 controller (needs: pip install vgamepad)")
    ap.add_argument("--test", action="store_true",
                    help="UI test mode: send NOTHING to the PC, just show events on the phone")
    ap.add_argument("--port", type=int, default=8765)
    ap.add_argument("--token", default=None, help="fixed access token (default: random each run)")
    ap.add_argument("--sens", type=float, default=LOOK_SENSITIVITY, help="base look sensitivity")
    args = ap.parse_args()
    try:
        sys.stdout.reconfigure(encoding="utf-8")   # so the QR code draws correctly
    except Exception:
        pass
    LOOK_SENSITIVITY = args.sens
    DRY = args.test
    if args.gamepad:
        ctl = make_pad_controller()
        print("\n  GAMEPAD MODE: the PC will see a virtual Xbox 360 controller.")
    token = args.token or secrets.token_urlsafe(6)

    url = f"http://{lan_ip()}:{args.port}/?t={token}"
    print("\n  GTA phone controller running." + ("   ** TEST MODE: no input is sent to this PC **" if DRY else ""))
    print("  Open this on your phone (same Wi-Fi):\n")
    print("   ", url, "\n")
    try:
        import qrcode
        qr = qrcode.QRCode(border=1)
        qr.add_data(url)
        qr.print_ascii(invert=True)
    except Exception:
        print("  (pip install qrcode  -> shows a scannable QR code here)")
    try:
        if not ctypes.windll.shell32.IsUserAnAdmin():
            print("\n  Note: not running as Administrator. If GTA ignores input, re-run as admin.")
    except Exception:
        pass
    if not DRY:
        print("\n  Click into the GTA window so it has focus. Ctrl+C here to stop.\n")
    else:
        print("\n  Touch the phone UI: every key/mouse event shows on the phone and here. Ctrl+C to stop.\n")

    try:
        web.run_app(make_app(token), host="0.0.0.0", port=args.port, print=None)
    finally:
        ctl.release_all()


if __name__ == "__main__":
    main()
