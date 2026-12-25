import copy
import json
import unittest
from pathlib import Path

from shapely.geometry import Polygon

from geometry import parse_room
from planner import dimensions, fridge_policy, is_small_kitchen, local_items, make_plan, options, preview


def rectangle(width=4000, height=3000, **extras):
    return parse_room({"ground_contour_points": [[0, 0], [width, 0], [width, height], [0, height]], **extras})


def select(*ids):
    return [{"id": key} for key in ids]


class TestPlanner(unittest.TestCase):
    def setUp(self):
        source = Path(__file__).resolve().parents[1] / "sample" / "kitchen.json"
        self.sample = parse_room(json.loads(source.read_text("utf-8")))

    def test_preview_and_placement_round_trip(self):
        room = copy.deepcopy(self.sample)
        plan = preview(room)
        self.assertEqual(plan["items"], [])
        self.assertEqual(plan["shape"], "U 型")
        self.assertTrue(any(b["id"] == "A" for b in plan["bands"]))
        self.assertEqual(dimensions(room)["fridge"], {"width": 900, "depth": 600, "minWidth": 700})
        choices = options(room, plan["bands"])
        self.assertGreaterEqual(len(choices), 2)
        self.assertEqual(len(choices), len(set(json.dumps(o) for o in choices)))
        self.assertEqual(choices[0]["sink"]["band"], "A")
        self.assertAlmostEqual(choices[0]["sink"]["offset"], 1038.15, places=1)
        self.assertEqual(local_items(room, plan["bands"]), make_plan(room, plan["bands"], choices[0]))
        for choice in choices:
            placement = make_plan(room, plan["bands"], choice)
            json.dumps(placement, allow_nan=False)
            for item in placement["items"]:
                footprint = Polygon(item["polygon"])
                self.assertTrue(Polygon(room["outline"]).covers(footprint))
                for obstacle in room["obstacles"]:
                    self.assertLess(footprint.intersection(Polygon(obstacle)).area, 1)
        self.assertEqual(room, self.sample)

    def test_cut_from_original_start_and_non_grid_offset(self):
        room = rectangle()
        selection = [{"id": "A", "start": 500, "end": 3810}]
        placement = {"fridge": {"band": "A", "offset": 512},
                     "sink": {"band": "A", "offset": 1353.5},
                     "cooktop": {"band": "A", "offset": 2987}}
        plan = make_plan(room, selection, placement)
        self.assertEqual(plan["bands"][0]["length"], 3310)
        self.assertEqual(plan["items"][1]["polygon"][0], [1353.5, 3000])
        placement["fridge"]["offset"] = 0
        with self.assertRaisesRegex(ValueError, "冰箱"):
            make_plan(room, selection, placement)

    def test_reject_invalid_selections(self):
        for bad in ([], None, [{}], [{"id": "X"}], select("A", "A"), [{"id": "A", "start": -1}],
                    [{"id": "A", "end": 50000}], [{"id": "A", "end": 499}],
                    [{"id": "A", "start": float("nan")}], [{"id": "A", "end": True}]):
            with self.subTest(bad=bad), self.assertRaises(ValueError):
                make_plan(self.sample, bad)
        with self.assertRaises(ValueError):
            preview(rectangle(400, 400))

    def test_opposing_bands_and_actual_fridge_depth(self):
        with self.assertRaisesRegex(ValueError, "通道"):
            make_plan(rectangle(4000, 1990), select("A", "C"))
        room = rectangle(4000, 2000)
        self.assertEqual(make_plan(room, select("A", "C"))["shape"], "双排型")
        room["preferences"]["fridge"] = {"width": 800, "depth": 700}
        self.assertFalse(options(room, select("A", "C")))
        self.assertTrue(options(room, [{"id": "A"}, {"id": "C", "start": 1400}]))

    def test_appliance_collision_and_spacing(self):
        room = rectangle()
        original = {"fridge": {"band": "A", "offset": 0},
                    "sink": {"band": "A", "offset": 1000},
                    "cooktop": {"band": "A", "offset": 2400}}
        make_plan(room, select("A"), original)
        for replacement in ({"band": "A", "offset": 1880}, {"band": "A", "offset": 1540},
                            {"band": "D", "offset": 0}, {"band": "A", "offset": 2000, "width": 5},
                            {"band": "A", "offset": float("inf")}):
            with self.subTest(replacement=replacement), self.assertRaises(ValueError):
                make_plan(room, select("A"), {**original, "cooktop": replacement})
        with self.assertRaises(ValueError):
            make_plan(room, select("A"), {"fridge": original["fridge"]})

    def test_windows_and_corner_exclusion(self):
        selection = select("A", "B")
        self.assertEqual(make_plan(self.sample, selection)["shape"], "L 型")
        good = {"fridge": {"band": "B", "offset": 3164},
                "sink": {"band": "A", "offset": 1050},
                "cooktop": {"band": "B", "offset": 1500}}
        make_plan(self.sample, selection, good)
        for replacement in ({"band": "B", "offset": 150}, {"band": "A", "offset": 1200}):
            with self.subTest(replacement=replacement), self.assertRaisesRegex(ValueError, "冰箱"):
                make_plan(self.sample, selection, {**good, "fridge": replacement})

    def test_compact_and_no_solution(self):
        small = local_items(rectangle(2070), select("A"))
        self.assertEqual(len(small["items"]), 3)
        self.assertTrue(any("紧凑" in text for text in small["warnings"]))
        tiny = rectangle(1500)
        self.assertEqual(options(tiny, select("A"), fridge_mode="required"), [])
        with self.assertRaisesRegex(ValueError, "未找到"):
            local_items(tiny, select("A"), fridge_mode="required")
        self.assertEqual(len(local_items(tiny, select("A"))["items"]), 2)
        self.assertEqual(make_plan(tiny, select("A"))["warnings"], [])
        self.assertTrue(make_plan(tiny, select("A"), fridge_mode="required")["warnings"])
        self.assertEqual(options(rectangle(1200), select("A")), [])

    def test_exact_floor_area_and_fridge_modes(self):
        small = rectangle(2499.9, 2000)
        limit = rectangle(2500, 2000)
        self.assertEqual(small["area"], limit["area"])
        self.assertTrue(is_small_kitchen(small))
        self.assertFalse(is_small_kitchen(limit))
        self.assertEqual(fridge_policy(small), "optional")
        self.assertEqual(fridge_policy(small, "omit"), "omit")
        self.assertEqual(fridge_policy(small, "required"), "required")
        self.assertEqual(fridge_policy(limit), "required")
        for fn in (options, make_plan, local_items):
            with self.assertRaisesRegex(ValueError, "小于 5"):
                fn(limit, select("A"), fridge_mode="omit")
            with self.assertRaisesRegex(ValueError, "模式"):
                fn(small, select("A"), fridge_mode="invalid")

    def test_optional_choices_preserve_geometry_and_required_equipment(self):
        room = rectangle(3100, 1550)
        bands = select("A")
        auto = options(room, bands)
        self.assertEqual({len(o) for o in auto}, {2, 3})
        self.assertEqual(len(auto[0]), 3)
        self.assertEqual(make_plan(room, bands, auto[0]), local_items(room, bands))
        for mode, length in (("omit", 2), ("required", 3)):
            choices = options(room, bands, fridge_mode=mode)
            self.assertEqual({len(c) for c in choices}, {length})
            for c in choices:
                self.assertEqual(len(make_plan(room, bands, c, fridge_mode=mode)["items"]), length)
        pair = next(o for o in auto if "fridge" not in o)
        with self.assertRaisesRegex(ValueError, "冰箱"):
            make_plan(room, bands, pair, fridge_mode="required")
        with self.assertRaisesRegex(ValueError, "冰箱"):
            make_plan(room, bands, auto[0], fridge_mode="omit")
        with self.assertRaisesRegex(ValueError, "冰箱"):
            make_plan(self.sample, bands, pair)
        for invalid in ({}, {"sink": pair["sink"]}, {"cooktop": pair["cooktop"]},
                        {**pair, "fridge": None}, {**pair, "extra": {}},
                        {**pair, "sink": pair["cooktop"]}):
            with self.assertRaises(ValueError):
                make_plan(room, bands, invalid)

    def test_2d826471_prefers_standard_size_sink_and_cooktop(self):
        # Local coordinates reproduce this 3.30 m² sample without requiring the original dataset.
        room = rectangle(1698, 1945, walls=[{"holes": [
            {"type": "main_door", "line2d": [[1698, 1166.26], [1698, 575.94]]},
            {"type": "window", "line2d": [[0, 1945], [977.42, 1945]]},
        ]}])
        room["preferences"] = self.sample["preferences"]
        plan = preview(room)
        self.assertEqual([b["id"] for b in plan["bands"]], ["A", "E"])
        self.assertEqual(plan["warnings"], [])
        choices = options(room, plan["bands"])
        self.assertEqual({len(o) for o in choices}, {2, 3})
        self.assertEqual(choices[0], {
            "sink": {"band": "A", "offset": 600, "width": 800},
            "cooktop": {"band": "E", "offset": 1045, "width": 900},
        })
        auto = local_items(room, plan["bands"])
        self.assertEqual(auto, make_plan(room, plan["bands"], choices[0]))
        self.assertEqual(auto["warnings"], [])
        required = local_items(room, plan["bands"], fridge_mode="required")
        self.assertEqual(len(required["items"]), 3)
        self.assertTrue(any("紧凑" in text for text in required["warnings"]))

    def test_omit_when_standard_triple_has_poor_spacing(self):
        room = rectangle(2600, 1550)
        three = local_items(room, select("A"), fridge_mode="required")
        self.assertTrue(all(item["width"] == 800 for item in three["items"]))
        self.assertTrue(three["warnings"])
        auto = local_items(room, select("A"))
        self.assertEqual(len(auto["items"]), 2)
        self.assertEqual(auto["warnings"], [])

    def test_fixed_obstacle_in_front_of_cabinets(self):
        room = rectangle(obstacles=[[[900, 2200], [1300, 2200], [1300, 2050], [900, 2050]]])
        plan = local_items(room, select("A"))
        for item in plan["items"]:
            self.assertTrue(item["offset"] >= 1300 or item["offset"] + item["width"] <= 900)


if __name__ == "__main__":
    unittest.main()
