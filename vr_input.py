"""Joystick and gaze input for the VR window (Windows, standard library only).

* Joystick: the WinMM joystick API (one POV hat and 32 buttons per device). A coolie hat
  that reports as four buttons instead of a POV hat can be learned the same way.
* Gaze: ED Overlay Board's layer publishes which overlay window the user is looking at in
  the shared memory "Local\\EDOverlayBoard.Gaze.v1" (see GazeIpc.h in that project).

Windows hands joystick input to every program at the same time - the game still sees the
buttons used here. Pick ones that are unbound (or harmless) in Elite Dangerous.
"""

from __future__ import annotations

import ctypes
import json
import struct
import sys
import time
from dataclasses import asdict, dataclass, field
from pathlib import Path
from typing import Any

from i18n import T

ACTIONS = ("up", "down", "left", "right", "select", "focus_game")
ACTION_LABELS = {
    "up": "UP  (previous system)",
    "down": "DOWN  (next system)",
    "left": "LEFT  (previous place)",
    "right": "RIGHT  (next place)",
    "select": "SELECT  (copy / press)",
    "focus_game": "FOCUS ELITE  (any time)",
}
REPEATING = {"up", "down", "left", "right"}
GLOBAL_ACTIONS = {"focus_game"}  # work any time, not only while the VR window is looked at
POV_ARROWS = {0: "↑", 90: "→", 180: "↓", 270: "←"}


# ---------------------------------------------------------------------------- bindings
@dataclass
class Binding:
    kind: str  # "pov" (value = 0/90/180/270 degrees), "button" (value = 1-based number) or "keys"
    value: int
    device: int  # WinMM joystick id (-1 for "keys")
    name: str = ""  # device name, to find the device again when its id changes
    keys: list[int] = field(default_factory=list)  # "keys": virtual-key codes held together

    def label(self) -> str:
        if self.kind == "keys":
            return "  +  ".join(key_name(vk) for vk in self.keys) + "  ·  " + T("keyboard")
        what = f"Hat {POV_ARROWS.get(self.value, self.value)}" if self.kind == "pov" else T("Button {n}", n=self.value)
        return f"{what}  ·  {self.name or T('joystick {n}', n=self.device + 1)}"


def keys_binding(keys: list[int]) -> Binding:
    return Binding("keys", 0, -1, "", list(keys))


@dataclass
class Snapshot:
    pov: int | None  # hundredths of a degree, None = centered
    buttons: int  # bit mask, bit 0 = button 1


@dataclass
class JoyConfig:
    enabled: bool = True
    overlay_window: str = ""  # name of the window in ED Overlay Board; "" = any name containing "riches"
    bindings: dict[str, Binding] = field(default_factory=dict)
    take_focus: bool = True  # take the focus from Elite while the VR window is looked at


def load_joy_config(path: Path) -> JoyConfig | None:
    try:
        data = json.loads(path.read_text(encoding="utf-8"))
        bindings = {a: Binding(**b) for a, b in data.get("bindings", {}).items() if a in ACTIONS and b}
        return JoyConfig(
            bool(data.get("enabled", True)), str(data.get("overlay_window", "")), bindings, bool(data.get("take_focus", True))
        )
    except (OSError, ValueError, TypeError, AttributeError):
        return None


def save_joy_config(path: Path, config: JoyConfig) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    data = {
        "enabled": config.enabled,
        "overlay_window": config.overlay_window,
        "bindings": {a: asdict(b) for a, b in config.bindings.items()},
        "take_focus": config.take_focus,
    }
    path.write_text(json.dumps(data, indent=2, ensure_ascii=False), encoding="utf-8")


def default_bindings(device: int, name: str) -> dict[str, Binding]:
    """Coolie hat = the POV hat, select = button 1 (trigger) of the first joystick."""
    pov = {"up": 0, "right": 90, "down": 180, "left": 270}
    bindings = {action: Binding("pov", angle, device, name) for action, angle in pov.items()}
    bindings["select"] = Binding("button", 1, device, name)
    return bindings


def _angle_diff(a: float, b: float) -> float:
    return abs((a - b + 180.0) % 360.0 - 180.0)


def pressed_actions(
    bindings: dict[str, Binding], snapshots: dict[int, Snapshot | None], keys_down: set[int] | frozenset[int] = frozenset()
) -> set[str]:
    """Actions whose binding is currently held. Hat diagonals count for neither direction."""
    pressed = set()
    for action, binding in bindings.items():
        if binding.kind == "keys":
            if binding.keys and all(vk in keys_down for vk in binding.keys):
                pressed.add(action)
            continue
        snap = snapshots.get(binding.device)
        if snap is None:
            continue
        if binding.kind == "button":
            if snap.buttons >> (binding.value - 1) & 1:
                pressed.add(action)
        elif binding.kind == "pov" and snap.pov is not None:
            if _angle_diff(snap.pov / 100.0, binding.value) < 22.5:
                pressed.add(action)
    return pressed


def detect_new_input(baseline: dict[int, Snapshot | None], current: dict[int, Snapshot | None]) -> tuple[str, int, int] | None:
    """The first button / hat direction pressed since `baseline`: (kind, value, device)."""
    for device, snap in current.items():
        if snap is None:
            continue
        before = baseline.get(device) or Snapshot(None, 0)
        new_buttons = snap.buttons & ~before.buttons
        if new_buttons:
            return "button", (new_buttons & -new_buttons).bit_length(), device
        if snap.pov is not None and before.pov is None:
            angle = int(round(snap.pov / 100.0 / 90.0)) * 90 % 360
            return "pov", angle, device
    return None


def still_held(baseline: dict[int, Snapshot | None], current: dict[int, Snapshot | None]) -> dict[int, Snapshot | None]:
    """Shrink a learning baseline to what is still held, so a released input can be learned."""
    result: dict[int, Snapshot | None] = {}
    for device, snap in current.items():
        before = baseline.get(device)
        if snap is None or before is None:
            result[device] = Snapshot(None, 0) if snap is not None else None
            continue
        result[device] = Snapshot(snap.pov if before.pov is not None else None, snap.buttons & before.buttons)
    return result


# ------------------------------------------------------------------------------ keyboard
MODIFIER_KEYS = (0x11, 0x12, 0x10, 0x5B)  # Ctrl, Alt, Shift, Win - in this order in a combination
_SKIPPED_KEYS = {0x01, 0x02, 0x04, 0x05, 0x06, 0x5C, 0xA0, 0xA1, 0xA2, 0xA3, 0xA4, 0xA5}  # mouse, L/R duplicates
_KEY_NAMES = {
    0x10: "Shift", 0x11: "Ctrl", 0x12: "Alt", 0x5B: "Win", 0x08: "Backspace", 0x09: "Tab", 0x0D: "Enter",
    0x13: "Pause", 0x14: "Caps Lock", 0x1B: "Esc", 0x20: "Space", 0x21: "Page Up", 0x22: "Page Down", 0x23: "End",
    0x24: "Home", 0x25: "Left", 0x26: "Up", 0x27: "Right", 0x28: "Down", 0x2C: "Print", 0x2D: "Insert", 0x2E: "Delete",
    0x90: "Num Lock", 0x91: "Scroll Lock",
}


def key_name(vk: int) -> str:
    if vk in _KEY_NAMES:
        return T(_KEY_NAMES[vk])
    if 0x30 <= vk <= 0x39 or 0x41 <= vk <= 0x5A:
        return chr(vk)
    if 0x60 <= vk <= 0x69:
        return f"Num {vk - 0x60}"
    if 0x70 <= vk <= 0x87:
        return f"F{vk - 0x6F}"
    if sys.platform == "win32":  # punctuation etc.: the name of the key on this keyboard layout
        try:
            user32 = ctypes.windll.user32
            scan = user32.MapVirtualKeyW(vk, 0)
            buffer = ctypes.create_unicode_buffer(32)
            if scan and user32.GetKeyNameTextW(scan << 16, buffer, 32):
                return buffer.value
        except (AttributeError, OSError):
            pass
    return f"Key {vk:#04x}"


def detect_new_keys(baseline: set[int], current: set[int]) -> list[int] | None:
    """A key combination: the first non-modifier key pressed since `baseline`, plus held modifiers."""
    new = sorted(vk for vk in current - baseline if vk not in MODIFIER_KEYS)
    if not new:
        return None
    return [vk for vk in MODIFIER_KEYS if vk in current] + [new[0]]


class KeyboardReader:
    """Keys held right now, system-wide (GetAsyncKeyState: also while Elite has the focus)."""

    def __init__(self) -> None:
        self.available = sys.platform == "win32"
        if self.available:
            self._state = ctypes.windll.user32.GetAsyncKeyState
            self._state.argtypes = [ctypes.c_int]
            self._state.restype = ctypes.c_short

    def read(self, keys: set[int]) -> set[int]:
        if not self.available:
            return set()
        return {vk for vk in keys if self._state(vk) & 0x8000}

    def read_all(self) -> set[int]:
        return self.read({vk for vk in range(0x01, 0xFF) if vk not in _SKIPPED_KEYS})


class Repeater:
    """Turns held inputs into actions: once on press, then auto-repeat for directions.

    `track()` is used while the window is not looked at: inputs pressed meanwhile are
    remembered as already held, so e.g. a trigger held for firing never selects anything.
    """

    def __init__(self, delay: float = 0.45, rate: float = 0.16) -> None:
        self.delay, self.rate = delay, rate
        self.held: dict[str, float] = {}  # action -> next repeat time (inf = no repeat)

    def update(self, pressed: set[str], now: float) -> list[str]:
        fired = []
        for action in sorted(pressed):
            if action not in self.held:
                fired.append(action)
                self.held[action] = now + self.delay if action in REPEATING else float("inf")
            elif now >= self.held[action]:
                fired.append(action)
                self.held[action] = now + self.rate
        self._release(pressed)
        return fired

    def track(self, pressed: set[str]) -> None:
        for action in pressed:
            self.held.setdefault(action, float("inf"))
        self._release(pressed)

    def _release(self, pressed: set[str]) -> None:
        for action in list(self.held):
            if action not in pressed:
                del self.held[action]


# ------------------------------------------------------------------------- WinMM joystick
class JOYINFOEX(ctypes.Structure):
    _fields_ = [(name, ctypes.c_uint32) for name in (
        "dwSize", "dwFlags", "dwXpos", "dwYpos", "dwZpos", "dwRpos", "dwUpos", "dwVpos",
        "dwButtons", "dwButtonNumber", "dwPOV", "dwReserved1", "dwReserved2",
    )]


class JOYCAPSW(ctypes.Structure):
    _fields_ = (
        [("wMid", ctypes.c_uint16), ("wPid", ctypes.c_uint16), ("szPname", ctypes.c_wchar * 32)]
        + [(name, ctypes.c_uint) for name in (
            "wXmin", "wXmax", "wYmin", "wYmax", "wZmin", "wZmax", "wNumButtons", "wPeriodMin", "wPeriodMax",
            "wRmin", "wRmax", "wUmin", "wUmax", "wVmin", "wVmax", "wCaps", "wMaxAxes", "wNumAxes", "wMaxButtons",
        )]
        + [("szRegKey", ctypes.c_wchar * 32), ("szOEMVxD", ctypes.c_wchar * 260)]
    )


JOY_RETURNBUTTONS, JOY_RETURNPOVCTS, JOY_RETURNPOV = 0x80, 0x200, 0x40


class JoystickReader:
    def __init__(self) -> None:
        self._names: dict[int, str] = {}
        self.available = False
        if sys.platform != "win32":
            return
        try:
            self._winmm = ctypes.WinDLL("winmm")
            self._winmm.joyGetPosEx.argtypes = [ctypes.c_uint, ctypes.POINTER(JOYINFOEX)]
            self._winmm.joyGetPosEx.restype = ctypes.c_uint
            self._winmm.joyGetDevCapsW.argtypes = [ctypes.c_size_t, ctypes.POINTER(JOYCAPSW), ctypes.c_uint]
            self._winmm.joyGetDevCapsW.restype = ctypes.c_uint
            self._winmm.joyGetNumDevs.restype = ctypes.c_uint
            self.available = True
        except (OSError, AttributeError):
            pass

    def read(self, device: int) -> Snapshot | None:
        if not self.available:
            return None
        info = JOYINFOEX()
        info.dwSize = ctypes.sizeof(JOYINFOEX)
        info.dwFlags = JOY_RETURNBUTTONS | JOY_RETURNPOV | JOY_RETURNPOVCTS
        if self._winmm.joyGetPosEx(device, ctypes.byref(info)) != 0:
            return None
        pov = info.dwPOV if info.dwPOV < 36000 else None  # 0xFFFF = centered
        return Snapshot(pov, info.dwButtons)

    def read_all(self) -> dict[int, Snapshot | None]:
        if not self.available:
            return {}
        count = min(int(self._winmm.joyGetNumDevs()), 16)
        return {device: snap for device in range(count) if (snap := self.read(device)) is not None}

    def name(self, device: int) -> str:
        if device in self._names:
            return self._names[device]
        name = f"Joystick {device + 1}"
        caps = JOYCAPSW()
        if self.available and self._winmm.joyGetDevCapsW(device, ctypes.byref(caps), ctypes.sizeof(caps)) == 0:
            name = self._oem_name(caps.wMid, caps.wPid) or caps.szPname or name
        self._names[device] = name
        return name

    @staticmethod
    def _oem_name(vid: int, pid: int) -> str:
        """The product name Windows shows in the game controller settings."""
        try:
            import winreg

            key = rf"System\CurrentControlSet\Control\MediaProperties\PrivateProperties\Joystick\OEM\VID_{vid:04X}&PID_{pid:04X}"
            for root in (winreg.HKEY_CURRENT_USER, winreg.HKEY_LOCAL_MACHINE):
                try:
                    with winreg.OpenKey(root, key) as handle:
                        return str(winreg.QueryValueEx(handle, "OEMName")[0])
                except OSError:
                    continue
        except ImportError:
            pass
        return ""

    def resolve(self, bindings: dict[str, Binding]) -> None:
        """If a device got a different id (replugged, reboot), find it again by name."""
        devices = {device: self.name(device) for device in self.read_all()}
        for binding in bindings.values():
            if devices.get(binding.device) == binding.name or not binding.name:
                continue
            for device, name in devices.items():
                if name == binding.name:
                    binding.device = device
                    break


# --------------------------------------------------------------------------------- gaze
GAZE_MAPPING = "Local\\EDOverlayBoard.Gaze.v1"
GAZE_MAGIC, GAZE_VERSION, GAZE_MAX = 0x5A41474F, 1, 16
GAZE_HEADER = struct.Struct("<IIiIQ")  # magic, version, sequence, count, heartbeat
GAZE_ENTRY = struct.Struct("<64sIIII")  # name, active, shown, looked, reserved
GAZE_SIZE = GAZE_HEADER.size + GAZE_ENTRY.size * GAZE_MAX

# gaze states
LOOKING, NOT_LOOKING, NO_WINDOW, NO_GAME = "looking", "not looking", "window not found", "VR not running"


def parse_gaze(data: bytes, now_ms: int) -> list[tuple[str, bool, bool]] | None:
    """[(window name, shown, looked)] from a snapshot of the mapping, None if stale/invalid."""
    magic, version, sequence, count, heartbeat = GAZE_HEADER.unpack_from(data, 0)
    if magic != GAZE_MAGIC or version != GAZE_VERSION or sequence & 1:
        return None
    if heartbeat == 0 or now_ms - heartbeat > 1000:
        return None
    windows = []
    for i in range(min(count, GAZE_MAX)):
        name, active, shown, looked, _ = GAZE_ENTRY.unpack_from(data, GAZE_HEADER.size + i * GAZE_ENTRY.size)
        if active:
            windows.append((name.split(b"\0", 1)[0].decode("utf-8", errors="replace"), bool(shown), bool(looked)))
    return windows


def gaze_state(windows: list[tuple[str, bool, bool]] | None, window_name: str) -> str:
    if windows is None:
        return NO_GAME
    wanted = window_name.strip().lower()
    matches = [w for w in windows if (w[0].strip().lower() == wanted if wanted else "riches" in w[0].lower())]
    if not matches:
        return NO_WINDOW
    return LOOKING if any(looked for _, _, looked in matches) else NOT_LOOKING


class GazeReader:
    def __init__(self) -> None:
        self._address: int | None = None
        self._next_try = 0.0
        self.available = sys.platform == "win32"
        if self.available:
            kernel32 = ctypes.WinDLL("kernel32", use_last_error=True)
            self._open_mapping = kernel32.OpenFileMappingW
            self._open_mapping.argtypes = [ctypes.c_uint32, ctypes.c_int, ctypes.c_wchar_p]
            self._open_mapping.restype = ctypes.c_void_p
            self._map_view = kernel32.MapViewOfFile
            self._map_view.argtypes = [ctypes.c_void_p, ctypes.c_uint32, ctypes.c_uint32, ctypes.c_uint32, ctypes.c_size_t]
            self._map_view.restype = ctypes.c_void_p
            self._ticks = kernel32.GetTickCount64
            self._ticks.restype = ctypes.c_uint64

    def _open(self) -> bool:
        if self._address is not None:
            return True
        if not self.available or time.monotonic() < self._next_try:
            return False
        self._next_try = time.monotonic() + 2.0
        FILE_MAP_READ = 0x0004
        handle = self._open_mapping(FILE_MAP_READ, 0, GAZE_MAPPING)
        if not handle:
            return False  # the game (with the layer) has not run yet
        address = self._map_view(handle, FILE_MAP_READ, 0, 0, GAZE_SIZE)
        if not address:
            return False
        self._address = address  # handle stays open: the mapping lives on across game restarts
        return True

    def windows(self) -> list[tuple[str, bool, bool]] | None:
        if not self._open():
            return None
        assert self._address is not None
        for _ in range(3):  # a write may be in progress: read again
            before = ctypes.c_long.from_address(self._address + 8).value
            data = ctypes.string_at(self._address, GAZE_SIZE)
            if before == ctypes.c_long.from_address(self._address + 8).value and not before & 1:
                return parse_gaze(data, int(self._ticks()))
        return None

    def state(self, window_name: str) -> str:
        return gaze_state(self.windows(), window_name)


# --------------------------------------------------------------------------- clicks
WM_LBUTTONDOWN, WM_LBUTTONUP, WM_LBUTTONDBLCLK, WM_NCDESTROY, GWLP_WNDPROC = 0x0201, 0x0202, 0x0203, 0x0082, -4


def click_position(lparam: int) -> tuple[int, int]:
    """Client coordinates (signed 16 bit each) from a mouse message's lParam."""
    return ctypes.c_int16(lparam & 0xFFFF).value, ctypes.c_int16((lparam >> 16) & 0xFFFF).value


class ClickHook:
    """Clicks on Tk widgets taken straight from the window messages.

    ED Overlay Board sends clicks as posted messages (move, down, up). Tk takes the position
    from the message but the button state from GetKeyState - the real mouse, which posted
    messages do not change. Whether such a click reaches a tk.Button therefore depends on what
    Tk believes the real mouse is doing, and it stops working after other input (joystick, the
    real cursor). This hook subclasses the widget windows and reports every down + up pair on
    the same window, independent of Tk's pointer state. Messages are only recorded here; the
    Tk side handles them from its own event loop (`take()`), never inside the window procedure.
    """

    def __init__(self) -> None:
        self.available = sys.platform == "win32"
        self._clicks: list[tuple[int, int, int]] = []  # hwnd, x, y
        self._original: dict[int, int] = {}
        self._down: set[int] = set()
        if not self.available:
            return
        try:
            from ctypes import wintypes

            user32 = ctypes.WinDLL("user32")
            lresult = ctypes.c_ssize_t
            self._set_proc = user32.SetWindowLongPtrW
            self._set_proc.argtypes = [wintypes.HWND, ctypes.c_int, ctypes.c_void_p]
            self._set_proc.restype = ctypes.c_void_p
            self._call_proc = user32.CallWindowProcW
            self._call_proc.argtypes = [ctypes.c_void_p, wintypes.HWND, wintypes.UINT, wintypes.WPARAM, wintypes.LPARAM]
            self._call_proc.restype = lresult
            proc_type = ctypes.WINFUNCTYPE(lresult, wintypes.HWND, wintypes.UINT, wintypes.WPARAM, wintypes.LPARAM)
            self._proc = proc_type(self._window_proc)  # kept alive as long as the hook
            self._proc_address = ctypes.cast(self._proc, ctypes.c_void_p).value
        except (OSError, AttributeError):
            self.available = False

    def attach(self, hwnd: int) -> bool:
        if not self.available or not hwnd:
            return False
        if hwnd in self._original:
            return True
        original = self._set_proc(hwnd, GWLP_WNDPROC, self._proc_address)
        if not original:
            return False
        self._original[hwnd] = original
        return True

    def _window_proc(self, hwnd: int | None, msg: int, wparam: int, lparam: int) -> int:
        key = hwnd or 0
        original = self._original.get(key)
        if original is None:  # cannot happen - but never leave a message unhandled
            return 0
        try:
            if msg in (WM_LBUTTONDOWN, WM_LBUTTONDBLCLK):  # a quick second tap arrives as a double click
                self._down.add(key)
            elif msg == WM_LBUTTONUP and key in self._down:
                self._down.discard(key)
                self._clicks.append((key, *click_position(lparam)))
            elif msg == WM_NCDESTROY:
                self._set_proc(key, GWLP_WNDPROC, original)
                del self._original[key]
                self._down.discard(key)
        except Exception:  # noqa: BLE001 - an exception must not escape into Windows
            pass
        return self._call_proc(original, hwnd, msg, wparam, lparam)

    def take(self) -> list[tuple[int, int, int]]:
        clicks, self._clicks = self._clicks, []
        return clicks


# ---------------------------------------------------------------------------- focus
GAME_PROCESSES = ("elitedangerous64.exe",)


class FocusPolicy:
    """When to take the focus from the game and when to give it back (no Windows calls).

    Looked at for `dwell` seconds -> take; looked away for `grace` seconds -> give back.
    A short glance therefore never takes the game's controls away.
    """

    def __init__(self, dwell: float = 0.5, grace: float = 0.3) -> None:
        self.dwell, self.grace = dwell, grace
        self._looking_since: float | None = None
        self._away_since: float | None = None
        self._suppressed = False

    def suppress(self) -> None:
        """Focus moved to the game on purpose: do not take it again until the user looks away."""
        self._suppressed = True

    def update(self, looking: bool, now: float) -> str:
        """"take", "give back" or "" (nothing to do)."""
        if looking:
            self._away_since = None
            if self._suppressed:
                return ""
            if self._looking_since is None:
                self._looking_since = now
            return "take" if now - self._looking_since >= self.dwell else ""
        self._looking_since = None
        self._suppressed = False
        if self._away_since is None:
            self._away_since = now
        return "give back" if now - self._away_since >= self.grace else ""


class FocusSwitcher:
    """Moves the keyboard / joystick focus between Elite Dangerous and the VR window.

    Elite ignores joystick input while its window is not in the foreground. Windows only lets
    the foreground program hand the focus on, so the thread input is attached to the game's
    thread for the switch (no simulated key presses that Elite could see).
    """

    def __init__(self) -> None:
        self.available = sys.platform == "win32"
        self.game: int | None = None  # game window we took the focus from
        self.failed = False  # last attempt was refused by Windows
        if not self.available:
            return
        from ctypes import wintypes

        self._user32 = ctypes.WinDLL("user32", use_last_error=True)
        self._kernel32 = ctypes.WinDLL("kernel32", use_last_error=True)
        u, k = self._user32, self._kernel32
        u.GetForegroundWindow.restype = wintypes.HWND
        u.GetWindowThreadProcessId.argtypes = [wintypes.HWND, ctypes.POINTER(wintypes.DWORD)]
        u.GetWindowThreadProcessId.restype = wintypes.DWORD
        u.AttachThreadInput.argtypes = [wintypes.DWORD, wintypes.DWORD, wintypes.BOOL]
        u.SetForegroundWindow.argtypes = [wintypes.HWND]
        u.BringWindowToTop.argtypes = [wintypes.HWND]
        u.IsWindow.argtypes = [wintypes.HWND]
        u.GetAncestor.argtypes = [wintypes.HWND, wintypes.UINT]
        u.GetAncestor.restype = wintypes.HWND
        k.OpenProcess.argtypes = [wintypes.DWORD, wintypes.BOOL, wintypes.DWORD]
        k.OpenProcess.restype = wintypes.HANDLE
        k.QueryFullProcessImageNameW.argtypes = [wintypes.HANDLE, wintypes.DWORD, wintypes.LPWSTR, ctypes.POINTER(wintypes.DWORD)]
        k.CloseHandle.argtypes = [wintypes.HANDLE]
        k.GetCurrentThreadId.restype = wintypes.DWORD
        k.GetCurrentProcessId.restype = wintypes.DWORD
        self._wintypes = wintypes

    @property
    def holding(self) -> bool:
        return self.game is not None

    def _pid(self, hwnd: int) -> tuple[int, int]:
        pid = self._wintypes.DWORD()
        thread = self._user32.GetWindowThreadProcessId(hwnd, ctypes.byref(pid))
        return thread, pid.value

    def _process_name(self, pid: int) -> str:
        PROCESS_QUERY_LIMITED_INFORMATION = 0x1000
        handle = self._kernel32.OpenProcess(PROCESS_QUERY_LIMITED_INFORMATION, False, pid)
        if not handle:
            return ""
        try:
            size = self._wintypes.DWORD(1024)
            buffer = ctypes.create_unicode_buffer(size.value)
            if not self._kernel32.QueryFullProcessImageNameW(handle, 0, buffer, ctypes.byref(size)):
                return ""
            return buffer.value.rsplit("\\", 1)[-1].lower()
        finally:
            self._kernel32.CloseHandle(handle)

    def foreground(self) -> int:
        return self._user32.GetForegroundWindow() or 0 if self.available else 0

    def game_in_front(self) -> bool:
        hwnd = self.foreground()
        return bool(hwnd) and self._process_name(self._pid(hwnd)[1]) in GAME_PROCESSES

    def ours_in_front(self) -> bool:
        hwnd = self.foreground()
        return bool(hwnd) and self._pid(hwnd)[1] == self._kernel32.GetCurrentProcessId()

    def _activate(self, hwnd: int) -> bool:
        """Bring `hwnd` (a window of this process or the game) to the foreground."""
        front = self.foreground()
        if front == hwnd:
            return True
        own_thread = self._kernel32.GetCurrentThreadId()
        front_thread = self._pid(front)[0] if front else 0
        attached = bool(front_thread and front_thread != own_thread and self._user32.AttachThreadInput(own_thread, front_thread, True))
        try:
            self._user32.BringWindowToTop(hwnd)
            self._user32.SetForegroundWindow(hwnd)
        finally:
            if attached:
                self._user32.AttachThreadInput(own_thread, front_thread, False)
        return self.foreground() == hwnd

    def take(self, hwnd: int) -> bool:
        """Take the focus from the game. Does nothing (False) if the game is not in front."""
        if not self.available or self.holding or not self.game_in_front():
            return False
        game = self.foreground()
        if self._activate(hwnd):
            self.game = game
            self.failed = False
            return True
        self.failed = True
        return False

    def give_back(self) -> None:
        """Return the focus to the game - only if it is still with us (the user may have moved on)."""
        game, self.game = self.game, None
        if game and self._user32.IsWindow(game) and self.ours_in_front():
            self._activate(game)

    def check(self) -> None:
        """Forget the game window when the focus went somewhere else meanwhile (alt-tab, click)."""
        if self.holding and not self.ours_in_front():
            self.game = None

    def find_game(self) -> int:
        """The game's main window (visible top-level window of the game process), 0 if not running."""
        if not self.available:
            return 0
        from ctypes import wintypes

        found: list[int] = []
        user32 = self._user32
        user32.IsWindowVisible.argtypes = [wintypes.HWND]
        user32.GetWindow.argtypes = [wintypes.HWND, wintypes.UINT]
        user32.GetWindow.restype = wintypes.HWND
        names: dict[int, str] = {}
        GW_OWNER = 4

        @ctypes.WINFUNCTYPE(wintypes.BOOL, wintypes.HWND, wintypes.LPARAM)
        def visit(hwnd: int, _param: int) -> bool:
            if hwnd and user32.IsWindowVisible(hwnd) and not user32.GetWindow(hwnd, GW_OWNER):
                pid = self._pid(hwnd)[1]
                if pid not in names:
                    names[pid] = self._process_name(pid)
                if names[pid] in GAME_PROCESSES:
                    found.append(hwnd)
                    return False
            return True

        user32.EnumWindows.argtypes = [ctypes.c_void_p, wintypes.LPARAM]
        user32.EnumWindows(visit, 0)
        return found[0] if found else 0

    def focus_game(self) -> bool:
        """Bring the game to the foreground (hotkey). True if it is in front afterwards."""
        if not self.available:
            return False
        game = self.find_game()
        self.game = None  # whatever we held: the game has it now (no give-back later)
        self.failed = False
        return bool(game) and self._activate(game)
