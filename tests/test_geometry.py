import json
import math
import unittest

from shapely.geometry import Polygon

from geometry import floor_dimensions, kitchen_rooms, parse_room


def config(points=((0, 0), (4000, 0), (4000, 3000), (0, 3000))):
    return {
        "roomType": "Kitchen",
        "room_data": {
            "area": 13.99,  # The gross area should not override the contour.
            "ground_contour_points": [{"point": {"x": x, "y": 0, "z": z}} for x, z in points],
            "walls": [
                {"holes": [{"type": "main_door", "subType": "Decoration_door",
                            "line2d": [{"x": 900, "z": 0}, {"x": 0, "z": 0}]}]},
                {"holes": [{"type": "window", "line2d": [[2500, 3000], [1000, 3000]],
                            "groundHeight": 975, "height": 1190}]},
            ],
        },
        "labels": [
            {"category_type": "refrigerator", "baseData": {"wide": 900, "depth": 600, "minWide": 700}},
            {"category_type": "flue_riser_tube", "baseData": {"wide": 400, "depth": 300}},
        ],
    }


class TestGeometry(unittest.TestCase):
    def check_bands(self, room):
        json.dumps(room, allow_nan=False)
        outline = Polygon(room["outline"])
        for band in room["bands"]:
            shape = Polygon(band["polygon"])
            self.assertAlmostEqual(shape.difference(outline).area, 0, places=4)
            self.assertAlmostEqual(math.hypot(*band["normal"]), 1)
            self.assertAlmostEqual(math.dist(band["start"], band["end"]), band["length"], places=5)
            self.assertGreaterEqual(band["length"], 500)
            self.assertEqual(band["depth"], 600)
            for obstacle in room["obstacles"]:
                self.assertAlmostEqual(shape.intersection(Polygon(obstacle)).area, 0, places=4)

    def test_nested_kitchens(self):
        raw = {"data": {"room_configs": [
            {"room_type": "bathroom", "room_data": {}}, config(),
            {"room_type": "厨房", "room_data": {"ground_contour_points": [[0, 0], [1200, 0], [0, 1800]]}},
        ]}}
        self.assertEqual(len(kitchen_rooms(raw)), 2)
        first = parse_room(raw)
        self.assertEqual(first["roomCount"], 2)
        self.assertEqual(first["area"], 12)
        self.assertEqual(floor_dimensions(kitchen_rooms(raw)[0]), {"width": 4000, "height": 3000, "area": 12})
        self.assertEqual(first["preferences"]["fridge"], {"width": 900, "depth": 600, "minWidth": 700})
        self.assertEqual(first["utilities"], [])
        self.assertEqual(first["serviceLabels"], ["烟道"])
        self.assertEqual(parse_room(raw["data"], 1)["area"], 1.08)
        self.assertEqual(parse_room(raw["data"], 1)["roomIndex"], 1)
        for invalid in (2, -1, True, 0.5):
            with self.assertRaises(ValueError):
                parse_room(raw, invalid)

    def test_door_clearance_and_window_offsets_independent_of_winding(self):
        floor = config()["room_data"]
        room = parse_room(floor)
        self.check_bands(room)
        bands = room["bands"]
        self.assertEqual([b["id"] + b["side"] for b in bands], ["A上", "B右", "C下", "D左"])
        self.assertEqual([b["length"] for b in bands], [4000, 3000, 3100, 2200])
        self.assertEqual(bands[0]["windowRanges"], [[1000, 2500]])
        self.assertEqual(bands[3]["end"], [0, 800])
        floor["ground_contour_points"].reverse()
        floor["walls"][0]["holes"][0]["line2d"].reverse()
        self.assertEqual(parse_room(floor)["bands"], bands)

    def test_interior_obstructions_split_entire_depth(self):
        floor = config()["room_data"]
        floor["utilities"] = [{"name": "烟道", "polygon": [[1400, 2900], [1600, 2900], [1600, 2600], [1400, 2600]]}]
        room = parse_room(floor)
        self.check_bands(room)
        self.assertEqual(room["utilities"], [{"name": "烟道", "point": [1500, 2750]}])
        runs = [b for b in room["bands"] if b["side"] == "上"]
        self.assertEqual([b["length"] for b in runs], [1400, 2400])
        self.assertEqual([b["windowRanges"] for b in runs], [[[1000, 1400]], [[0, 900]]])

    def test_recess_and_angled_edges(self):
        room = parse_room({"ground_contour_points": [
            [-50, -100], [3000, -100], [3000, 2700], [1200, 3000], [1200, 900], [-50, 900],
        ]})
        self.assertTrue(room["bands"])
        self.check_bands(room)

    def test_bad_inputs(self):
        for invalid in (
            None, {"data": []}, {"room_configs": [{"room_type": "客厅", "room_data": {}}]},
            {"ground_contour_points": [[0, 0], [1000, 1000], [0, 1000], [1000, 0]]},
            {"ground_contour_points": [[0, 0], [math.nan, 0], [0, 1]]},
        ):
            with self.assertRaises(ValueError):
                parse_room(invalid)


if __name__ == "__main__":
    unittest.main()
