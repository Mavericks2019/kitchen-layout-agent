import json
import os
import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch

import catalog
import geometry


class SampleCatalogTests(unittest.TestCase):
    def setUp(self):
        directory = tempfile.TemporaryDirectory()
        self.addCleanup(directory.cleanup)
        self.root = Path(directory.name) / "inputs"
        self.demo = json.loads(catalog.BUNDLED.read_bytes())
        change = patch.dict(os.environ, KITCHEN_DATA_DIR=str(self.root))
        change.start()
        self.addCleanup(change.stop)

    def write(self, relative, raw):
        path = self.root / relative
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_text(json.dumps(raw), encoding="utf-8-sig")
        return path

    def test_standalone_demo(self):
        row, = catalog.samples()
        self.assertEqual((row["width"], row["height"], row["area"]), (2973, 4064, 12.08))
        self.assertEqual(catalog.load_sample(row["id"]), self.demo)
        self.assertTrue(geometry.parse_room(self.demo)["bands"])

    def test_dates_kitchens_only_and_duplicate_names(self):
        original = {"data": {"room_configs": [self.demo, self.demo]}}
        self.write("0920/production/inputs/InGeminiData_a.json", original)
        self.write("0920/json_results/InGeminiData_a.json", original)
        self.write("1013/InGeminiData_a.json", original)
        self.write("1105/InGeminiData_b.json", dict(self.demo, room_type="Bedroom"))
        self.write("1105/InGeminiData_invalid.json", {"data": []})
        self.write("1105/InGeminiData_kitchen_result.json", original)
        self.write(catalog.DEMO_PATH, self.demo)
        rows = catalog.samples()
        self.assertEqual([r["group"] for r in rows],
                         ["20261208-225937", "1013", "0920/production/inputs"])
        self.assertEqual(rows[0]["id"], "demo")
        self.assertEqual(rows[1]["roomCount"], 2)
        self.assertNotEqual(rows[1]["id"], rows[2]["id"])
        self.assertEqual(catalog.load_sample(rows[1]["id"]), original)
        rows[0].clear()
        self.assertTrue(catalog.samples()[0])

    def test_only_indexed_ids_are_accepted(self):
        path = self.write("InGeminiData_a.json", self.demo)
        sid = catalog.samples()[0]["id"]
        for value in (str(path), "../../sample/kitchen.json", "", None, []):
            with self.assertRaises(ValueError):
                catalog.load_sample(value)
        path.unlink()
        with self.assertRaises(ValueError):
            catalog.load_sample(sid)

    def test_source_measurements_match_plan(self):
        self.write("InGeminiData_1.json", {"room_data": {"ground_contour_points": []}})
        self.write("InGeminiData_2.json", {"ground_contour_points": [
            [0, 0], [3012.365, 0], [3200.012, 3000.125], [0, 3000.125]
        ]})
        row, = catalog.samples()
        parsed = geometry.parse_room(catalog.load_sample(row["id"]))
        for key in ("area", "height", "width"):
            self.assertEqual(row[key], parsed[key])

    def test_external_batch_recognizes_the_unrenamed_demo(self):
        name = "InGeminiData_01537fc8-example.json"
        self.write("1013/" + name, self.demo)
        self.write(catalog.DEMO_PATH.parent / name, self.demo)
        demo, other = catalog.samples()
        self.assertEqual(demo["id"], "demo")
        self.assertEqual(demo["group"], catalog.DEMO_PATH.parent.name)
        self.assertNotEqual(other["id"], "demo")

    def test_standalone_matches_repository_demo(self):
        raw = json.loads((catalog.DEFAULT_ROOT / catalog.DEMO_PATH).read_bytes())
        self.assertEqual(geometry.parse_room(self.demo), geometry.parse_room(raw))


class RepositoryFixturesTests(unittest.TestCase):
    # Public fixtures may contain dimensions and short enums, never service
    # settings, resource IDs, filenames, user-supplied names or other spaces.
    fields = set("""
        data room_configs room_type room_data area ceiling_height depth room_height
        wall_finished_surface width ground_contour_points point yinyang_type x y z
        walls line2d points holes type subType groundHeight height labels category_type
        is_chang_width is_change_depth is_must_have num baseData otherBaseDatas
    """.split())
    for axis in "wide depth height front back left right".split():
        for name in (axis, "min" + axis.title(), "max" + axis.title()):
            fields.update((name, name + "Comfortable"))

    def check_fields(self, value):
        if isinstance(value, list):
            for item in value:
                self.check_fields(item)
        if isinstance(value, dict):
            self.assertFalse(value.keys() - self.fields)
            for key, item in value.items():
                if isinstance(item, str):
                    self.assertIn(key, ("room_type", "category_type", "subType", "type"))
                    self.assertRegex(item, r"^[a-zA-Z_]+$")
                elif isinstance(item, (dict, list)):
                    self.check_fields(item)

    @patch.dict(os.environ, KITCHEN_DATA_DIR="")
    def test_all_kitchens_and_stable_numbers(self):
        rows = catalog.samples()
        self.assertEqual(len(rows), 629)
        self.assertEqual(len({r["id"] for r in rows}), 629)
        self.assertEqual(len(list(catalog.DEFAULT_ROOT.rglob("InGeminiData*.json"))), 629)
        self.assertEqual(rows[0]["id"], "demo")
        kinds = set()
        for number, row in enumerate(rows, 1):
            with self.subTest(number=number):
                suffix = "_2d826471" if number in (7, 55) else ""
                self.assertEqual(row["name"], f"InGeminiData_{number:03d}{suffix}.json")
                raw = catalog.load_sample(row["id"])
                self.check_fields(raw)
                config, = raw["data"]["room_configs"]
                self.assertEqual(config["room_type"], "Kitchen")
                kinds.update(item["category_type"] for item in config["labels"])
                room = geometry.parse_room(raw)
                for key in ("area", "height", "width"):
                    self.assertEqual(room[key], row[key])
        self.assertEqual(len(kinds), 26)

    def test_all_non_kitchens_and_empty_cases_are_rejected(self):
        cases = json.loads((catalog.DEFAULT_ROOT / "negative-cases.json").read_bytes())
        self.assertEqual(len(cases), 219)
        self.assertEqual(cases.count({}), 3)
        for case in cases:
            if case:
                rooms = case["data"]["room_configs"]
                self.assertTrue(rooms)
                for room in rooms:
                    self.assertIn(room["room_type"], ("Bedroom", "Book", "Balcony", "Toilet", "LivingDiningRoom"))
                    self.assertEqual(room, {"room_type": room["room_type"], "room_data": {}})
            with self.assertRaises(ValueError):
                geometry.parse_room(case)
