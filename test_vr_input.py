import ctypes
import sys
import tempfile
import unittest
from pathlib import Path

from vr_input import (
    GAZE_ENTRY,
    GAZE_HEADER,
    GAZE_MAGIC,
    GAZE_MAPPING,
    GAZE_SIZE,
    LOOKING,
    NO_GAME,
    NO_WINDOW,
    NOT_LOOKING,
    Binding,
    ClickHook,
    FocusPolicy,
    GazeReader,
    JoyConfig,
    Repeater,
    Snapshot,
    click_position,
    detect_new_keys,
    key_name,
    keys_binding,
    default_bindings,
    detect_new_input,
    gaze_state,
    load_joy_config,
    parse_gaze,
    pressed_actions,
    save_joy_config,
    still_held,
)


def gaze_bytes(windows, heartbeat=1000, sequence=2, magic=GAZE_MAGIC):
    data = bytearray(GAZE_SIZE)
    GAZE_HEADER.pack_into(data, 0, magic, 1, sequence, 16, heartbeat)
    for i, (name, shown, looked) in enumerate(windows):
        GAZE_ENTRY.pack_into(data, GAZE_HEADER.size + i * GAZE_ENTRY.size, name.encode(), 1, shown, looked, 0)
    return bytes(data)


class InputTests(unittest.TestCase):
    def setUp(self) -> None:
        self.bindings = default_bindings(0, "T.Flight Hotas X")

    def test_pov_directions_and_trigger(self) -> None:
        self.assertEqual(pressed_actions(self.bindings, {0: Snapshot(0, 0)}), {"up"})
        self.assertEqual(pressed_actions(self.bindings, {0: Snapshot(27000, 1)}), {"left", "select"})
        self.assertEqual(pressed_actions(self.bindings, {0: Snapshot(4500, 0)}), set())  # diagonal
        self.assertEqual(pressed_actions(self.bindings, {0: None}), set())  # unplugged

    def test_hat_as_buttons(self) -> None:
        bindings = {"up": Binding("button", 5, 1), "select": Binding("button", 1, 0)}
        self.assertEqual(pressed_actions(bindings, {0: Snapshot(None, 0), 1: Snapshot(None, 0b10000)}), {"up"})

    def test_learning_detects_new_presses_only(self) -> None:
        baseline = {0: Snapshot(None, 0b1), 1: Snapshot(None, 0)}
        self.assertIsNone(detect_new_input(baseline, {0: Snapshot(None, 0b1), 1: Snapshot(None, 0)}))
        self.assertEqual(detect_new_input(baseline, {0: Snapshot(None, 0b101), 1: Snapshot(None, 0)}), ("button", 3, 0))
        self.assertEqual(detect_new_input(baseline, {0: Snapshot(8900, 0b1), 1: Snapshot(None, 0)}), ("pov", 90, 0))

    def test_released_input_can_be_learned_again(self) -> None:
        baseline = {0: Snapshot(None, 0b1)}  # trigger held when LEARN was clicked
        baseline = still_held(baseline, {0: Snapshot(None, 0)})  # released
        self.assertEqual(detect_new_input(baseline, {0: Snapshot(None, 0b1)}), ("button", 1, 0))

    def test_repeater_fires_on_press_and_repeats_directions(self) -> None:
        r = Repeater(delay=0.4, rate=0.1)
        self.assertEqual(r.update({"down", "select"}, 0.0), ["down", "select"])
        self.assertEqual(r.update({"down", "select"}, 0.2), [])
        self.assertEqual(r.update({"down", "select"}, 0.41), ["down"])  # select never repeats
        self.assertEqual(r.update({"down"}, 0.52), ["down"])
        self.assertEqual(r.update(set(), 0.6), [])
        self.assertEqual(r.update({"select"}, 0.7), ["select"])

    def test_input_held_while_looking_away_never_fires(self) -> None:
        r = Repeater()
        r.track({"select"})  # trigger pulled (firing) before looking at the window
        self.assertEqual(r.update({"select"}, 1.0), [])
        self.assertEqual(r.update(set(), 1.1), [])
        self.assertEqual(r.update({"select"}, 1.2), ["select"])

    def test_config_round_trip(self) -> None:
        with tempfile.TemporaryDirectory() as folder:
            path = Path(folder, "joystick.json")
            save_joy_config(path, JoyConfig(True, "Roard to Riches", self.bindings))
            config = load_joy_config(path)
        self.assertEqual(config.bindings, self.bindings)
        self.assertEqual(config.overlay_window, "Roard to Riches")
        self.assertTrue(config.take_focus)
        self.assertIsNone(load_joy_config(Path("missing.json")))

    def test_take_focus_is_saved(self) -> None:
        with tempfile.TemporaryDirectory() as folder:
            path = Path(folder, "joystick.json")
            save_joy_config(path, JoyConfig(True, "", self.bindings, take_focus=False))
            self.assertFalse(load_joy_config(path).take_focus)
            path.write_text('{"enabled": true, "bindings": {}}', encoding="utf-8")  # older file
            self.assertTrue(load_joy_config(path).take_focus)


class KeyboardBindingTests(unittest.TestCase):
    def test_combination_detection_and_press(self) -> None:
        self.assertIsNone(detect_new_keys(set(), {0x11, 0x12}))  # modifiers alone: keep waiting
        self.assertEqual(detect_new_keys({0x45}, {0x11, 0x12, 0x45}), None)  # E was already held
        combo = detect_new_keys(set(), {0x12, 0x11, 0x45})
        self.assertEqual(combo, [0x11, 0x12, 0x45])  # Ctrl, Alt, E
        binding = keys_binding(combo)
        self.assertEqual(binding.label(), "Ctrl  +  Alt  +  E  ·  keyboard")
        bindings = {"focus_game": binding}
        self.assertEqual(pressed_actions(bindings, {}, {0x11, 0x12, 0x45, 0x10}), {"focus_game"})
        self.assertEqual(pressed_actions(bindings, {}, {0x11, 0x45}), set())
        self.assertEqual(key_name(0x70), "F1")

    def test_keys_binding_round_trip(self) -> None:
        with tempfile.TemporaryDirectory() as folder:
            path = Path(folder, "joystick.json")
            save_joy_config(path, JoyConfig(True, "", {"focus_game": keys_binding([0x11, 0x46])}))
            self.assertEqual(load_joy_config(path).bindings["focus_game"].keys, [0x11, 0x46])


class FocusPolicyTests(unittest.TestCase):
    def test_suppressed_until_looking_away(self) -> None:
        policy = FocusPolicy(dwell=0.5, grace=0.3)
        policy.update(True, 0.0)
        policy.suppress()  # focus given to Elite by hotkey while looking at the window
        self.assertEqual(policy.update(True, 5.0), "")
        policy.update(False, 5.1)
        policy.update(True, 5.2)
        self.assertEqual(policy.update(True, 5.7), "take")

    def test_dwell_and_grace(self) -> None:
        policy = FocusPolicy(dwell=0.5, grace=0.3)
        self.assertEqual(policy.update(True, 10.0), "")
        self.assertEqual(policy.update(True, 10.4), "")  # a glance does not take the focus
        self.assertEqual(policy.update(True, 10.5), "take")
        self.assertEqual(policy.update(False, 11.0), "")
        self.assertEqual(policy.update(True, 11.1), "")  # back within the grace time: keep it, dwell restarts
        self.assertEqual(policy.update(False, 12.0), "")
        self.assertEqual(policy.update(False, 12.3), "give back")


class GazeTests(unittest.TestCase):
    def test_parse_and_match(self) -> None:
        windows = parse_gaze(gaze_bytes([("Klemmbrett", 1, 0), ("Roard to Riches", 1, 1)]), now_ms=1500)
        self.assertEqual(windows, [("Klemmbrett", True, False), ("Roard to Riches", True, True)])
        self.assertEqual(gaze_state(windows, ""), LOOKING)  # default: name contains "riches"
        self.assertEqual(gaze_state(windows, "klemmbrett"), NOT_LOOKING)
        self.assertEqual(gaze_state(windows, "EDCopilot"), NO_WINDOW)

    def test_stale_torn_or_foreign_data_is_ignored(self) -> None:
        self.assertIsNone(parse_gaze(gaze_bytes([("Riches", 1, 1)], heartbeat=1000), now_ms=2500))  # game stopped
        self.assertIsNone(parse_gaze(gaze_bytes([("Riches", 1, 1)], heartbeat=0), now_ms=10))  # layer gone
        self.assertIsNone(parse_gaze(gaze_bytes([("Riches", 1, 1)], sequence=3), now_ms=1000))  # being written
        self.assertIsNone(parse_gaze(gaze_bytes([("Riches", 1, 1)], magic=1), now_ms=1000))
        self.assertEqual(gaze_state(None, ""), NO_GAME)

    @unittest.skipUnless(sys.platform == "win32", "Windows shared memory")
    def test_reads_the_shared_memory_written_like_the_layer(self) -> None:
        kernel32 = ctypes.WinDLL("kernel32", use_last_error=True)
        kernel32.CreateFileMappingW.restype = ctypes.c_void_p
        kernel32.CreateFileMappingW.argtypes = [ctypes.c_void_p, ctypes.c_void_p, ctypes.c_uint32, ctypes.c_uint32, ctypes.c_uint32, ctypes.c_wchar_p]
        kernel32.MapViewOfFile.restype = ctypes.c_void_p
        kernel32.MapViewOfFile.argtypes = [ctypes.c_void_p, ctypes.c_uint32, ctypes.c_uint32, ctypes.c_uint32, ctypes.c_size_t]
        kernel32.GetTickCount64.restype = ctypes.c_uint64
        INVALID_HANDLE_VALUE, PAGE_READWRITE, FILE_MAP_ALL_ACCESS = ctypes.c_void_p(-1), 0x04, 0x000F001F
        handle = kernel32.CreateFileMappingW(INVALID_HANDLE_VALUE, None, PAGE_READWRITE, 0, GAZE_SIZE, GAZE_MAPPING)
        self.assertTrue(handle)
        try:
            address = kernel32.MapViewOfFile(handle, FILE_MAP_ALL_ACCESS, 0, 0, GAZE_SIZE)
            data = gaze_bytes([("Roard to Riches", 1, 1)], heartbeat=int(kernel32.GetTickCount64()))
            ctypes.memmove(address, data, len(data))
            self.assertEqual(GazeReader().state(""), LOOKING)
            kernel32.UnmapViewOfFile(ctypes.c_void_p(address))
        finally:
            kernel32.CloseHandle(ctypes.c_void_p(handle))


class ClickHookTest(unittest.TestCase):
    def test_click_position_is_signed(self):
        self.assertEqual(click_position((20 << 16) | 10), (10, 20))
        self.assertEqual(click_position((0xFFFE << 16) | 0xFFFF), (-1, -2))

    @unittest.skipUnless(sys.platform == "win32", "Windows only")
    def test_posted_down_up_is_one_click(self):
        import tkinter as tk

        root = tk.Tk()
        try:
            label = tk.Label(root, text="x", width=10, height=3)
            label.pack()
            root.update()
            hook = ClickHook()
            hwnd = label.winfo_id()
            self.assertTrue(hook.attach(hwnd))
            post = ctypes.windll.user32.PostMessageW
            post.argtypes = [ctypes.c_void_p, ctypes.c_uint, ctypes.c_size_t, ctypes.c_ssize_t]
            post(hwnd, 0x0202, 0, (3 << 16) | 4)  # up without down: no click
            post(hwnd, 0x0201, 1, (3 << 16) | 4)
            post(hwnd, 0x0202, 0, (3 << 16) | 4)
            root.update()
            self.assertEqual(hook.take(), [(hwnd, 4, 3)])
            self.assertEqual(hook.take(), [])
        finally:
            root.destroy()


if __name__ == "__main__":
    unittest.main()
