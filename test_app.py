import os
import tempfile
import unittest
from pathlib import Path

from app import (
    RouteSettings,
    SpanshAPIError,
    build_route_groups,
    build_route_rows,
    format_credits,
    format_ls,
    parse_int,
    parse_number,
    BodyStop,
    JournalWatcher,
    ScanLog,
    filter_known_bodies,
    load_route,
    save_route,
    SystemStop,
    find_arrival,
    read_commander_state,
    stop_done,
    short_body_name,
    USER_AGENT,
    create_route,
    copy_sound_samples,
    write_copy_sound,
)


class SpanshRequestTests(unittest.TestCase):
    def test_requests_identify_the_app(self):
        import io
        import json as _json
        from unittest import mock

        import app

        sent = []

        def fake_urlopen(request, timeout=0):
            sent.append(request)
            body = {"job": "abc"} if len(sent) == 1 else {"state": "completed", "status": "ok", "result": []}
            return io.BytesIO(_json.dumps(body).encode())

        settings = RouteSettings(source="Sol", range_ly=50.0)
        with mock.patch.object(app.urllib.request, "urlopen", fake_urlopen), mock.patch.object(app, "POLL_INTERVAL_SECONDS", 0):
            create_route(settings)
        self.assertEqual(len(sent), 2)
        for request in sent:
            self.assertEqual(request.get_header("User-agent"), USER_AGENT)
        self.assertTrue(USER_AGENT.startswith("ED-Road-to-Riches/"))


class CopySoundTests(unittest.TestCase):
    def test_sound_is_short_and_not_clipping(self):
        samples = copy_sound_samples(8000)
        self.assertAlmostEqual(len(samples) / 8000, 0.42, places=2)
        self.assertLessEqual(max(abs(v) for v in samples), 0.45 + 1e-9)
        self.assertAlmostEqual(samples[-1], 0.0, places=3)

    def test_wav_file(self):
        import wave

        with tempfile.TemporaryDirectory() as folder:
            path = Path(folder, "sub", "copy.wav")
            write_copy_sound(path, rate=8000)
            with wave.open(str(path)) as file:
                self.assertEqual((file.getnchannels(), file.getsampwidth(), file.getframerate()), (1, 2, 8000))
                self.assertGreater(file.getnframes(), 3000)


class RouteSettingsTests(unittest.TestCase):
    def test_payload_matches_spansh_fields_and_defaults(self) -> None:
        settings = RouteSettings(source=" Sol ", range_ly=65.0)

        self.assertEqual(
            settings.to_payload(),
            {
                "from": "Sol",
                "range": "65",
                "radius": "25",
                "max_results": "100",
                "max_distance": "50000",
                "min_value": "100000",
                "use_mapping_value": "0",
                "avoid_thargoids": "1",
                "loop": "1",
            },
        )

    def test_payload_includes_destination_when_set(self) -> None:
        payload = RouteSettings(source="Sol", destination="Colonia", range_ly=65.5).to_payload()

        self.assertEqual(payload["to"], "Colonia")
        self.assertEqual(payload["range"], "65.5")

    def test_payload_rejects_non_finite_range(self) -> None:
        with self.assertRaises(ValueError):
            RouteSettings(source="Sol", range_ly=float("inf")).to_payload()


class RouteRowsTests(unittest.TestCase):
    BODY = {
        "name": "Example 1",
        "subtype": "Earth-like world",
        "is_terraformable": True,
        "distance_to_arrival": 1510.710348,
        "estimated_scan_value": 500000,
        "estimated_mapping_value": 1200000,
    }

    def test_flattens_systems_and_bodies_for_csv(self) -> None:
        rows = build_route_rows({"result": [{"name": "Example", "jumps": 2, "bodies": [self.BODY]}]})

        self.assertEqual(
            rows,
            [("Example", "Example 1", "Earth-like world", "Yes", 1511, 500000, 1200000, 2)],
        )

    def test_keeps_systems_with_no_bodies_in_route(self) -> None:
        rows = build_route_rows({"result": [{"name": "Sol", "jumps": 1, "bodies": []}]})

        self.assertEqual(rows, [("Sol", "", "", "", "", "", "", 1)])

    def test_loop_return_is_its_own_stop_and_bodies_are_deduplicated(self) -> None:
        stops = build_route_groups(
            {
                "result": [
                    {"name": "Alpha", "jumps": 0, "bodies": []},
                    {"name": "Beta", "jumps": 3, "bodies": [self.BODY, self.BODY]},
                    {"name": "Alpha", "jumps": 2, "bodies": []},
                ]
            }
        )

        self.assertEqual([(s.name, s.jumps, len(s.bodies)) for s in stops], [("Alpha", 0, 0), ("Beta", 3, 1), ("Alpha", 2, 0)])
        self.assertEqual(stops[1].bodies[0].distance_ls, 1510.710348)
        self.assertEqual(stops[1].mapping_total, 1200000)

    def test_bodies_sorted_by_distance(self) -> None:
        near = {**self.BODY, "name": "X 2", "distance_to_arrival": 12.4}
        stops = build_route_groups({"result": [{"name": "X", "jumps": 1, "bodies": [self.BODY, near]}]})

        self.assertEqual([b.name for b in stops[0].bodies], ["X 2", "Example 1"])

    def test_rejects_missing_result_list(self) -> None:
        with self.assertRaises(SpanshAPIError):
            build_route_rows({"state": "completed"})


class FormattingTests(unittest.TestCase):
    def test_light_seconds_are_rounded_with_thousands_dot(self) -> None:
        self.assertEqual(format_ls(1510.710348), "1.511 LS")
        self.assertEqual(format_ls(435.866909), "436 LS")
        self.assertEqual(format_ls(5.26), "5,3 LS")
        self.assertEqual(format_ls(None), "—")

    def test_credits(self) -> None:
        self.assertEqual(format_credits(1276031), "1.276.031 CR")

    def test_short_body_name(self) -> None:
        self.assertEqual(short_body_name("Eol Prou PX-T d3-1190", "Eol Prou PX-T d3-1190 A 6"), "A 6")
        self.assertEqual(short_body_name("Sol", "Earth"), "Earth")

    def test_parses_german_number_input(self) -> None:
        self.assertEqual(parse_number("65,5"), 65.5)
        self.assertEqual(parse_number("65.5"), 65.5)
        self.assertEqual(parse_int("100.000"), 100000)


class JournalTests(unittest.TestCase):
    def test_reads_latest_system_and_jump_range_by_modification_time(self) -> None:
        with tempfile.TemporaryDirectory() as folder:
            old = Path(folder, "Journal.211015174210.01.log")  # old name format sorts last alphabetically
            new = Path(folder, "Journal.2026-11-11T200803.01.log")
            old.write_text('{ "event":"FSDJump", "StarSystem":"Deciat" }\n', encoding="utf-8")
            new.write_text(
                '{ "event":"Loadout", "Ship":"type7", "ShipName":" ", "MaxJumpRange":31.62681 }\n'
                '{ "event":"Location", "StarSystem":"Sol" }\n'
                '{ "event":"FSDJump", "StarSystem":"Col 285 Sector QD-B b29-4" }\n'
                'not json\n',
                encoding="utf-8",
            )
            os.utime(old, (1_000_000, 1_000_000))
            state = read_commander_state(Path(folder))

        self.assertEqual(state.system, "Col 285 Sector QD-B b29-4")
        self.assertEqual(state.jump_range_ly, 31.62681)
        self.assertEqual(state.ship, "type7")

    def test_missing_folder_returns_empty_state(self) -> None:
        state = read_commander_state(Path("does-not-exist"))
        self.assertIsNone(state.system)


class JournalWatcherTests(unittest.TestCase):
    def test_reads_only_new_complete_lines_and_switches_files(self) -> None:
        with tempfile.TemporaryDirectory() as folder:
            first = Path(folder, "Journal.2026-11-12T191415.01.log")
            first.write_text('{ "event":"FSDJump", "StarSystem":"A" }\n{ "event":"Sc', encoding="utf-8")
            watcher = JournalWatcher(Path(folder))
            self.assertEqual([e["StarSystem"] for e in watcher.poll()], ["A"])
            self.assertEqual(watcher.poll(), [])  # half-written line is kept for later
            with open(first, "a", encoding="utf-8") as file:
                file.write('an", "BodyName":"A 1" }\n')
            self.assertEqual(watcher.poll(), [{"event": "Scan", "BodyName": "A 1"}])

            second = Path(folder, "Journal.2026-11-12T201500.01.log")
            second.write_text('{ "event":"Location", "StarSystem":"B" }\n', encoding="utf-8")
            os.utime(first, (1_000_000, 1_000_000))
            self.assertEqual(watcher.poll(), [{"event": "Location", "StarSystem": "B"}])


class ProgressTests(unittest.TestCase):
    def setUp(self) -> None:
        body = BodyStop("HIP 88436 3", "High metal content world", True, 1849.8, 160000, 700000)
        self.stops = [SystemStop("Col 285 Sector XR-Z c14-2", 0, []), SystemStop("HIP 88436", 1, [body]), SystemStop("Col 285 Sector XR-Z c14-2", 1, [])]

    def test_arrival_moves_forward_only(self) -> None:
        self.assertEqual(find_arrival(self.stops, -1, "col 285 sector xr-z c14-2"), 0)
        self.assertEqual(find_arrival(self.stops, 0, "HIP 88436"), 1)
        self.assertEqual(find_arrival(self.stops, 1, "Col 285 Sector XR-Z c14-2"), 2)  # loop return
        self.assertIsNone(find_arrival(self.stops, 1, "HIP 88436"))

    def test_system_done_when_its_bodies_are_scanned(self) -> None:
        self.assertFalse(stop_done(self.stops, 1, 1, set(), set(), use_mapping=False))
        self.assertTrue(stop_done(self.stops, 1, 1, {"hip 88436 3"}, set(), use_mapping=False))
        # with mapping value a plain scan is not enough, the DSS mapping is needed
        self.assertFalse(stop_done(self.stops, 1, 1, {"hip 88436 3"}, set(), use_mapping=True))
        self.assertTrue(stop_done(self.stops, 1, 1, set(), {"hip 88436 3"}, use_mapping=True))

    def test_system_without_bodies_done_once_reached(self) -> None:
        self.assertFalse(stop_done(self.stops, 0, -1, set(), set(), False))
        self.assertTrue(stop_done(self.stops, 0, 0, set(), set(), False))


class ScanLogTests(unittest.TestCase):
    def test_logs_planets_once_and_reloads(self) -> None:
        with tempfile.TemporaryDirectory() as folder:
            path = Path(folder, "sub", "scan_log.csv")
            log = ScanLog(path)
            self.assertFalse(log.load())
            scan = {"timestamp": "t", "event": "Scan", "BodyName": "HIP 88436 3", "PlanetClass": "High metal content body", "StarSystem": "HIP 88436"}
            self.assertTrue(log.add(scan))
            self.assertFalse(log.add(scan))  # duplicate
            self.assertFalse(log.add({"event": "Scan", "BodyName": "HIP 88436", "StarType": "A"}))  # star: not logged
            self.assertTrue(log.add({"event": "SAAScanComplete", "BodyName": "HIP 88436 3"}))

            again = ScanLog(path)
            self.assertTrue(again.load())
            self.assertEqual(again.scanned, {"hip 88436 3"})
            self.assertEqual(again.mapped, {"hip 88436 3"})
            self.assertEqual(path.read_text(encoding="utf-8-sig").splitlines()[0], "Time (UTC);System;Body;Planet class;Event")

    def test_imports_history_from_journals(self) -> None:
        with tempfile.TemporaryDirectory() as folder:
            Path(folder, "Journal.2026-11-12T191415.01.log").write_text(
                '{ "event":"Scan", "BodyName":"A 1", "PlanetClass":"Water world" }\n'
                '{ "event":"Scan", "BodyName":"A", "StarType":"G" }\n'
                '{ "event":"SAAScanComplete", "BodyName":"A 1" }\n',
                encoding="utf-8",
            )
            log = ScanLog(Path(folder, "log.csv"))
            self.assertEqual(log.import_journals(Path(folder)), 2)
            self.assertEqual((log.scanned, log.mapped), ({"a 1"}, {"a 1"}))


class FilterAndRouteFileTests(unittest.TestCase):
    def setUp(self) -> None:
        def body(name: str) -> BodyStop:
            return BodyStop(name, "Water world", False, 100.0, 1, 2)

        self.stops = [
            SystemStop("Src", 0, []),
            SystemStop("A", 2, [body("A 1")]),
            SystemStop("B", 3, [body("B 1"), body("B 2")]),
            SystemStop("Src", 1, []),
        ]

    def test_drops_scanned_bodies_and_empty_systems(self) -> None:
        stops, bodies, systems = filter_known_bodies(self.stops, {"a 1", "b 2"}, set(), use_mapping=False)

        self.assertEqual([(s.name, s.jumps, [b.name for b in s.bodies]) for s in stops], [("Src", 0, []), ("B", 5, ["B 1"]), ("Src", 1, [])])
        self.assertEqual((bodies, systems), (2, 1))

    def test_mapping_mode_keeps_scanned_but_unmapped_bodies(self) -> None:
        stops, bodies, _ = filter_known_bodies(self.stops, {"a 1"}, set(), use_mapping=True)
        self.assertEqual(bodies, 0)
        self.assertEqual(len(stops), 4)

    def test_route_round_trip(self) -> None:
        with tempfile.TemporaryDirectory() as folder:
            path = Path(folder, "route.json")
            save_route(path, self.stops, 1, {0, 1}, "2026-11-12T18:00:00Z")
            stops, progress, announced, started = load_route(path)

        self.assertEqual(stops, self.stops)
        self.assertEqual((progress, announced, started), (1, {0, 1}, "2026-11-12T18:00:00Z"))

    def test_broken_route_file_is_ignored(self) -> None:
        with tempfile.TemporaryDirectory() as folder:
            path = Path(folder, "route.json")
            path.write_text("{ not json", encoding="utf-8")
            self.assertIsNone(load_route(path))
            self.assertIsNone(load_route(Path(folder, "missing.json")))


if __name__ == "__main__":
    unittest.main()
