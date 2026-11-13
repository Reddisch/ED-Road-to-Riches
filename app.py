from __future__ import annotations

import csv
import json
import math
import queue
import threading
import time
import tkinter as tk
import tkinter.font as tkfont
import urllib.error
import urllib.parse
import urllib.request
from dataclasses import asdict, dataclass
from pathlib import Path
from tkinter import filedialog, messagebox, ttk
from typing import Any

from i18n import T, set_language, system_language
from i18n import language as current_language
from vr_input import (
    ACTION_LABELS,
    ACTIONS,
    LOOKING,
    NOT_LOOKING,
    Binding,
    ClickHook,
    FocusPolicy,
    FocusSwitcher,
    GazeReader,
    GLOBAL_ACTIONS,
    KeyboardReader,
    JoyConfig,
    JoystickReader,
    Repeater,
    default_bindings,
    detect_new_input,
    detect_new_keys,
    keys_binding,
    load_joy_config,
    pressed_actions,
    save_joy_config,
    still_held,
)


APP_VERSION = "1.0.0"
PROJECT_URL = "https://github.com/Reddisch/ED-Road-to-Riches"
API_BASE = "https://spansh.co.uk/api"
# Spansh can see which tool sends the requests (and how to reach its author)
USER_AGENT = f"ED-Road-to-Riches/{APP_VERSION} (+{PROJECT_URL})"
POLL_INTERVAL_SECONDS = 2
MAX_POLL_SECONDS = 600
SETTINGS_FILE = Path.home() / ".ed_road_to_riches.json"
DATA_DIR = Path.home() / "ED Road to Riches"
SCAN_LOG_FILE = DATA_DIR / "scan_log.csv"
ROUTE_FILE = DATA_DIR / "current_route.json"
JOY_FILE = DATA_DIR / "joystick.json"
COPY_SOUND_FILE = DATA_DIR / "copy_sound.wav"  # replace it with your own .wav if you like


class SpanshAPIError(RuntimeError):
    """Raised when Spansh cannot create or return a route."""


@dataclass
class RouteSettings:
    source: str = ""
    destination: str = ""
    range_ly: float = 0.0
    radius_ly: float = 25.0
    max_systems: int = 100
    use_mapping_value: bool = False
    avoid_thargoids: bool = True
    loop: bool = True
    max_distance_to_arrival: int = 50000
    minimum_scan_value: int = 100000

    def to_payload(self) -> dict[str, str]:
        if not math.isfinite(self.range_ly) or not math.isfinite(self.radius_ly):
            raise ValueError(T("Jump range and search radius must be finite numbers."))
        if not self.source.strip():
            raise ValueError(T("Enter a source system."))
        if self.range_ly <= 0 or self.radius_ly <= 0:
            raise ValueError(T("Jump range and search radius must be greater than zero."))
        if self.max_systems < 1:
            raise ValueError(T("Maximum systems must be at least 1."))
        if self.max_distance_to_arrival < 0 or self.minimum_scan_value < 0:
            raise ValueError(T("Arrival distance and scan value cannot be negative."))
        payload = {
            "from": self.source.strip(),
            "range": _number(self.range_ly),
            "radius": _number(self.radius_ly),
            "max_results": str(self.max_systems),
            "max_distance": str(self.max_distance_to_arrival),
            "min_value": str(self.minimum_scan_value),
            "use_mapping_value": _flag(self.use_mapping_value),
            "avoid_thargoids": _flag(self.avoid_thargoids),
            "loop": _flag(self.loop),
        }
        if self.destination.strip():
            payload["to"] = self.destination.strip()
        return payload


def _number(value: float) -> str:
    return str(int(value)) if value.is_integer() else str(value)


def _flag(value: bool) -> str:
    return "1" if value else "0"


@dataclass
class BodyStop:
    name: str
    subtype: str
    terraformable: bool | None
    distance_ls: float | None
    scan_value: int | None
    mapping_value: int | None


@dataclass
class SystemStop:
    name: str
    jumps: int | None
    bodies: list[BodyStop]

    @property
    def scan_total(self) -> int:
        return sum(body.scan_value or 0 for body in self.bodies)

    @property
    def mapping_total(self) -> int:
        return sum(body.mapping_value or 0 for body in self.bodies)


def _first(mapping: dict[str, Any], *keys: str) -> Any:
    for key in keys:
        if mapping.get(key) is not None:
            return mapping[key]
    return None


def _to_float(value: Any) -> float | None:
    if isinstance(value, bool) or value is None:
        return None
    try:
        result = float(value)
    except (TypeError, ValueError):
        return None
    return result if math.isfinite(result) else None


def _to_int(value: Any) -> int | None:
    number = _to_float(value)
    return None if number is None else int(round(number))


def _to_bool(value: Any) -> bool | None:
    if value is None:
        return None
    if isinstance(value, str):
        return value.strip().lower() in {"1", "true", "yes", "y"}
    return bool(value)


def build_route_groups(data: dict[str, Any]) -> list[SystemStop]:
    """Return the route stops in order, each with its (deduplicated) bodies.

    Stops are not merged: in a loop route the source system appears again as the
    final stop, and its jump count belongs to that last leg.
    """
    route = data.get("result")
    if not isinstance(route, list):
        raise SpanshAPIError(T("Spansh returned a route without a result list."))

    stops: list[SystemStop] = []
    for system in route:
        if not isinstance(system, dict):
            continue
        stop = SystemStop(str(system.get("name", "")), _to_int(system.get("jumps")), [])
        seen: set[str] = set()
        bodies = system.get("bodies") or []
        if isinstance(bodies, list):
            for body in bodies:
                if not isinstance(body, dict):
                    continue
                body_name = str(body.get("name", ""))
                if body_name in seen:
                    continue
                seen.add(body_name)
                stop.bodies.append(
                    BodyStop(
                        name=body_name,
                        subtype=str(body.get("subtype") or ""),
                        terraformable=_to_bool(_first(body, "is_terraformable", "terraformable", "terra")),
                        distance_ls=_to_float(_first(body, "distance_to_arrival", "distance", "distance_ls")),
                        scan_value=_to_int(_first(body, "estimated_scan_value", "value", "scan_value")),
                        mapping_value=_to_int(_first(body, "estimated_mapping_value", "mapping_value")),
                    )
                )
        stop.bodies.sort(key=lambda b: (b.distance_ls is None, b.distance_ls or 0.0))
        stops.append(stop)
    return stops


def build_route_rows(data: dict[str, Any]) -> list[tuple[Any, ...]]:
    """Flatten the route for CSV export with plain, spreadsheet-friendly values."""
    return route_rows(build_route_groups(data))


def route_rows(stops: list[SystemStop]) -> list[tuple[Any, ...]]:
    rows: list[tuple[Any, ...]] = []
    for stop in stops:
        jumps = "" if stop.jumps is None else stop.jumps
        if not stop.bodies:
            rows.append((stop.name, "", "", "", "", "", "", jumps))
            continue
        for body in stop.bodies:
            rows.append(
                (
                    stop.name,
                    body.name,
                    body.subtype,
                    "" if body.terraformable is None else ("Yes" if body.terraformable else "No"),
                    "" if body.distance_ls is None else int(round(body.distance_ls)),
                    "" if body.scan_value is None else body.scan_value,
                    "" if body.mapping_value is None else body.mapping_value,
                    jumps,
                )
            )
    return rows


def format_number(value: float | int | None, decimals: int = 0) -> str:
    """Format with '.' as thousands separator (as in the German game client)."""
    if value is None:
        return "—"
    text = f"{value:,.{decimals}f}"
    return text.replace(",", "\x00").replace(".", ",").replace("\x00", ".")


def format_ls(distance: float | None) -> str:
    if distance is None:
        return "—"
    return f"{format_number(distance, 1 if distance < 10 else 0)} LS"


def format_credits(value: int | None) -> str:
    return "—" if value is None else f"{format_number(value)} CR"


def short_body_name(system_name: str, body_name: str) -> str:
    """'Eol Prou PX-T d3-1190 A 6' -> 'A 6', like the in-game system map."""
    if system_name and body_name.lower().startswith(system_name.lower() + " "):
        return body_name[len(system_name) + 1 :]
    return body_name


def parse_number(text: str) -> float:
    """Accept both '65.5' and '65,5'."""
    cleaned = text.strip().replace(" ", "")
    if "," in cleaned and "." not in cleaned:
        cleaned = cleaned.replace(",", ".")
    return float(cleaned)


JOURNAL_DIR = Path.home() / "Saved Games" / "Frontier Developments" / "Elite Dangerous"
LOCATION_EVENTS = {"Location", "FSDJump", "CarrierJump"}


@dataclass
class CommanderState:
    system: str | None = None
    jump_range_ly: float | None = None
    ship: str | None = None
    journal: Path | None = None


def read_commander_state(journal_dir: Path = JOURNAL_DIR, max_files: int = 25) -> CommanderState:
    """Read the current system and ship jump range from the Elite Dangerous journals.

    Files are scanned newest first (by modification time, because the journal file
    name format changed over the years) and each file from its last line upwards.
    """
    state = CommanderState()
    try:
        journals = sorted(journal_dir.glob("Journal.*.log"), key=lambda p: p.stat().st_mtime, reverse=True)
    except OSError:
        return state
    for journal in journals[:max_files]:
        try:
            lines = journal.read_text(encoding="utf-8", errors="replace").splitlines()
        except OSError:
            continue
        for line in reversed(lines):
            if '"event"' not in line:
                continue
            try:
                entry = json.loads(line)
            except json.JSONDecodeError:
                continue
            event = entry.get("event")
            if state.system is None and event in LOCATION_EVENTS and entry.get("StarSystem"):
                state.system = str(entry["StarSystem"])
                state.journal = journal
            elif state.jump_range_ly is None and event == "Loadout":
                state.jump_range_ly = _to_float(entry.get("MaxJumpRange"))
                state.ship = str(entry.get("ShipName") or "").strip() or entry.get("Ship")
            if state.system and state.jump_range_ly:
                return state
    return state


class JournalWatcher:
    """Follows the newest Elite Dangerous journal and returns new entries on each poll.

    The first poll reads the whole current journal (so scans and jumps made before
    the app was started count); after that only newly written lines are read. When
    the game starts a new journal file, the watcher switches to it.
    """

    def __init__(self, journal_dir: Path = JOURNAL_DIR) -> None:
        self.journal_dir = journal_dir
        self.path: Path | None = None
        self.offset = 0

    def _newest(self) -> Path | None:
        try:
            journals = list(self.journal_dir.glob("Journal.*.log"))
            return max(journals, key=lambda p: p.stat().st_mtime) if journals else None
        except OSError:
            return None

    def poll(self) -> list[dict[str, Any]]:
        newest = self._newest()
        if newest is None:
            return []
        if newest != self.path:
            self.path, self.offset = newest, 0
        try:
            with open(self.path, "rb") as file:
                file.seek(self.offset)
                data = file.read()
        except OSError:
            return []
        end = data.rfind(b"\n")
        if end < 0:
            return []  # no complete line yet
        self.offset += end + 1
        entries = []
        for line in data[: end + 1].decode("utf-8", errors="replace").splitlines():
            try:
                entry = json.loads(line)
            except json.JSONDecodeError:
                continue
            if isinstance(entry, dict):
                entries.append(entry)
        return entries


def body_key(name: str) -> str:
    return name.strip().lower()


class ScanLog:
    """Persistent log of scanned and DSS-mapped planets (CSV, ';'-separated for Excel).

    Only planets are logged (Scan events with a PlanetClass, and SAAScanComplete);
    stars are scanned automatically on every jump and don't matter for Road to Riches.
    """

    HEADER = ["Time (UTC)", "System", "Body", "Planet class", "Event"]

    def __init__(self, path: Path = SCAN_LOG_FILE) -> None:
        self.path = path
        self.scanned: set[str] = set()
        self.mapped: set[str] = set()

    def load(self) -> bool:
        """Read the log; False if there is none yet."""
        try:
            with open(self.path, newline="", encoding="utf-8-sig") as file:
                reader = csv.reader(file, delimiter=";")
                next(reader, None)
                for row in reader:
                    if len(row) >= 5 and row[2]:
                        (self.mapped if row[4] == "Mapped" else self.scanned).add(body_key(row[2]))
        except FileNotFoundError:
            return False
        return True

    def _record(self, entry: dict[str, Any], system_hint: str = "") -> list[str] | None:
        """Remember a journal entry; returns the new log row, or None if not new / not a planet."""
        event = entry.get("event")
        name = str(entry.get("BodyName") or "")
        if not name:
            return None
        if event == "Scan" and entry.get("PlanetClass"):
            target, kind = self.scanned, "Scanned"
        elif event == "SAAScanComplete":
            target, kind = self.mapped, "Mapped"
        else:
            return None
        key = body_key(name)
        if key in target:
            return None
        target.add(key)
        system = str(entry.get("StarSystem") or entry.get("SystemName") or system_hint)
        return [str(entry.get("timestamp", "")), system, name, str(entry.get("PlanetClass") or ""), kind]

    def _append(self, rows: list[list[str]]) -> None:
        if not rows:
            return
        self.path.parent.mkdir(parents=True, exist_ok=True)
        new_file = not self.path.exists()
        with open(self.path, "a", newline="", encoding="utf-8-sig" if new_file else "utf-8") as file:
            writer = csv.writer(file, delimiter=";")
            if new_file:
                writer.writerow(self.HEADER)
            writer.writerows(rows)

    def add(self, entry: dict[str, Any], system_hint: str = "") -> bool:
        row = self._record(entry, system_hint)
        if row is None:
            return False
        self._append([row])
        return True

    def import_journals(self, journal_dir: Path = JOURNAL_DIR) -> int:
        """One-time import of every scan in all existing journals (oldest first)."""
        rows: list[list[str]] = []
        try:
            journals = sorted(journal_dir.glob("Journal.*.log"), key=lambda p: p.stat().st_mtime)
        except OSError:
            journals = []
        current = ""
        for journal in journals:
            try:
                lines = journal.read_text(encoding="utf-8", errors="replace").splitlines()
            except OSError:
                continue
            for line in lines:
                if '"Scan"' not in line and "SAAScanComplete" not in line and '"StarSystem"' not in line:
                    continue
                try:
                    entry = json.loads(line)
                except json.JSONDecodeError:
                    continue
                if not isinstance(entry, dict):
                    continue
                if entry.get("event") in LOCATION_EVENTS and entry.get("StarSystem"):
                    current = str(entry["StarSystem"])
                elif row := self._record(entry, current):
                    rows.append(row)
        if rows or not self.path.exists():
            self.path.parent.mkdir(parents=True, exist_ok=True)
            with open(self.path, "w", newline="", encoding="utf-8-sig") as file:
                writer = csv.writer(file, delimiter=";")
                writer.writerow(self.HEADER)
                writer.writerows(rows)
        return len(rows)


def filter_known_bodies(
    stops: list[SystemStop], scanned: set[str], mapped: set[str], use_mapping: bool
) -> tuple[list[SystemStop], int, int]:
    """Drop bodies already done and systems left without new bodies.

    Returns (stops, removed bodies, removed systems). The jumps of a dropped system
    are added to the following stop. Stops that never had bodies (the source, the
    loop return) are kept.
    """
    result: list[SystemStop] = []
    removed_bodies = removed_systems = carry = 0
    for stop in stops:
        keep = [b for b in stop.bodies if not body_done(b, scanned, mapped, use_mapping)]
        removed_bodies += len(stop.bodies) - len(keep)
        if stop.bodies and not keep:
            removed_systems += 1
            carry += stop.jumps or 0
            continue
        jumps = stop.jumps if not carry else (stop.jumps or 0) + carry
        carry = 0
        result.append(SystemStop(stop.name, jumps, keep))
    return result, removed_bodies, removed_systems


def utc_now() -> str:
    """Current time in the journal's timestamp format (sortable as text)."""
    return time.strftime("%Y-%m-%dT%H:%M:%SZ", time.gmtime())


def save_route(path: Path, stops: list[SystemStop], progress: int, announced: set[int], started: str = "") -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    data = {
        "version": 1,
        "started": started,
        "progress": progress,
        "announced": sorted(announced),
        "stops": [asdict(stop) for stop in stops],
    }
    tmp = path.with_suffix(".tmp")
    tmp.write_text(json.dumps(data, indent=1), encoding="utf-8")
    tmp.replace(path)


def load_route(path: Path) -> tuple[list[SystemStop], int, set[int], str] | None:
    try:
        data = json.loads(path.read_text(encoding="utf-8"))
        stops = [
            SystemStop(str(s["name"]), s.get("jumps"), [BodyStop(**body) for body in s.get("bodies", [])])
            for s in data["stops"]
        ]
        progress = int(data.get("progress", -1))
        announced = {int(i) for i in data.get("announced", [])}
        started = str(data.get("started") or "")
    except (OSError, ValueError, KeyError, TypeError, AttributeError):
        return None
    if not stops:
        return None
    return stops, max(-1, min(progress, len(stops) - 1)), announced, started


def body_done(body: BodyStop, scanned: set[str], mapped: set[str], use_mapping: bool) -> bool:
    """A route body counts as done when scanned (or DSS-mapped, if mapping value is used)."""
    key = body_key(body.name)
    return key in mapped if use_mapping else (key in scanned or key in mapped)


def stop_done(stops: list[SystemStop], index: int, arrived: int, scanned: set[str], mapped: set[str], use_mapping: bool) -> bool:
    stop = stops[index]
    if stop.bodies:
        return all(body_done(body, scanned, mapped, use_mapping) for body in stop.bodies)
    return index <= arrived  # nothing to scan: done once reached


def find_arrival(stops: list[SystemStop], arrived: int, system: str) -> int | None:
    """Index of the next route stop (after the last reached one) named like `system`."""
    wanted = system.strip().lower()
    for index in range(arrived + 1, len(stops)):
        if stops[index].name.strip().lower() == wanted:
            return index
    return None


def parse_int(text: str) -> int:
    """Accept '100000', '100.000' and '100,000'."""
    cleaned = text.strip().replace(" ", "").replace(".", "").replace(",", "")
    return int(cleaned)


def _read_json_response(response: Any) -> dict[str, Any]:
    try:
        result = json.loads(response.read().decode("utf-8"))
    except (UnicodeDecodeError, json.JSONDecodeError) as error:
        raise SpanshAPIError(T("Spansh returned a response that was not valid JSON.")) from error
    if not isinstance(result, dict):
        raise SpanshAPIError(T("Spansh returned an unexpected response."))
    return result


def _error_from_response(error: urllib.error.HTTPError) -> SpanshAPIError:
    try:
        body = json.loads(error.read().decode("utf-8"))
    except (UnicodeDecodeError, json.JSONDecodeError):
        body = {}
    if isinstance(body, dict):
        detail = body.get("error") or body.get("message") or body.get("description")
        if detail:
            return SpanshAPIError(T("Spansh responded with HTTP {code}: {detail}", code=error.code, detail=detail))
    return SpanshAPIError(T("Spansh responded with HTTP {code}.", code=error.code))


def create_route(settings: RouteSettings) -> dict[str, Any]:
    request_data = urllib.parse.urlencode(settings.to_payload()).encode("ascii")
    request = urllib.request.Request(
        f"{API_BASE}/riches/route",
        data=request_data,
        headers={"Content-Type": "application/x-www-form-urlencoded", "User-Agent": USER_AGENT},
        method="POST",
    )
    try:
        with urllib.request.urlopen(request, timeout=30) as response:
            job_data = _read_json_response(response)
    except urllib.error.HTTPError as error:
        raise _error_from_response(error) from error
    except urllib.error.URLError as error:
        raise SpanshAPIError(T("Could not connect to Spansh: {reason}", reason=error.reason)) from error
    except TimeoutError as error:
        raise SpanshAPIError(T("Spansh did not respond before the request timed out.")) from error

    if "result" in job_data and job_data.get("state") == "completed":
        return job_data
    job_id = job_data.get("job") or job_data.get("job_id") or job_data.get("id")
    if not isinstance(job_id, str) or not job_id:
        detail = job_data.get("error") or job_data.get("message")
        raise SpanshAPIError(str(detail or T("Spansh did not return a route job ID.")))

    deadline = time.monotonic() + MAX_POLL_SECONDS
    while time.monotonic() < deadline:
        time.sleep(POLL_INTERVAL_SECONDS)
        try:
            with urllib.request.urlopen(
                urllib.request.Request(
                    f"{API_BASE}/results/{urllib.parse.quote(job_id, safe='')}", headers={"User-Agent": USER_AGENT}
                ),
                timeout=30,
            ) as response:
                result = _read_json_response(response)
        except urllib.error.HTTPError as error:
            raise _error_from_response(error) from error
        except urllib.error.URLError as error:
            raise SpanshAPIError(T("Could not retrieve route results: {reason}", reason=error.reason)) from error
        except TimeoutError as error:
            raise SpanshAPIError(T("Timed out while retrieving route results.")) from error

        state = result.get("state")
        if state == "completed":
            if result.get("status") not in (None, "ok"):
                raise SpanshAPIError(str(result.get("error") or T("Spansh could not calculate this route.")))
            return result
        if state in {"failed", "error"}:
            raise SpanshAPIError(str(result.get("error") or result.get("message") or T("Route calculation failed.")))
    raise SpanshAPIError(T("Route calculation timed out. Try again with a smaller search radius or system limit."))



HIGH_VALUE_SUBTYPES = ("earth-like", "water world", "ammonia world")


def copy_sound_samples(rate: int = 44100) -> list[float]:
    """A short "target locked" chirp: a soft thump, two rising blips and a shimmering sweep."""
    length = int(rate * 0.42)
    out = [0.0] * length

    def tone(start: float, duration: float, f0: float, f1: float, level: float, decay: float, harmonics: float = 0.25) -> None:
        first, count = int(start * rate), int(duration * rate)
        phase = 0.0
        for i in range(count):
            if first + i >= length:
                break
            t = i / rate
            frequency = f0 + (f1 - f0) * (i / count)
            phase += 2 * math.pi * frequency / rate
            envelope = min(1.0, t / 0.004) * math.exp(-decay * t)
            wave = math.sin(phase) + harmonics * math.sin(2 * phase) + 0.08 * math.sin(3 * phase)
            out[first + i] += level * envelope * wave

    tone(0.000, 0.060, 180, 110, 0.55, 45, harmonics=0.1)  # thump
    tone(0.010, 0.070, 1174.7, 1174.7, 0.35, 38)  # D6
    tone(0.075, 0.080, 1568.0, 1568.0, 0.35, 34)  # G6
    tone(0.150, 0.270, 1760.0, 2637.0, 0.22, 11, harmonics=0.4)  # sweep up
    tone(0.150, 0.270, 1766.0, 2650.0, 0.12, 11, harmonics=0.0)  # detuned copy: shimmer
    peak = max(abs(v) for v in out) or 1.0
    fade = int(rate * 0.02)
    for i in range(fade):  # no click at the end
        out[length - 1 - i] *= i / fade
    return [v / peak * 0.45 for v in out]


def write_copy_sound(path: Path, rate: int = 44100) -> None:
    import struct
    import wave

    path.parent.mkdir(parents=True, exist_ok=True)
    frames = b"".join(struct.pack("<h", int(v * 32767)) for v in copy_sound_samples(rate))
    with wave.open(str(path), "wb") as file:
        file.setnchannels(1)
        file.setsampwidth(2)
        file.setframerate(rate)
        file.writeframes(frames)


class CopySound:
    """Played whenever a system name is copied to the clipboard (asynchronous, never blocks)."""

    def __init__(self, path: Path = COPY_SOUND_FILE) -> None:
        self.path = path
        self.enabled = True

    def play(self) -> None:
        if not self.enabled:
            return
        try:
            import winsound
        except ImportError:
            return
        try:
            if not self.path.exists():
                write_copy_sound(self.path)
            winsound.PlaySound(str(self.path), winsound.SND_FILENAME | winsound.SND_ASYNC | winsound.SND_NODEFAULT)
        except (OSError, RuntimeError):
            pass


class RoadToRichesApp:
    # Elite Dangerous HUD palette: orange on near-black, cool blue for highlights.
    BG = "#050302"
    PANEL = "#0d0804"
    PANEL_ALT = "#160d05"
    INPUT = "#1c1107"
    LINE = "#5a2a00"
    ORANGE = "#ff7100"
    ORANGE_BRIGHT = "#ffa040"
    ORANGE_MUTED = "#b35000"
    BLUE = "#7fd4ff"
    TEXT_ON_ORANGE = "#000000"

    def __init__(self, root: tk.Tk) -> None:
        self.root = root
        set_language(self._saved_language())
        self.root.geometry("1280x800")
        self.root.minsize(1040, 680)
        self.root.configure(bg=self.BG)
        self.events: queue.Queue[tuple[str, Any]] = queue.Queue()
        self.variables: dict[str, tk.Variable] = {}
        self.last_rows: list[tuple[Any, ...]] = []
        self.route_stops: list[SystemStop] = []
        self.route_items: list[str] = []
        self.route_progress = -1
        self.current_system: str | None = None
        self.vr: VRPanel | None = None
        self.body_items: list[list[str]] = []
        self.scan_log = ScanLog(SCAN_LOG_FILE)
        self.imported_scans: int | None = None
        try:
            if not self.scan_log.load():
                self.imported_scans = self.scan_log.import_journals()
        except OSError:
            pass
        self.scanned = self.scan_log.scanned
        self.mapped = self.scan_log.mapped
        self._announced: set[int] = set()
        self.journal = JournalWatcher()
        self.route_started = ""  # journal jumps before this time don't move the route on
        self._poll_job: str | None = None
        self.copy_sound = CopySound()
        self._pick_fonts()
        self._configure_styles()
        self._build_ui()
        self._load_settings()
        if not str(self.variables["source"].get()).strip():
            self._fill_from_game(silent=True)
        self.root.after(100, self._process_events)
        self._restore_route()
        self.root.after(300, self._poll_game)
        self.joystick = JoystickReader()
        self.gaze = GazeReader()
        self.repeater = Repeater()
        self.joy_config = self._load_joy_config()
        self.joy_dialog: JoystickDialog | None = None
        self.gaze_state = ""
        self.focus_switch = FocusSwitcher()
        self.focus_policy = FocusPolicy()
        self.keyboard = KeyboardReader()
        self.global_repeater = Repeater()
        self._focus_retry = 0.0
        self.root.protocol("WM_DELETE_WINDOW", self._quit)
        self.root.after(500, self._poll_joystick)

    def _quit(self) -> None:
        self._release_focus()
        self.root.destroy()

    # ------------------------------------------------------------------ styling
    def _pick_fonts(self) -> None:
        families = set(tkfont.families(self.root))
        body = "Bahnschrift" if "Bahnschrift" in families else "Segoe UI"
        condensed = "Bahnschrift SemiCondensed" if "Bahnschrift SemiCondensed" in families else body
        bold = "Bahnschrift SemiBold" if "Bahnschrift SemiBold" in families else body
        title = "Orbitron" if "Orbitron" in families else bold
        self.font_title = (title, 18, "bold")
        self.font_section = (bold, 11)
        self.font_label = (condensed, 9)
        self.font_body = (body, 10)
        self.font_bold = (bold, 10)
        self.font_button = (bold, 10)

    def _configure_styles(self) -> None:
        style = ttk.Style(self.root)
        style.theme_use("clam")
        style.configure(
            "ED.Treeview",
            background=self.PANEL,
            fieldbackground=self.PANEL,
            foreground=self.ORANGE,
            rowheight=27,
            borderwidth=0,
            relief="flat",
            font=self.font_body,
        )
        style.layout("ED.Treeview", [("Treeview.treearea", {"sticky": "nswe"})])
        style.configure(
            "ED.Treeview.Heading",
            background=self.PANEL_ALT,
            foreground=self.ORANGE_BRIGHT,
            bordercolor=self.LINE,
            lightcolor=self.PANEL_ALT,
            darkcolor=self.PANEL_ALT,
            relief="flat",
            padding=(6, 6),
            font=self.font_label,
        )
        style.map(
            "ED.Treeview.Heading",
            background=[("active", self.INPUT)],
            foreground=[("active", self.ORANGE_BRIGHT)],
        )
        style.map(
            "ED.Treeview",
            background=[("selected", self.ORANGE)],
            foreground=[("selected", self.TEXT_ON_ORANGE)],
        )
        for orient in ("Vertical", "Horizontal"):
            style.configure(
                f"ED.{orient}.TScrollbar",
                background=self.LINE,
                troughcolor=self.BG,
                bordercolor=self.BG,
                lightcolor=self.LINE,
                darkcolor=self.LINE,
                arrowcolor=self.ORANGE,
                gripcount=0,
                relief="flat",
            )
            style.map(
                f"ED.{orient}.TScrollbar",
                background=[("active", self.ORANGE_MUTED), ("pressed", self.ORANGE)],
            )

    def _button(self, parent: tk.Widget, text: str, command: Any, primary: bool = False) -> tk.Button:
        normal_bg = self.ORANGE if primary else self.PANEL
        normal_fg = self.TEXT_ON_ORANGE if primary else self.ORANGE
        hover_bg = self.ORANGE_BRIGHT if primary else self.ORANGE
        button = tk.Button(
            parent,
            text=T(text),
            command=command,
            bg=normal_bg,
            fg=normal_fg,
            activebackground=hover_bg,
            activeforeground=self.TEXT_ON_ORANGE,
            disabledforeground=self.LINE,
            relief="flat",
            bd=0,
            highlightthickness=1,
            highlightbackground=self.ORANGE if not primary else normal_bg,
            font=self.font_button,
            padx=14,
            pady=8,
            cursor="hand2",
        )

        def on_enter(_event: tk.Event) -> None:
            if str(button["state"]) != "disabled":
                button.configure(bg=hover_bg, fg=self.TEXT_ON_ORANGE)

        def on_leave(_event: tk.Event) -> None:
            button.configure(bg=normal_bg, fg=normal_fg)

        button.bind("<Enter>", on_enter)
        button.bind("<Leave>", on_leave)
        return button

    def _framed(self, parent: tk.Widget, **kwargs: Any) -> tk.Frame:
        """Panel with the thin orange outline used throughout the ED cockpit UI."""
        return tk.Frame(parent, bg=self.PANEL, highlightthickness=1, highlightbackground=self.LINE, **kwargs)

    def _section_title(self, parent: tk.Widget, text: str) -> tk.Frame:
        bar = tk.Frame(parent, bg=self.PANEL)
        tk.Frame(bar, bg=self.ORANGE, width=4, height=18).pack(side="left", padx=(0, 8))
        tk.Label(bar, text=T(text), bg=self.PANEL, fg=self.ORANGE_BRIGHT, font=self.font_section).pack(side="left")
        return bar

    # ---------------------------------------------------------------------- UI
    def _build_ui(self) -> None:
        self.root.title(T("Road to Riches  ·  Exploration Planner"))
        self.root.grid_columnconfigure(0, weight=1)
        self.root.grid_rowconfigure(2, weight=1)

        header = tk.Frame(self.root, bg=self.BG, padx=22, pady=14)
        header.grid(row=0, column=0, sticky="ew")
        tk.Label(header, text="ROAD TO RICHES", bg=self.BG, fg=self.ORANGE, font=self.font_title).pack(side="left")
        tk.Label(
            header,
            text=T("EXPLORATION ROUTE PLANNER  //  DATA: SPANSH"),
            bg=self.BG,
            fg=self.ORANGE_MUTED,
            font=self.font_label,
        ).pack(side="left", padx=(18, 0), pady=(8, 0))
        self._button(header, "VR WINDOW", self.open_vr).pack(side="right")
        self._button(header, "JOYSTICK", self.open_joystick).pack(side="right", padx=(0, 8))
        # language switch (desktop only): shows the current language, a click switches
        self._button(header, "LANGUAGE: ENGLISH", self._toggle_language).pack(side="right", padx=(0, 8))

        # Thin HUD rule under the header
        rule = tk.Frame(self.root, bg=self.BG, padx=22)
        rule.grid(row=1, column=0, sticky="ew", pady=(0, 12))
        tk.Frame(rule, bg=self.ORANGE, height=2).pack(fill="x")

        content = tk.Frame(self.root, bg=self.BG, padx=22)
        content.grid(row=2, column=0, sticky="nsew")
        content.grid_columnconfigure(1, weight=1)
        content.grid_rowconfigure(0, weight=1)
        self._build_settings_panel(content)
        self._build_results_panel(content)

        self.status = tk.StringVar(value=T("READY  —  enter source system and jump range."))
        status_bar = tk.Frame(self.root, bg=self.BG, padx=22, pady=10)
        status_bar.grid(row=3, column=0, sticky="ew")
        tk.Label(status_bar, text="◆", bg=self.BG, fg=self.ORANGE, font=self.font_label).pack(side="left")
        tk.Label(
            status_bar,
            textvariable=self.status,
            bg=self.BG,
            fg=self.ORANGE_BRIGHT,
            anchor="w",
            font=self.font_label,
        ).pack(side="left", padx=(8, 0), fill="x", expand=True)

    def _build_settings_panel(self, parent: tk.Frame) -> None:
        panel = self._framed(parent, padx=16, pady=14, width=310)
        panel.grid(row=0, column=0, sticky="nsw", padx=(0, 14))
        panel.grid_propagate(False)
        panel.pack_propagate(False)
        self._section_title(panel, "ROUTE SETTINGS").pack(anchor="w", pady=(0, 12))

        self._add_entry(panel, "SOURCE SYSTEM", "source", "")
        game_row = tk.Frame(panel, bg=self.PANEL)
        game_row.pack(fill="x", pady=(0, 9))
        game_button = self._button(game_row, "◎ FROM GAME", lambda: self._fill_from_game(silent=False))
        game_button.configure(padx=10, pady=4)
        game_button.pack(side="left")
        self.follow_game = tk.BooleanVar(value=False)
        tk.Checkbutton(
            game_row,
            text=T("Follow current system"),
            variable=self.follow_game,
            command=self._on_follow_toggle,
            bg=self.PANEL,
            fg=self.ORANGE,
            activebackground=self.PANEL,
            activeforeground=self.ORANGE_BRIGHT,
            selectcolor=self.INPUT,
            highlightthickness=0,
            bd=0,
            cursor="hand2",
            font=self.font_label,
        ).pack(side="left", padx=(10, 0))
        self._add_entry(panel, "DESTINATION  (OPTIONAL)", "destination", "")
        row = tk.Frame(panel, bg=self.PANEL)
        row.pack(fill="x")
        row.grid_columnconfigure((0, 1), weight=1, uniform="half")
        self._add_entry(row, "JUMP RANGE  LY", "range_ly", "", grid=(0, 0))
        self._add_entry(row, "SEARCH RADIUS  LY", "radius_ly", "25", grid=(0, 1))
        self._add_entry(row, "MAX. SYSTEMS", "max_systems", "100", grid=(1, 0))
        self._add_entry(row, "MAX. ARRIVAL  LS", "max_distance_to_arrival", "50000", grid=(1, 1))
        self._add_entry(panel, "MIN. SCAN VALUE  CR", "minimum_scan_value", "100000")

        tk.Frame(panel, bg=self.LINE, height=1).pack(fill="x", pady=(6, 8))
        self._add_checkbox(panel, "Use mapping value (DSS)", "use_mapping_value", False)
        self._add_checkbox(panel, "Avoid Thargoid space", "avoid_thargoids", True)
        self._add_checkbox(panel, "Loop back to source", "loop", True)
        self.copy_sound_on = tk.BooleanVar(value=True)
        tk.Checkbutton(
            panel,
            text=T("Sound when a system is copied"),
            variable=self.copy_sound_on,
            command=self._on_sound_toggle,
            bg=self.PANEL,
            fg=self.ORANGE,
            activebackground=self.PANEL,
            activeforeground=self.ORANGE_BRIGHT,
            selectcolor=self.INPUT,
            highlightthickness=0,
            bd=0,
            cursor="hand2",
            font=self.font_label,
        ).pack(anchor="w", pady=2)

        self.calculate_button = self._button(panel, "CALCULATE ROUTE", self._calculate, primary=True)
        self.calculate_button.configure(pady=11)
        self.calculate_button.pack(fill="x", pady=(14, 8))
        tk.Label(
            panel,
            text=T("Distances are from the arrival star in light seconds (LS), as in the system map."),
            bg=self.PANEL,
            fg=self.ORANGE_MUTED,
            justify="left",
            wraplength=270,
            font=self.font_label,
        ).pack(anchor="w")

    def _build_results_panel(self, parent: tk.Frame) -> None:
        panel = self._framed(parent, padx=14, pady=14)
        panel.grid(row=0, column=1, sticky="nsew")
        panel.grid_columnconfigure(0, weight=1)
        panel.grid_rowconfigure(2, weight=1)

        toolbar = tk.Frame(panel, bg=self.PANEL)
        toolbar.grid(row=0, column=0, sticky="ew", pady=(0, 10))
        self._section_title(toolbar, "ROUTE MANIFEST").pack(side="left")
        self.export_button = self._button(toolbar, "EXPORT CSV", self._export_csv)
        self.export_button.configure(state="disabled")
        self.export_button.pack(side="right")
        self.expand_button = self._button(toolbar, "EXPAND / COLLAPSE", self._toggle_all)
        self.expand_button.pack(side="right", padx=(0, 8))
        self._button(toolbar, "CLEAR ROUTE", self._clear_route).pack(side="right", padx=(0, 8))

        summary = tk.Frame(panel, bg=self.PANEL)
        summary.grid(row=1, column=0, sticky="ew", pady=(0, 10))
        self.summary_vars: dict[str, tk.StringVar] = {}
        for index, (key, label) in enumerate(
            (("systems", "SYSTEMS"), ("bodies", "BODIES"), ("jumps", "JUMPS"), ("scan", "SCAN VALUE"), ("mapping", "MAPPING VALUE"))
        ):
            summary.grid_columnconfigure(index, weight=1, uniform="stat")
            cell = tk.Frame(summary, bg=self.PANEL_ALT, padx=10, pady=6, highlightthickness=1, highlightbackground=self.LINE)
            cell.grid(row=0, column=index, sticky="ew", padx=(0 if index == 0 else 6, 0))
            tk.Label(cell, text=T(label), bg=self.PANEL_ALT, fg=self.ORANGE_MUTED, font=self.font_label).pack(anchor="w")
            variable = tk.StringVar(value="—")
            self.summary_vars[key] = variable
            tk.Label(cell, textvariable=variable, bg=self.PANEL_ALT, fg=self.BLUE, font=self.font_section).pack(anchor="w")

        table_frame = tk.Frame(panel, bg=self.PANEL, highlightthickness=1, highlightbackground=self.LINE)
        table_frame.grid(row=2, column=0, sticky="nsew")
        table_frame.grid_columnconfigure(0, weight=1)
        table_frame.grid_rowconfigure(0, weight=1)
        columns = ("subtype", "terra", "distance", "scan_value", "mapping_value", "jumps")
        self.tree = ttk.Treeview(table_frame, columns=columns, show="tree headings", style="ED.Treeview")
        self.tree.heading("#0", text=T("SYSTEM / BODY"), anchor="w")
        self.tree.column("#0", width=230, minwidth=150, anchor="w", stretch=True)
        headings = {
            "subtype": ("TYPE", 170, "w"),
            "terra": ("TERRAFORM", 85, "center"),
            "distance": ("DIST. TO ARRIVAL", 125, "e"),
            "scan_value": ("SCAN", 115, "e"),
            "mapping_value": ("MAPPED (DSS)", 125, "e"),
            "jumps": ("JUMPS", 60, "center"),
        }
        for column, (title, width, anchor) in headings.items():
            self.tree.heading(column, text=T(title), anchor=anchor)
            self.tree.column(column, width=width, minwidth=55, anchor=anchor, stretch=column == "subtype")
        self.tree.tag_configure("system", background=self.PANEL_ALT, foreground=self.ORANGE_BRIGHT, font=self.font_bold)
        self.tree.tag_configure("system_empty", background=self.PANEL_ALT, foreground=self.ORANGE_MUTED, font=self.font_bold)
        self.tree.tag_configure("body", foreground=self.ORANGE)
        self.tree.tag_configure("valuable", foreground=self.BLUE)
        self.tree.tag_configure("placeholder", foreground=self.ORANGE_MUTED)
        self.tree.tag_configure("visited", background=self.PANEL, foreground=self.LINE, font=self.font_bold)
        self.tree.tag_configure("next", background=self.INPUT, foreground=self.BLUE, font=self.font_bold)
        self.tree.tag_configure("here", background=self.INPUT, foreground=self.ORANGE_BRIGHT, font=self.font_bold)
        self.tree.tag_configure("body_done", foreground=self.LINE)
        self.tree.bind("<<TreeviewSelect>>", self._on_select)

        vertical = ttk.Scrollbar(table_frame, orient="vertical", command=self.tree.yview, style="ED.Vertical.TScrollbar")
        horizontal = ttk.Scrollbar(table_frame, orient="horizontal", command=self.tree.xview, style="ED.Horizontal.TScrollbar")
        self.tree.configure(yscrollcommand=vertical.set, xscrollcommand=horizontal.set)
        self.tree.grid(row=0, column=0, sticky="nsew")
        vertical.grid(row=0, column=1, sticky="ns")
        horizontal.grid(row=1, column=0, sticky="ew")
        self._insert_placeholder()

    def _insert_placeholder(self) -> None:
        self.tree.insert(
            "", "end", text=T("No route plotted"), values=(T("Calculate a route to see results here."), "", "", "", "", ""),
            tags=("placeholder",),
        )

    def _add_entry(
        self, parent: tk.Frame, label: str, name: str, default: str, grid: tuple[int, int] | None = None
    ) -> None:
        group = tk.Frame(parent, bg=self.PANEL)
        if grid is None:
            group.pack(fill="x", pady=(0, 9))
        else:
            group.grid(row=grid[0], column=grid[1], sticky="ew", pady=(0, 9), padx=(0, 6) if grid[1] == 0 else (6, 0))
        tk.Label(group, text=T(label), bg=self.PANEL, fg=self.ORANGE_MUTED, font=self.font_label).pack(anchor="w", pady=(0, 3))
        variable = tk.StringVar(value=default)
        self.variables[name] = variable
        tk.Entry(
            group,
            textvariable=variable,
            bg=self.INPUT,
            fg=self.ORANGE_BRIGHT,
            insertbackground=self.ORANGE,
            selectbackground=self.ORANGE,
            selectforeground=self.TEXT_ON_ORANGE,
            relief="flat",
            highlightthickness=1,
            highlightbackground=self.LINE,
            highlightcolor=self.ORANGE,
            font=self.font_body,
        ).pack(fill="x", ipady=5)

    def _add_checkbox(self, parent: tk.Frame, label: str, name: str, default: bool) -> None:
        variable = tk.BooleanVar(value=default)
        self.variables[name] = variable
        tk.Checkbutton(
            parent,
            text=T(label),
            variable=variable,
            bg=self.PANEL,
            fg=self.ORANGE,
            activebackground=self.PANEL,
            activeforeground=self.ORANGE_BRIGHT,
            selectcolor=self.INPUT,
            highlightthickness=0,
            bd=0,
            anchor="w",
            cursor="hand2",
            font=self.font_body,
        ).pack(fill="x", pady=1)

    # ----------------------------------------------------------------- actions
    def _settings_from_form(self) -> RouteSettings:
        def text(name: str) -> str:
            return str(self.variables[name].get())

        try:
            return RouteSettings(
                source=text("source"),
                destination=text("destination"),
                range_ly=parse_number(text("range_ly")),
                radius_ly=parse_number(text("radius_ly")),
                max_systems=parse_int(text("max_systems")),
                use_mapping_value=bool(self.variables["use_mapping_value"].get()),
                avoid_thargoids=bool(self.variables["avoid_thargoids"].get()),
                loop=bool(self.variables["loop"].get()),
                max_distance_to_arrival=parse_int(text("max_distance_to_arrival")),
                minimum_scan_value=parse_int(text("minimum_scan_value")),
            )
        except ValueError as error:
            raise ValueError(T("Check that all numeric settings contain valid numbers.")) from error

    # ---------------------------------------------------------------- joystick
    def _load_joy_config(self) -> JoyConfig:
        config = load_joy_config(JOY_FILE)
        if config is not None:
            self.joystick.resolve(config.bindings)
            return config
        config = JoyConfig()
        devices = sorted(self.joystick.read_all())
        if devices:  # default: coolie hat (POV) + trigger of the first joystick
            config.bindings = default_bindings(devices[0], self.joystick.name(devices[0]))
        return config

    def save_joy_config(self) -> None:
        try:
            save_joy_config(JOY_FILE, self.joy_config)
        except OSError as error:
            self.status.set(T("JOYSTICK SETTINGS NOT SAVED  —  {error}", error=error))

    def open_joystick(self) -> None:
        if self.joy_dialog is not None and self.joy_dialog.alive:
            self.joy_dialog.window.lift()
            return
        self.joy_dialog = JoystickDialog(self)

    def _poll_joystick(self) -> None:
        """Drive the VR window with the joystick - only while it is looked at in VR."""
        config = self.joy_config
        vr_open = self.vr is not None and self.vr.alive
        learning = self.joy_dialog is not None and self.joy_dialog.alive and self.joy_dialog.learning
        delay = 500
        global_bindings = {a: b for a, b in config.bindings.items() if a in GLOBAL_ACTIONS}
        vr_bindings = {a: b for a, b in config.bindings.items() if a not in GLOBAL_ACTIONS}
        if global_bindings and not learning:  # e.g. "focus Elite": any time, VR window open or not
            delay = 30
            for action in self.global_repeater.update(self.read_pressed(global_bindings), time.monotonic()):
                self._global_action(action)
        if vr_open and config.enabled and vr_bindings and not learning:
            delay = 30
            pressed = self.read_pressed(vr_bindings)
            self.gaze_state = self.gaze.state(config.overlay_window)
            focus = self._update_focus(self.gaze_state == LOOKING)
            if self.gaze_state == LOOKING and focus != "waiting":
                for action in self.repeater.update(pressed, time.monotonic()):
                    self.vr.handle_nav(action)
            else:
                self.repeater.track(pressed)  # held while looking away / before the focus is here: never fires later
            self.vr.set_joystick_state(self.gaze_state, focus)
        else:
            self._release_focus()
            if vr_open:
                self.gaze_state = ""
                self.vr.set_joystick_state("")
        self.root.after(delay, self._poll_joystick)

    def read_pressed(self, bindings: dict[str, Binding]) -> set[str]:
        """Actions held right now: joystick buttons / hats and keyboard combinations."""
        devices = {b.device for b in bindings.values() if b.kind != "keys"}
        snapshots = {d: self.joystick.read(d) for d in devices} if self.joystick.available else {}
        keys = {vk for b in bindings.values() if b.kind == "keys" for vk in b.keys}
        return pressed_actions(bindings, snapshots, self.keyboard.read(keys) if keys else set())

    def _global_action(self, action: str) -> None:
        if action == "focus_game":
            self.focus_policy.suppress()  # looking at the VR window must not take it straight back
            if self.focus_switch.focus_game():
                self.status.set(T("ELITE HAS THE FOCUS  —  joystick and keyboard go to the game"))
            elif not self.focus_switch.find_game():
                self.status.set(T("FOCUS ELITE  —  Elite Dangerous is not running"))
            else:
                self.status.set(T("FOCUS ELITE  —  Windows refused the focus change, click into the game"))

    def _update_focus(self, looking: bool) -> str:
        """Take Elite's focus while the VR window is looked at, so Elite ignores the joystick.

        Returns "held" (we have the focus), "waiting" (Elite still has it, looked at too briefly:
        the joystick does nothing yet) or "" (no switching: off, Elite not in front, or refused).
        """
        switch = self.focus_switch
        if not (self.joy_config.take_focus and switch.available and self.vr is not None and self.vr.alive):
            self._release_focus()
            return ""
        switch.check()
        now = time.monotonic()
        step = self.focus_policy.update(looking, now)
        if step == "give back" and switch.holding:
            switch.give_back()
        if not looking:
            return ""
        if switch.holding:
            return "held"
        if not switch.game_in_front():
            return ""  # Elite does not have the focus anyway: nothing is used twice
        if step == "take" and now >= self._focus_retry:
            if switch.take(self.vr.hwnd()):
                return "held"
            self._focus_retry = now + 2.0  # refused by Windows: joystick works, Elite sees it too
        return "" if switch.failed else "waiting"

    def _release_focus(self) -> None:
        if getattr(self, "focus_switch", None) is not None and self.focus_switch.holding:
            self.focus_switch.give_back()

    def open_vr(self) -> None:
        if self.vr is not None and self.vr.alive:
            self.vr.window.deiconify()
            self.vr.window.lift()
            return
        self.vr = VRPanel(self)

    def _alert(self, title: str, message: str, kind: str = "error") -> None:
        """Show a message; in VR mode inside the VR panel instead of a (blocking) dialog."""
        if self.vr is not None and self.vr.alive:
            self.status.set(f"{title.upper()}  —  {message}")
            self.vr.show_alert(f"{title}: {message}")
            return
        {"error": messagebox.showerror, "info": messagebox.showinfo}.get(kind, messagebox.showwarning)(title, message)

    def _notify_vr(self, reset_target: bool = False) -> None:
        if self.vr is not None and self.vr.alive:
            self.vr.refresh(reset_target=reset_target)

    def _calculate(self) -> None:
        try:
            settings = self._settings_from_form()
            settings.to_payload()
        except ValueError as error:
            self._alert(T("Invalid route settings"), str(error))
            return

        self._save_settings(settings)
        self.calculate_button.configure(state="disabled", text=T("CALCULATING …"))
        self.status.set(T("PLOTTING ROUTE  —  contacting Spansh …"))
        thread = threading.Thread(target=self._route_worker, args=(settings,), daemon=True)
        thread.start()

    def _route_worker(self, settings: RouteSettings) -> None:
        try:
            result = create_route(settings)
            self.events.put(("success", result))
        except (SpanshAPIError, ValueError) as error:
            self.events.put(("error", str(error)))

    def _fill_from_game(self, silent: bool, follow: bool = False) -> CommanderState:
        """Put the commander's current system (and ship jump range) into the form."""
        state = read_commander_state()
        if not state.system:
            if not silent:
                self._alert(
                    T("No journal data"),
                    T("No current system found in the Elite Dangerous journals.\n\nExpected folder:\n{folder}", folder=JOURNAL_DIR),
                    kind="info",
                )
            return state
        if state.system != self.current_system:
            self.current_system = state.system
            self._notify_vr()
        source = self.variables["source"]
        if follow and str(source.get()).strip() == state.system:
            return state
        source.set(state.system)
        message = T("CURRENT SYSTEM  —  {system}", system=state.system)
        # When following, keep a jump range the user typed in; otherwise take the ship's.
        if state.jump_range_ly and (not follow or not str(self.variables["range_ly"].get()).strip()):
            self.variables["range_ly"].set(format_number(state.jump_range_ly, 2))
            message += T("  //  {ship}: {range} LY max. jump range", ship=state.ship or T("ship"), range=format_number(state.jump_range_ly, 2))
        self.status.set(message)
        return state

    def _on_follow_toggle(self) -> None:
        if self.follow_game.get() and self.current_system:
            self.variables["source"].set(self.current_system)
        self._notify_vr()

    def _poll_game(self) -> None:
        """Read new journal lines: jumps tick off stops, scans tick off bodies."""
        if self._poll_job is not None:
            self.root.after_cancel(self._poll_job)
            self._poll_job = None
        arrivals: list[str] = []
        scans_changed = False
        for entry in self.journal.poll():
            event = entry.get("event")
            if event in LOCATION_EVENTS and entry.get("StarSystem"):
                system = str(entry["StarSystem"])
                self.current_system = system
                if str(entry.get("timestamp", "")) >= self.route_started:
                    arrivals.append(system)
            else:
                try:
                    scans_changed |= self.scan_log.add(entry, self.current_system or "")
                except OSError as error:
                    self.status.set(T("SCAN LOG NOT WRITTEN  —  {error}", error=error))
        for system in arrivals:
            self._track_progress(system)
        if arrivals and self.follow_game.get():
            self.variables["source"].set(self.current_system or "")
        if scans_changed or arrivals:
            self._update_progress()
        self._poll_job = self.root.after(2000, self._poll_game)

    # --------------------------------------------------- galaxy map helpers
    def _copy_system(self, name: str, reason: str = "") -> None:
        self.root.clipboard_clear()
        self.root.clipboard_append(name)
        self.copy_sound.play()
        self.status.set(T("{reason}  —  {name}   //   Galaxy map: click search, Ctrl+V, Enter", reason=reason or T("COPIED"), name=name))

    def _on_select(self, _event: tk.Event) -> None:
        selection = self.tree.selection()
        if not selection or not self.route_items:
            return
        item = selection[0]
        parent = self.tree.parent(item) or item  # a body row copies its system
        if parent in self.route_items:
            self._copy_system(self.route_stops[self.route_items.index(parent)].name)

    # ------------------------------------------------------------ route progress
    @property
    def use_mapping(self) -> bool:
        return bool(self.variables["use_mapping_value"].get())

    def body_done(self, body: BodyStop) -> bool:
        return body_done(body, self.scanned, self.mapped, self.use_mapping)

    def stop_done(self, index: int) -> bool:
        return stop_done(self.route_stops, index, self.route_progress, self.scanned, self.mapped, self.use_mapping)

    def target_index(self) -> int:
        """Where to go (or what to scan) now: the current stop while it has bodies left, else the next."""
        here = self.route_progress
        if here >= 0 and self.route_stops[here].bodies and not self.stop_done(here):
            return here
        return self.next_open(here)

    def next_open(self, after: int) -> int:
        """First stop after `after` that still has something to do (else the last stop)."""
        for index in range(after + 1, len(self.route_stops)):
            if not self.stop_done(index):
                return index
        return max(len(self.route_stops) - 1, 0)

    def _track_progress(self, current_system: str) -> None:
        """A jump into a route system: mark it reached and copy the next stop."""
        if not self.route_stops:
            return
        index = find_arrival(self.route_stops, self.route_progress, current_system)
        if index is None:
            return
        self.route_progress = index
        stop = self.route_stops[index]
        if index + 1 < len(self.route_stops):
            following = self.next_open(index)
            self._copy_system(
                self.route_stops[following].name, T("ARRIVED {n}/{total}  //  NEXT COPIED", n=index + 1, total=len(self.route_stops))
            )
            self.tree.see(self.route_items[following])
        left = [b for b in stop.bodies if not self.body_done(b)]
        if left:
            todo = ",  ".join(f"{short_body_name(stop.name, b.name)} ({format_ls(b.distance_ls)})" for b in left)
            self.status.set(
                T("ARRIVED {n}/{total}  —  {name}  //  TO SCAN: {todo}", n=index + 1, total=len(self.route_stops), name=stop.name, todo=todo)
            )
        self._update_progress(reset_target=True)

    def _update_progress(self, reset_target: bool = False) -> None:
        """Announce a completed system, then refresh the ticks in both windows."""
        if not self.route_stops:
            return
        here = self.route_progress
        if here >= 0 and here not in self._announced and self.stop_done(here):
            self._announced.add(here)
            reset_target = True
            if here + 1 < len(self.route_stops):
                if self.route_stops[here].bodies:
                    self._copy_system(self.route_stops[self.next_open(here)].name, T("SYSTEM COMPLETE ✓  //  NEXT COPIED"))
            else:
                self.status.set(T("ROUTE COMPLETE  —  safe travels, Commander. o7"))
        self._refresh_route_tags()
        self._notify_vr(reset_target=reset_target)
        self._save_route()

    # ------------------------------------------------------------ persistence
    def _save_route(self) -> None:
        if not self.route_stops:
            return
        try:
            save_route(ROUTE_FILE, self.route_stops, self.route_progress, self._announced, self.route_started)
        except OSError as error:
            self.status.set(T("ROUTE NOT SAVED  —  {error}", error=error))

    def _restore_route(self) -> None:
        saved = load_route(ROUTE_FILE)
        if saved is None:
            if self.imported_scans:
                self.status.set(T("SCAN LOG CREATED  —  {n} planets imported from your journals", n=self.imported_scans))
            return
        stops, progress, announced, started = saved
        self.route_started = started or utc_now()
        self._show_route(stops, progress, announced)
        self.last_rows = route_rows(stops)
        self.export_button.configure(state="normal")
        self.status.set(T("ROUTE RESTORED  —  stop {n} of {total}, continue where you left off", n=progress + 1, total=len(stops)))

    def _clear_route(self) -> None:
        if not self.route_stops:
            return
        if not (self.vr is not None and self.vr.alive) and not messagebox.askyesno(
            T("Clear route"), T("Discard the current route and its progress?")
        ):
            return
        try:
            ROUTE_FILE.unlink(missing_ok=True)
        except OSError:
            pass
        self.route_stops, self.route_items, self.body_items, self.last_rows = [], [], [], []
        self.route_progress = -1
        self._announced = set()
        self.tree.delete(*self.tree.get_children())
        self._insert_placeholder()
        for variable in self.summary_vars.values():
            variable.set("—")
        self.export_button.configure(state="disabled")
        self.status.set(T("ROUTE CLEARED"))
        self._notify_vr(reset_target=True)

    def _refresh_route_tags(self) -> None:
        target = self.target_index()
        for index, (stop, item) in enumerate(zip(self.route_stops, self.route_items)):
            done = self.stop_done(index)
            if done:
                tag, prefix = "visited", "✓"
            elif index == self.route_progress:
                tag, prefix = "here", "◉"
            else:
                tag = "next" if index == target and self.route_progress >= 0 else ("system" if stop.bodies else "system_empty")
                prefix = f"{index + 1:>2}."
            self.tree.item(item, tags=(tag,), text=f"{prefix}  {stop.name}")
            for body, body_item in zip(stop.bodies, self.body_items[index]):
                name = short_body_name(stop.name, body.name)
                if self.body_done(body):
                    self.tree.item(body_item, text=f"✓  {name}", tags=("body_done",))
                else:
                    valuable = body.subtype.lower().startswith(HIGH_VALUE_SUBTYPES)
                    self.tree.item(body_item, text=name, tags=("valuable" if valuable else "body",))

    def _toggle_all(self) -> None:
        items = self.tree.get_children()
        expand = not any(self.tree.item(item, "open") for item in items)
        for item in items:
            self.tree.item(item, open=expand)

    def _process_events(self) -> None:
        try:
            while True:
                kind, value = self.events.get_nowait()
                self.calculate_button.configure(state="normal", text=T("CALCULATE ROUTE"))
                if kind == "error":
                    self._alert(T("Spansh route error"), value)
                    continue
                try:
                    stops = build_route_groups(value)
                except SpanshAPIError as error:
                    self._alert(T("Invalid route response"), str(error))
                    continue
                stops, skipped_bodies, skipped_systems = filter_known_bodies(
                    stops, self.scanned, self.mapped, self.use_mapping
                )
                rows = route_rows(stops)
                self.route_started = utc_now()
                self._show_route(stops)
                self.export_button.configure(state="normal" if rows else "disabled")
                self.last_rows = rows
                skipped = (
                    T("  //  skipped {bodies} already scanned bodies ({systems} systems)", bodies=skipped_bodies, systems=skipped_systems)
                    if skipped_bodies else ""
                )
                self.status.set(T("ROUTE READY  —  click a system to copy it for the galaxy map{skipped}", skipped=skipped))
                current = self.current_system or read_commander_state().system
                if current:
                    self._track_progress(current)
                if skipped and skipped not in self.status.get():
                    self.status.set(self.status.get() + skipped)
                if not rows:
                    self._alert(
                        T("No route stops"),
                        T("Spansh returned no route stops. Try a larger search radius or a lower minimum scan value."),
                        kind="info",
                    )
        except queue.Empty:
            pass
        self.root.after(100, self._process_events)

    def _show_route(self, stops: list[SystemStop], progress: int = -1, announced: set[int] | None = None) -> None:
        self.tree.delete(*self.tree.get_children())
        self.route_stops = stops
        self.route_items = []
        self.body_items = []
        self.route_progress = progress
        self._announced = set(announced or ())
        for index, stop in enumerate(stops, start=1):
            system_item = self.tree.insert(
                "",
                "end",
                text=f"{index:>2}.  {stop.name}",
                values=(
                    T("{n} bodies", n=len(stop.bodies)) if stop.bodies else T("no bodies to scan"),
                    "",
                    "",
                    format_credits(stop.scan_total) if stop.bodies else "",
                    format_credits(stop.mapping_total) if stop.bodies else "",
                    "" if stop.jumps is None else stop.jumps,
                ),
                open=True,
                tags=("system" if stop.bodies else "system_empty",),
            )
            self.route_items.append(system_item)
            self.body_items.append([])
            for body in stop.bodies:
                valuable = body.subtype.lower().startswith(HIGH_VALUE_SUBTYPES)
                self.body_items[-1].append(self.tree.insert(
                    system_item,
                    "end",
                    text=short_body_name(stop.name, body.name),
                    values=(
                        body.subtype,
                        "—" if body.terraformable is None else T("YES" if body.terraformable else "NO"),
                        format_ls(body.distance_ls),
                        format_credits(body.scan_value),
                        format_credits(body.mapping_value),
                        "",
                    ),
                    tags=("valuable" if valuable else "body",),
                ))
        self._refresh_route_tags()
        body_count = sum(len(stop.bodies) for stop in stops)
        self.summary_vars["systems"].set(str(len(stops)))
        self.summary_vars["bodies"].set(str(body_count))
        self.summary_vars["jumps"].set(str(sum(stop.jumps or 0 for stop in stops)))
        self.summary_vars["scan"].set(format_credits(sum(stop.scan_total for stop in stops)))
        self.summary_vars["mapping"].set(format_credits(sum(stop.mapping_total for stop in stops)))
        self._notify_vr(reset_target=True)
        self._save_route()

    # ------------------------------------------------------------ persistence
    def _save_settings(self, settings: RouteSettings) -> None:
        try:
            data = asdict(settings)
            data["copy_sound"] = bool(self.copy_sound_on.get())
            data["language"] = current_language()
            SETTINGS_FILE.write_text(json.dumps(data, indent=2), encoding="utf-8")
        except OSError as error:
            self._alert(T("Settings not saved"), T("Could not save your settings: {error}", error=error), kind="warning")

    def _load_settings(self) -> None:
        if not SETTINGS_FILE.exists():
            return
        try:
            settings = json.loads(SETTINGS_FILE.read_text(encoding="utf-8"))
        except (OSError, json.JSONDecodeError) as error:
            messagebox.showwarning(T("Settings not loaded"), T("Could not read saved settings: {error}", error=error))
            return
        if not isinstance(settings, dict):
            messagebox.showwarning(T("Settings not loaded"), T("The saved settings file has an invalid format."))
            return
        for name, variable in self.variables.items():
            if name not in settings:
                continue
            value = settings[name]
            if isinstance(variable, tk.BooleanVar):
                variable.set(bool(value))
            elif isinstance(value, float):
                variable.set(_number(value))
            else:
                variable.set("" if value is None else str(value))
        self.copy_sound_on.set(bool(settings.get("copy_sound", True)))
        self.copy_sound.enabled = bool(self.copy_sound_on.get())

    @staticmethod
    def _saved_language() -> str:
        """The language chosen in the app, else the language of Windows."""
        try:
            data = json.loads(SETTINGS_FILE.read_text(encoding="utf-8"))
            if isinstance(data, dict) and data.get("language") in ("de", "en"):
                return str(data["language"])
        except (OSError, ValueError):
            pass
        return system_language()

    def _store_setting(self, key: str, value: Any) -> None:
        """Change one entry of the settings file, keep the rest."""
        try:
            data = json.loads(SETTINGS_FILE.read_text(encoding="utf-8")) if SETTINGS_FILE.exists() else {}
            if not isinstance(data, dict):
                data = {}
            data[key] = value
            SETTINGS_FILE.write_text(json.dumps(data, indent=2), encoding="utf-8")
        except (OSError, json.JSONDecodeError) as error:
            self.status.set(T("SETTING NOT SAVED  —  {error}", error=error))

    def _toggle_language(self) -> None:
        set_language("en" if current_language() == "de" else "de")
        self._store_setting("language", current_language())
        self._rebuild_ui()

    def _rebuild_ui(self) -> None:
        """Build all windows again in the current language - form, route and progress stay."""
        values = {name: variable.get() for name, variable in self.variables.items()}
        follow, sound = self.follow_game.get(), self.copy_sound_on.get()
        busy = str(self.calculate_button["state"]) == "disabled"
        vr_target = self.vr.target if self.vr is not None and self.vr.alive else None
        dialog_open = self.joy_dialog is not None and self.joy_dialog.alive
        if vr_target is not None:
            self.vr.close()
        if dialog_open:
            self.joy_dialog.close()
        for child in self.root.winfo_children():
            child.destroy()
        self.variables = {}
        self._build_ui()
        for name, value in values.items():
            if name in self.variables:
                self.variables[name].set(value)
        self.follow_game.set(follow)
        self.copy_sound_on.set(sound)
        if busy:
            self.calculate_button.configure(state="disabled", text=T("CALCULATING …"))
        if self.route_stops:
            self._show_route(self.route_stops, self.route_progress, self._announced)
            self.export_button.configure(state="normal" if self.last_rows else "disabled")
        self.status.set(T("LANGUAGE: ENGLISH"))
        if vr_target is not None:
            self.open_vr()
            self.vr.target = min(vr_target, max(len(self.route_stops) - 1, 0))
            self.vr.refresh()
        if dialog_open:
            self.open_joystick()

    def _on_sound_toggle(self) -> None:
        self.copy_sound.enabled = bool(self.copy_sound_on.get())
        self._store_setting("copy_sound", self.copy_sound.enabled)
        if self.copy_sound.enabled:
            self.copy_sound.play()  # let the user hear it

    def _export_csv(self) -> None:
        if not self.last_rows:
            return
        path = filedialog.asksaveasfilename(
            title=T("Export route as CSV"),
            defaultextension=".csv",
            filetypes=[(T("CSV file"), "*.csv")],
            initialfile="road-to-riches.csv",
        )
        if not path:
            return
        try:
            with open(path, "w", newline="", encoding="utf-8-sig") as file:
                writer = csv.writer(file, delimiter=";")
                writer.writerow(
                    [T(h) for h in ("System", "Body", "Subtype", "Terraformable", "Distance (LS)", "Scan value (CR)",
                                    "Mapping value (CR)", "Jumps")]
                )
                writer.writerows(row[:3] + (T(row[3]) if row[3] else "",) + row[4:] for row in self.last_rows)
        except OSError as error:
            messagebox.showerror(T("Export failed"), T("Could not write the CSV file: {error}", error=error))
            return
        self.status.set(T("CSV EXPORTED  —  {path}", path=path))


class JoystickDialog:
    """Desktop window to learn the joystick inputs for the VR window."""

    def __init__(self, app: RoadToRichesApp) -> None:
        self.app = app
        self.alive = True
        self.learning: str | None = None
        self._baseline: dict[int, Any] = {}
        self._baseline_keys: set[int] = set()
        self._deadline = 0.0
        c = app
        win = tk.Toplevel(app.root)
        self.window = win
        win.title(T("Joystick & keys"))
        win.configure(bg=c.BG, padx=18, pady=14)
        win.resizable(False, False)
        win.protocol("WM_DELETE_WINDOW", self.close)

        app._section_title(win, "JOYSTICK FOR THE VR WINDOW").pack(anchor="w", pady=(0, 10))
        self.enabled = tk.BooleanVar(value=app.joy_config.enabled)
        tk.Checkbutton(
            win, text=T("Control the VR window with the joystick while looking at it"), variable=self.enabled,
            command=self._changed, bg=c.BG, fg=c.ORANGE, activebackground=c.BG, activeforeground=c.ORANGE_BRIGHT,
            selectcolor=c.INPUT, highlightthickness=0, font=c.font_body,
        ).pack(anchor="w")
        self.take_focus = tk.BooleanVar(value=app.joy_config.take_focus)
        tk.Checkbutton(
            win, text=T("Take the focus from Elite meanwhile (Elite then ignores the joystick)"), variable=self.take_focus,
            command=self._changed, bg=c.BG, fg=c.ORANGE, activebackground=c.BG, activeforeground=c.ORANGE_BRIGHT,
            selectcolor=c.INPUT, highlightthickness=0, font=c.font_body,
        ).pack(anchor="w")

        grid = tk.Frame(win, bg=c.BG)
        grid.pack(fill="x", pady=(12, 6))
        self.labels: dict[str, tk.StringVar] = {}
        for row, action in enumerate(ACTIONS):
            tk.Label(grid, text=T(ACTION_LABELS[action]), bg=c.BG, fg=c.ORANGE_MUTED, font=c.font_label, anchor="w", width=32).grid(
                row=row, column=0, sticky="w", pady=3
            )
            variable = tk.StringVar()
            self.labels[action] = variable
            tk.Label(grid, textvariable=variable, bg=c.INPUT, fg=c.ORANGE_BRIGHT, font=c.font_body, anchor="w", width=38, padx=8, pady=4).grid(
                row=row, column=1, sticky="w", padx=(0, 8)
            )
            app._button(grid, "LEARN", lambda a=action: self.learn(a)).grid(row=row, column=2, padx=(0, 6))
            app._button(grid, "CLEAR", lambda a=action: self.clear(a)).grid(row=row, column=3)

        name_row = tk.Frame(win, bg=c.BG)
        name_row.pack(fill="x", pady=(10, 0))
        tk.Label(name_row, text=T("WINDOW NAME IN ED OVERLAY BOARD"), bg=c.BG, fg=c.ORANGE_MUTED, font=c.font_label).pack(anchor="w")
        self.window_name = tk.StringVar(value=app.joy_config.overlay_window)
        entry = tk.Entry(
            name_row, textvariable=self.window_name, bg=c.INPUT, fg=c.ORANGE_BRIGHT, insertbackground=c.ORANGE,
            relief="flat", highlightthickness=1, highlightbackground=c.LINE, highlightcolor=c.ORANGE, font=c.font_body,
        )
        entry.pack(fill="x", ipady=4, pady=(3, 0))
        entry.bind("<FocusOut>", lambda _e: self._changed())
        entry.bind("<Return>", lambda _e: self._changed())
        tk.Label(name_row, text=T('empty = any overlay window whose name contains "riches"'), bg=c.BG, fg=c.ORANGE_MUTED,
                 font=c.font_label).pack(anchor="w")

        self.live = tk.StringVar()
        tk.Label(win, textvariable=self.live, bg=c.PANEL, fg=c.BLUE, font=c.font_body, anchor="w", padx=10, pady=8).pack(
            fill="x", pady=(12, 8)
        )
        tk.Label(
            win,
            text=T(
                "Windows gives joystick input to every program, but Elite ignores it while it does not have the\n"
                "focus. With \"take the focus\" on, looking at the VR window for half a second takes it (the joystick\n"
                "only works here from then on), looking away gives it back. Without it, Elite sees these inputs too.\n"
                "FOCUS ELITE works any time (also without the VR window): it brings Elite to the front, e.g. when\n"
                "another program took the focus. LEARN also takes a key combination (e.g. Ctrl+Alt+E) - the game\n"
                "sees those keys too while it has the focus. Max. 32 buttons per device; a hat that reports as\n"
                "buttons works too."
            ),
            bg=c.BG, fg=c.ORANGE_MUTED, font=c.font_label, justify="left",
        ).pack(anchor="w")
        self._refresh_labels()
        self._tick()

    def close(self) -> None:
        self._changed()
        self.alive = False
        self.window.destroy()

    def _changed(self) -> None:
        config = self.app.joy_config
        config.enabled = bool(self.enabled.get())
        config.overlay_window = self.window_name.get().strip()
        config.take_focus = bool(self.take_focus.get())
        self.app.repeater = Repeater()
        self.app.save_joy_config()

    def _refresh_labels(self) -> None:
        for action, variable in self.labels.items():
            if action == self.learning:
                variable.set(T("press a button / move the hat / press the keys now …"))
            else:
                binding = self.app.joy_config.bindings.get(action)
                variable.set(binding.label() if binding else T("— not set —"))

    def learn(self, action: str) -> None:
        self.learning = action
        self._baseline = self.app.joystick.read_all() if self.app.joystick.available else {}
        self._baseline_keys = self.app.keyboard.read_all()
        self._deadline = time.monotonic() + 8.0
        self.window.focus_set()  # keys pressed now must not press a focused button of this dialog
        self._refresh_labels()

    def clear(self, action: str) -> None:
        self.app.joy_config.bindings.pop(action, None)
        if self.learning == action:
            self.learning = None
        self._refresh_labels()
        self._changed()

    def _tick(self) -> None:
        if not self.alive:
            return
        app = self.app
        if self.learning:
            current = app.joystick.read_all() if app.joystick.available else {}
            keys_now = app.keyboard.read_all()
            found = detect_new_input(self._baseline, current)
            combo = detect_new_keys(self._baseline_keys, keys_now)
            if found or combo:
                if found:
                    kind, value, device = found
                    binding = Binding(kind, value, device, app.joystick.name(device))
                else:
                    binding = keys_binding(combo)
                app.joy_config.bindings[self.learning] = binding
                self.learning = None
                self._refresh_labels()
                self._changed()
            elif time.monotonic() > self._deadline:
                self.learning = None
                self._refresh_labels()
            else:
                self._baseline = still_held(self._baseline, current)  # released inputs can be learned
                self._baseline_keys &= keys_now
        devices = len(app.joystick.read_all()) if app.joystick.available else 0
        held = sorted(app.read_pressed(app.joy_config.bindings))
        gaze = app.gaze.state(self.window_name.get().strip())
        names = ", ".join(T(ACTION_LABELS[a].split("  ")[0]) for a in held) if held else "—"
        self.live.set(T("{devices} joystick(s)   •   VR window: {gaze}   •   held: {held}", devices=devices, gaze=T(gaze), held=names))
        self.window.after(50, self._tick)


class VRPanel:
    """Large, touch-friendly window for VR (mirrored by ED Overlay Board).

    Designed for input that arrives as posted window messages: no hover effects,
    no dialogs, big targets, and as little typing as possible.
    The overlay board finds it by the window title (titleContains "Road to Riches VR").
    """

    TITLE = "Road to Riches VR"
    ALERT = "#ff4a3d"
    FRAME = 4  # button frame width - the same with and without joystick focus, so nothing moves
    FOCUS_BG = "#0e3346"

    def __init__(self, app: RoadToRichesApp) -> None:
        self.app = app
        self.target = 0
        self.stop_items: list[str] = []
        self._alert_job: str | None = None
        self.hook = ClickHook()
        self.buttons: list[tk.Button] = []
        self.click_targets: dict[int, Any] = {}
        self._flash: tuple[tk.Button, str, tuple[str, str]] | None = None
        self._focused: tk.Button | None = None
        c = app  # palette lives on the main app class
        self.c = c
        families = set(tkfont.families(app.root))
        bold = "Bahnschrift SemiBold" if "Bahnschrift SemiBold" in families else c.font_bold[0]
        body = "Bahnschrift" if "Bahnschrift" in families else c.font_body[0]
        self.f_small = (body, 13)
        self.f_body = (body, 16)
        self.f_bold = (bold, 16)
        self.f_button = (bold, 17)
        self.f_big = (bold, 30)
        self.f_title = (c.font_title[0], 14, "bold")

        win = tk.Toplevel(app.root)
        self.window = win
        win.title(self.TITLE)
        win.geometry("1180x820")
        win.minsize(900, 640)
        win.configure(bg=c.BG)
        win.protocol("WM_DELETE_WINDOW", self.close)
        self.alive = True
        self._styles()
        self._build()
        self.refresh(reset_target=True)
        self.window.after(200, self._keep_on_top)  # once the window really exists on screen
        self.window.after(300, self._attach_clicks)

    def _keep_on_top(self) -> None:
        """Keep the panel above Elite on the desktop - without taking the focus.

        Tk only accepts a mouse message if its window is really visible at that point
        (WindowFromPoint). When Elite gets the focus back it covers the panel and every
        click from the overlay board would be dropped. Re-applied every second because
        raising a window elsewhere (the overlay board does that for scrolling) clears it.
        """
        if not self.alive:
            return
        try:
            import ctypes
            from ctypes import wintypes

            set_window_pos = ctypes.windll.user32.SetWindowPos
            set_window_pos.argtypes = [wintypes.HWND, wintypes.HWND] + [ctypes.c_int] * 4 + [wintypes.UINT]
            set_window_pos.restype = wintypes.BOOL
            hwnd = int(self.window.wm_frame(), 16)
            HWND_TOPMOST = wintypes.HWND(-1)
            SWP_NOSIZE, SWP_NOMOVE, SWP_NOACTIVATE = 0x0001, 0x0002, 0x0010
            if not set_window_pos(hwnd, HWND_TOPMOST, 0, 0, 0, 0, SWP_NOSIZE | SWP_NOMOVE | SWP_NOACTIVATE):
                raise OSError("SetWindowPos failed")
        except (AttributeError, OSError, ValueError, tk.TclError):
            self.window.attributes("-topmost", True)
        self.window.after(1000, self._keep_on_top)

    # ------------------------------------------------------------------ build
    def _styles(self) -> None:
        c = self.c
        style = ttk.Style(self.window)
        style.configure(
            "VR.Treeview",
            background=c.PANEL,
            fieldbackground=c.PANEL,
            foreground=c.ORANGE,
            rowheight=48,
            borderwidth=0,
            font=self.f_body,
        )
        style.layout("VR.Treeview", [("Treeview.treearea", {"sticky": "nswe"})])
        style.configure(
            "VR.Treeview.Heading",
            background=c.PANEL_ALT,
            foreground=c.ORANGE_MUTED,
            relief="flat",
            padding=(8, 6),
            font=self.f_small,
        )
        style.map("VR.Treeview.Heading", background=[("active", c.PANEL_ALT)])
        # selection is cleared right after a tap; the target row is shown with a tag instead
        style.map("VR.Treeview", background=[("selected", c.PANEL)], foreground=[("selected", c.ORANGE)])
        style.configure(
            "VR.Vertical.TScrollbar",
            background=c.LINE,
            troughcolor=c.BG,
            bordercolor=c.BG,
            lightcolor=c.LINE,
            darkcolor=c.LINE,
            arrowcolor=c.ORANGE,
            gripcount=0,
            arrowsize=30,
        )

    def _vr_button(self, parent: tk.Widget, text: str, command: Any, primary: bool = False, width: int = 0) -> tk.Button:
        """A big button. Clicks come from the ClickHook (see vr_input), the joystick calls press()."""
        c = self.c
        button = tk.Button(
            parent,
            text=T(text),
            bg=c.ORANGE if primary else c.PANEL_ALT,
            fg=c.TEXT_ON_ORANGE if primary else c.ORANGE_BRIGHT,
            activebackground=c.ORANGE_BRIGHT,
            activeforeground=c.TEXT_ON_ORANGE,
            disabledforeground=c.LINE,
            relief="flat",
            bd=0,
            highlightthickness=self.FRAME,
            highlightbackground=c.ORANGE if primary else c.ORANGE_MUTED,
            highlightcolor=c.ORANGE if primary else c.ORANGE_MUTED,
            font=self.f_button,
            padx=16,
            pady=14,
            width=width,
        )
        button.action = command  # type: ignore[attr-defined]
        self.buttons.append(button)
        if not self.hook.available:  # fallback: Tk's own click handling
            button.configure(command=lambda: self.press(button))
        return button

    def press(self, button: tk.Button) -> None:
        if not button.winfo_exists() or str(button["state"]) == "disabled":
            return
        # visible tap feedback (there are no hover events in VR)
        if self._flash is not None:
            self._flash[0].after_cancel(self._flash[1])
            self._end_flash()
        normal = (button.cget("bg"), button.cget("fg"))
        button.configure(bg=self.c.BLUE, fg=self.c.TEXT_ON_ORANGE)
        self._flash = (button, button.after(160, self._end_flash), normal)
        button.action()  # type: ignore[attr-defined]

    def _end_flash(self) -> None:
        if self._flash is None:
            return
        button, _job, (bg, fg) = self._flash
        self._flash = None
        if button.winfo_exists() and button.cget("bg") == self.c.BLUE:  # the action may have recolored it
            button.configure(bg=bg, fg=fg)

    def _attach_clicks(self) -> None:
        """Hook the windows of the buttons and the route list once Tk has created them."""
        if not self.alive or not self.hook.available:
            return
        self.window.update_idletasks()
        targets: dict[int, Any] = {}
        for button in self.buttons:
            targets[button.winfo_id()] = lambda x, y, b=button: self._inside(b, x, y) and self.press(b)
        targets[self.stops.winfo_id()] = self._on_stop_click
        self.click_targets = {hwnd: handler for hwnd, handler in targets.items() if self.hook.attach(hwnd)}
        if len(self.click_targets) < len(targets):  # not all hooked: let Tk handle those buttons
            for button in self.buttons:
                if button.winfo_id() not in self.click_targets:
                    button.configure(command=lambda b=button: self.press(b))
        self._poll_clicks()

    @staticmethod
    def _inside(widget: tk.Widget, x: int, y: int) -> bool:
        return 0 <= x < widget.winfo_width() and 0 <= y < widget.winfo_height()

    def _poll_clicks(self) -> None:
        if not self.alive:
            return
        for hwnd, x, y in self.hook.take():
            handler = self.click_targets.get(hwnd)
            if handler is not None:
                handler(x, y)
        self.window.after(20, self._poll_clicks)

    def _build(self) -> None:
        c = self.c
        win = self.window
        win.grid_columnconfigure(0, weight=1)
        win.grid_rowconfigure(2, weight=1)

        # header: app name + current system
        header = tk.Frame(win, bg=c.BG, padx=18, pady=10)
        header.grid(row=0, column=0, sticky="ew")
        tk.Label(header, text="ROAD TO RICHES", bg=c.BG, fg=c.ORANGE, font=self.f_title).pack(side="left")
        self.current_var = tk.StringVar()
        tk.Label(header, textvariable=self.current_var, bg=c.BG, fg=c.BLUE, font=self.f_bold).pack(side="right")
        self.joy_label = tk.Label(header, text="", bg=c.BG, fg=c.ORANGE_MUTED, font=self.f_small)
        self.joy_label.pack(side="right", padx=(0, 24))
        self.joy_state = ""
        self._joy_focus = ""
        self.focus = 0
        tk.Frame(win, bg=c.ORANGE, height=2).grid(row=0, column=0, sticky="sew", padx=18)

        # target card
        card = tk.Frame(win, bg=c.PANEL_ALT, highlightthickness=2, highlightbackground=c.ORANGE, padx=18, pady=12)
        card.grid(row=1, column=0, sticky="ew", padx=18, pady=(12, 10))
        card.grid_columnconfigure(1, weight=1)
        self.prev_button = self._vr_button(card, "◀", lambda: self.step_target(-1), width=3)
        self.prev_button.grid(row=0, column=0, rowspan=3, sticky="ns", padx=(0, 16))
        self.target_label = tk.StringVar()
        self.target_name = tk.StringVar()
        self.target_info = tk.StringVar()
        tk.Label(card, textvariable=self.target_label, bg=c.PANEL_ALT, fg=c.ORANGE_MUTED, font=self.f_small, anchor="w").grid(
            row=0, column=1, sticky="ew"
        )
        tk.Label(card, textvariable=self.target_name, bg=c.PANEL_ALT, fg=c.ORANGE_BRIGHT, font=self.f_big, anchor="w").grid(
            row=1, column=1, sticky="ew"
        )
        tk.Label(card, textvariable=self.target_info, bg=c.PANEL_ALT, fg=c.BLUE, font=self.f_body, anchor="w").grid(
            row=2, column=1, sticky="ew"
        )
        self.next_button = self._vr_button(card, "▶", lambda: self.step_target(1), width=3)
        self.next_button.grid(row=0, column=2, rowspan=3, sticky="ns", padx=(16, 0))

        # lists: route stops | bodies of the target system
        lists = tk.Frame(win, bg=c.BG)
        lists.grid(row=2, column=0, sticky="nsew", padx=18)
        lists.grid_columnconfigure(0, weight=5, uniform="lists")
        lists.grid_columnconfigure(1, weight=6, uniform="lists")
        lists.grid_rowconfigure(0, weight=1)
        self.stops = self._tree(lists, 0, ("value",), {"#0": ("ROUTE", 280, "w"), "value": ("VALUE", 150, "e")})
        self.stops.bind("<<TreeviewSelect>>", self._on_stop_tap)
        self.bodies = self._tree(
            lists,
            1,
            ("type", "dist", "value"),
            {"#0": ("BODY", 90, "w"), "type": ("TYPE", 210, "w"), "dist": ("DISTANCE", 150, "e"), "value": ("VALUE", 150, "e")},
        )
        self.bodies.bind("<<TreeviewSelect>>", lambda _e: self.bodies.selection_remove(self.bodies.selection()))

        # controls
        bar = tk.Frame(win, bg=c.BG, padx=18, pady=10)
        bar.grid(row=3, column=0, sticky="ew")
        from_game = self._vr_button(bar, "◎ FROM GAME", self.from_game)
        from_game.pack(side="left")
        self.follow_button = self._vr_button(bar, "", self.toggle_follow)
        self.follow_button.pack(side="left", padx=(10, 0))
        # joystick LEFT/RIGHT walks through these places, SELECT uses the highlighted one:
        # the route list (copies the highlighted system), FROM GAME, FOLLOW. UP/DOWN browse the list.
        self.nav_buttons: list[tk.Widget] = [self.stops, from_game, self.follow_button]
        self.focus = 0
        self._frame_colors = {str(b): b.cget("highlightbackground") for b in self.nav_buttons if b is not self.stops}

        # status / alerts
        self.status_label = tk.Label(
            win, textvariable=self.app.status, bg=c.PANEL, fg=c.ORANGE_BRIGHT, font=self.f_small,
            anchor="w", padx=18, pady=10, wraplength=1100, justify="left",
        )
        self.status_label.grid(row=4, column=0, sticky="ew")
        self.window.bind("<Configure>", lambda e: e.widget is self.window and self.status_label.configure(wraplength=max(400, e.width - 40)))
        self._update_follow_button()

    def _tree(self, parent: tk.Widget, column: int, columns: tuple[str, ...], headings: dict[str, tuple[str, int, str]]) -> ttk.Treeview:
        c = self.c
        frame = tk.Frame(parent, bg=c.PANEL, highlightthickness=3, highlightbackground=c.LINE, highlightcolor=c.LINE)
        frame.grid(row=0, column=column, sticky="nsew", padx=(0, 10) if column == 0 else (0, 0))
        frame.grid_columnconfigure(0, weight=1)
        frame.grid_rowconfigure(0, weight=1)
        tree = ttk.Treeview(frame, columns=columns, show="tree headings", style="VR.Treeview")
        for name, (title, width, anchor) in headings.items():
            tree.heading(name, text=T(title), anchor=anchor)
            tree.column(name, width=width, minwidth=60, anchor=anchor, stretch=name in ("#0", "type"))
        tree.tag_configure("visited", foreground=c.LINE)
        tree.tag_configure("target", background=c.ORANGE, foreground=c.TEXT_ON_ORANGE, font=self.f_bold)
        tree.tag_configure("stop", foreground=c.ORANGE_BRIGHT)
        tree.tag_configure("empty", foreground=c.ORANGE_MUTED)
        tree.tag_configure("body", foreground=c.ORANGE)
        tree.tag_configure("valuable", foreground=c.BLUE)
        scroll = ttk.Scrollbar(frame, orient="vertical", command=tree.yview, style="VR.Vertical.TScrollbar")
        tree.configure(yscrollcommand=scroll.set)
        tree.grid(row=0, column=0, sticky="nsew")
        scroll.grid(row=0, column=1, sticky="ns")
        return tree

    # --------------------------------------------------------------- joystick
    def hwnd(self) -> int:
        return int(self.window.wm_frame(), 16)

    def set_joystick_state(self, state: str, focus: str = "") -> None:
        if (state, focus) == (self.joy_state, self._joy_focus):
            return
        self.joy_state, self._joy_focus = state, focus
        c = self.c
        if state == LOOKING and focus == "held":
            self.joy_label.configure(text=T("◆ JOYSTICK  ·  ELITE PAUSED"), fg=c.BLUE)
        elif state == LOOKING and focus == "waiting":
            self.joy_label.configure(text="◇ JOYSTICK …", fg=c.ORANGE_MUTED)
        elif state == LOOKING:
            self.joy_label.configure(text="◆ JOYSTICK", fg=c.BLUE)
        elif state == NOT_LOOKING:
            self.joy_label.configure(text=T("JOYSTICK: look here"), fg=c.ORANGE_MUTED)
        elif state:
            self.joy_label.configure(text=f"JOYSTICK: {T(state)}", fg=c.ORANGE_MUTED)
        else:
            self.joy_label.configure(text="")
        self._show_focus()

    def _show_focus(self) -> None:
        """Blue frame and dark blue background on the joystick button (only while looked at)."""
        focused = self.nav_buttons[self.focus] if self.joy_state == LOOKING else None
        if focused is self._focused:
            return
        previous, self._focused = self._focused, focused
        if previous is not None:
            self._style_button(previous)
        if focused is not None:
            self._style_button(focused)

    def _style_button(self, button: tk.Widget) -> None:
        if button is self.stops:  # the list: blue frame around it
            color = self.c.BLUE if button is self._focused else self.c.LINE
            self.stops.master.configure(highlightbackground=color, highlightcolor=color)
            return
        if button is self.follow_button:
            self._update_follow_button()
            return
        focused = button is self._focused
        frame = self.c.BLUE if focused else self._frame_colors[str(button)]
        button.configure(highlightbackground=frame, highlightcolor=frame, bg=self.FOCUS_BG if focused else self.c.PANEL_ALT)

    def handle_nav(self, action: str) -> None:
        if action in ("up", "down"):  # browse the list (the focus moves there), copying is SELECT
            self.focus = self.nav_buttons.index(self.stops)
            self._show_focus()
            self.step_target(-1 if action == "up" else 1, copy=False)
        elif action in ("left", "right"):
            self.focus = (self.focus + (1 if action == "right" else -1)) % len(self.nav_buttons)
            self._show_focus()
        elif action == "select":
            place = self.nav_buttons[self.focus]
            if place is self.stops:
                self.copy_target()  # only copies - never presses a button
            else:
                self.press(place)  # type: ignore[arg-type]

    # ---------------------------------------------------------------- actions
    def close(self) -> None:
        self.app._release_focus()
        self.alive = False
        self.window.destroy()

    def show_alert(self, message: str) -> None:
        self.status_label.configure(fg=self.ALERT)
        if self._alert_job is not None:
            self.window.after_cancel(self._alert_job)
        self._alert_job = self.window.after(10000, lambda: self.status_label.configure(fg=self.c.ORANGE_BRIGHT))

    def from_game(self) -> None:
        self.app._fill_from_game(silent=False)
        self.refresh()

    def toggle_follow(self) -> None:
        self.app.follow_game.set(not self.app.follow_game.get())
        self.app._on_follow_toggle()
        self._update_follow_button()

    def _update_follow_button(self) -> None:
        on = bool(self.app.follow_game.get())
        c = self.c
        focused = self._focused is self.follow_button
        frame = c.BLUE if focused else (c.ORANGE if on else c.ORANGE_MUTED)
        self.follow_button.configure(
            text=T("FOLLOW: ON" if on else "FOLLOW: OFF"),
            bg=c.ORANGE if on else (self.FOCUS_BG if focused else c.PANEL_ALT),
            fg=c.TEXT_ON_ORANGE if on else c.ORANGE_BRIGHT,
            highlightbackground=frame,
            highlightcolor=frame,
        )

    def step_target(self, delta: int, copy: bool = True) -> None:
        if self.app.route_stops:
            self.target = min(len(self.app.route_stops) - 1, max(0, self.target + delta))
            self.refresh()
            if copy:  # ◀ / ▶ tapped; the joystick browses without copying
                self.copy_target()

    def copy_target(self) -> None:
        stops = self.app.route_stops
        if stops:
            self.app._copy_system(stops[self.target].name, T("TARGET {n}/{total} COPIED", n=self.target + 1, total=len(stops)))

    def _on_stop_tap(self, _event: tk.Event) -> None:
        selection = self.stops.selection()
        if not selection:
            return
        self.stops.selection_remove(selection)
        if self.stops.winfo_id() in self.click_targets:
            return  # taps come from the click hook (Tk sees posted clicks unreliably)
        if selection[0] in self.stop_items:
            self._copy_stop(self.stop_items.index(selection[0]))

    def _on_stop_click(self, x: int, y: int) -> None:
        if not self._inside(self.stops, x, y) or self.stops.identify_region(x, y) == "heading":
            return
        row = self.stops.identify_row(y)
        if row in self.stop_items:
            self._copy_stop(self.stop_items.index(row))

    def _copy_stop(self, index: int) -> None:
        """A tap on a system only copies its name (for the galaxy map) - the target stays."""
        stops = self.app.route_stops
        self.app._copy_system(stops[index].name, T("STOP {n}/{total} COPIED", n=index + 1, total=len(stops)))

    # ---------------------------------------------------------------- display
    def refresh(self, reset_target: bool = False) -> None:
        if not self.alive:
            return
        app = self.app
        stops = app.route_stops
        self._update_follow_button()
        self.current_var.set(f"◉  {app.current_system}" if app.current_system else T("◉  current system unknown"))
        if reset_target or self.target >= len(stops):
            self.target = app.target_index()

        self.stops.delete(*self.stops.get_children())
        self.stop_items = []
        for index, stop in enumerate(stops):
            done = app.stop_done(index)
            if index == self.target:
                tag = "target"
            elif done:
                tag = "visited"
            else:
                tag = "stop" if stop.bodies else "empty"
            prefix = "✓" if done else ("◉" if index == app.route_progress else f"{index + 1}.")
            value = stop.mapping_total if app.use_mapping else stop.scan_total
            item = self.stops.insert(
                "", "end", text=f" {prefix}  {stop.name}", values=(format_credits(value) if stop.bodies else "",), tags=(tag,)
            )
            self.stop_items.append(item)
        if self.stop_items:
            self.stops.see(self.stop_items[self.target])

        self.bodies.delete(*self.bodies.get_children())
        if not stops:
            self.target_label.set(T("NO ROUTE"))
            self.target_name.set(T("Plot a route on the desktop"))
            self.target_info.set(T("CALCULATE ROUTE in the main window - it shows up here."))
            for button in (self.prev_button, self.next_button):
                button.configure(state="disabled")
            return
        for button in (self.prev_button, self.next_button):
            button.configure(state="normal")
        stop = stops[self.target]
        done = app.stop_done(self.target)
        if done:
            kind = "COMPLETE ✓"
        elif self.target == app.route_progress:
            kind = "SCAN HERE"
        elif self.target == app.target_index():
            kind = "NEXT TARGET"
        else:
            kind = "TARGET"
        self.target_label.set(f"{T(kind)}   {self.target + 1} / {len(stops)}")
        self.target_name.set(stop.name)
        jumps = "" if stop.jumps is None else T("   •   {n} jump" if stop.jumps == 1 else "   •   {n} jumps", n=stop.jumps)
        if stop.bodies:
            left = sum(1 for body in stop.bodies if not app.body_done(body))
            count = (
                T("{left} of {total} bodies left", left=left, total=len(stop.bodies))
                if left and left < len(stop.bodies)
                else T("{n} bodies", n=len(stop.bodies))
            )
            self.target_info.set(
                T("{count}   •   scan {scan}   •   mapped {mapped}{jumps}", count=count, scan=format_credits(stop.scan_total),
                  mapped=format_credits(stop.mapping_total), jumps=jumps)
            )
        else:
            self.target_info.set(T("no bodies to scan") + jumps)
        for body in stop.bodies:
            body_finished = app.body_done(body)
            valuable = body.subtype.lower().startswith(HIGH_VALUE_SUBTYPES)
            self.bodies.insert(
                "",
                "end",
                text=f" {'✓ ' if body_finished else ''}{short_body_name(stop.name, body.name)}",
                values=(
                    body.subtype + ("  · TERRA" if body.terraformable else ""),
                    format_ls(body.distance_ls),
                    format_credits(body.mapping_value if app.use_mapping else body.scan_value),
                ),
                tags=("visited" if body_finished else ("valuable" if valuable else "body"),),
            )


def main() -> None:
    import argparse

    parser = argparse.ArgumentParser(description="Road to Riches exploration planner")
    parser.add_argument("--vr", action="store_true", help="also open the VR window (for ED Overlay Board)")
    args = parser.parse_args()
    root = tk.Tk()
    app = RoadToRichesApp(root)
    if args.vr:
        app.open_vr()
    root.mainloop()


if __name__ == "__main__":
    main()
