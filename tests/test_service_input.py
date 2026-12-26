import json
import unittest

from shapely.geometry import Polygon

from geometry import parse_room


def read_room(labels=(), **floor):
    return parse_room({
        "labels": list(labels),
        "room_data": {
            "ground_contour_points": [[0, 0], [4000, 0], [4000, 3000], [0, 3000]],
            **floor,
        },
    })


class ServiceInputTests(unittest.TestCase):
    def test_reservations_and_tag_dimensions_do_not_imply_locations(self):
        room = read_room()
        self.assertEqual(room["serviceSizes"], {
            "flue": {"width": 300, "depth": 300, "height": 2800},
            "gasPipe": {"width": 100, "depth": 100, "height": 1400},
            "gasMeter": {"width": 250, "depth": 150, "height": 220},
            "waste": {"width": 200, "depth": 200, "height": 2800},
        })
        room = read_room([
            {"category_type": "gas_riser", "baseData": {"wide": 300, "depth": 168, "height": 222}},
            {"category_type": "gas_riser_tube", "baseData": {"wide": 20, "depth": 20}},
            {"category_type": "flue_riser_tube", "baseData": {"wide": 400, "depth": 250}},
            {"category_type": "waste_pipe", "baseData": {"wide": 0, "depth": 110}},
            {"category_type": "masonry_pipe"},
        ])
        sizes = room["serviceSizes"]
        self.assertEqual(sizes["gasMeter"], {"width": 300, "depth": 168, "height": 222})
        self.assertEqual(sizes["gasPipe"]["width"], 100)
        self.assertEqual(sizes["flue"], {"width": 400, "depth": 300, "height": 2800})
        self.assertEqual(sizes["waste"]["width"], 200)
        self.assertEqual(room["fixedServices"], [])
        self.assertEqual(room["utilities"], [])
        self.assertEqual(room["serviceLabels"], sorted(["下水管", "燃气表", "燃气立管", "烟道", "包管"]))

    def test_original_pipes_measured_utility_and_labeled_obstacle(self):
        polygon = [[3600, 0], [4000, 0], [4000, 300], [3600, 300]]
        room = read_room(
            [{"category_type": "gas_riser", "baseData": {"position": {"x": 0, "y": 300, "z": 1200}}}],
            pipes=[{"type": "gas_pipe", "center": {"x": 100, "y": 150}, "radius": 10}],
            utilities=[{"name": "排水立管", "point": [2000, 110]}],
            obstacles=[{"type": "exhaust_pipe", "polygon": polygon}],
        )
        fixed = {item["type"]: item for item in room["fixedServices"]}
        self.assertEqual(fixed["gasMeter"]["point"], [0, 1200])
        self.assertNotIn("polygon", fixed["gasMeter"])
        self.assertEqual(fixed["waste"]["point"], [2000, 110])
        self.assertEqual(fixed["gasPipe"]["point"], [100, 150])
        self.assertEqual(Polygon(fixed["gasPipe"]["polygon"]).area, 400)
        self.assertEqual(fixed["flue"]["polygon"], polygon)
        self.assertEqual(fixed["flue"]["point"], [3800, 150])
        self.assertEqual(len(room["obstacles"]), 2)
        self.assertEqual(len(room["utilities"]), 4)
        json.dumps(room, allow_nan=False)

    def test_empty_locations_and_radii_never_create_origin_points(self):
        room = read_room(
            [{"category_type": "appliance_cabinet", "point": {}, "baseData": {"wide": 600, "depth": 600}},
             {"category_type": "flue_riser_tube", "position": []}],
            pipes=[{"type": "gas_meter", "radius": 30}, {"type": "gas_pipe", "center": {"x": 0}}],
            utilities=[{"type": "waste", "point": None}],
            obstacles=[{"type": "appliance_cabinet", "polygon": []}],
        )
        self.assertTrue(room["unlocatedApplianceCabinet"])
        for key in ("obstacles", "applianceCabinets", "fixedServices", "utilities"):
            self.assertEqual(room[key], [])

    def test_oxi_exported_geometry_and_dimensions(self):
        polygon = [[1200, 0], [1500, 0], [1500, 168], [1200, 168]]
        room = read_room(utilities=[{
            "type": "gas_meter", "bbox_width": 300, "bbox_depth": 168, "bbox_height": 230,
            "poly": [{"x": x, "y": 0, "z": z} for x, z in polygon],
        }])
        self.assertEqual(room["serviceSizes"]["gasMeter"], {"width": 300, "depth": 168, "height": 230})
        self.assertEqual(room["fixedServices"][0]["polygon"], polygon)

    def test_separate_label_and_cabinet_position(self):
        room = read_room(
            [{"category_type": "appliance_cabinet", "baseData": {"wide": 700, "depth": 600}}],
            applianceCabinets=[{"position": [1000, 300]}],
        )
        self.assertFalse(room["unlocatedApplianceCabinet"])
        self.assertEqual(Polygon(room["applianceCabinets"][0]).bounds, (650, 0, 1350, 600))

    def test_only_positioned_appliances_reserve_their_footprint(self):
        box = [[0, 0], [600, 0], [600, 600], [0, 600]]
        for category in ("dishwasher_cabinet", "dishwasher_low_cabinet", "cooktop_cabinet", "refrigerator"):
            with self.subTest(category=category):
                label = {"category_type": category, "baseData": {"wide": 600, "depth": 600}}
                self.assertFalse(read_room([label])["obstacles"])
                room = read_room([{**label, "position": [300, 300]}])
                self.assertTrue(Polygon(room["obstacles"][0]).equals(Polygon(box)))
                self.assertFalse(room["utilities"])
        room = read_room(
            room_items=[{"type": "oven", "poly": [{"x": x, "z": z} for x, z in box]},
                        {"type": "countertop", "poly": box}, {"type": "sink_cabinet", "poly": box}],
            appliances=[{"type": "sink", "polygon": box}, {"type": "dishwasher", "center": [1700, 300],
                         "bbox_width": 600, "bbox_depth": 600}],
        )
        self.assertCountEqual([Polygon(p).bounds for p in room["obstacles"]],
                              [(0, 0, 600, 600), (1400, 0, 2000, 600)])

    def test_cabinet_footprints_support_labels_obstacles_and_raw_polygons(self):
        box = [[0, 0], [600, 0], [600, 600], [0, 600]]
        other = [[0, 1100], [600, 1100], [600, 1600], [0, 1600]]
        room = read_room(
            [{"category_type": "appliance_cabinet", "position": [3700, 0, 2600],
              "front_normal": {"x": -1, "z": 0}, "baseData": {"wide": 800, "depth": 600}}],
            obstacles=[{"name": "电器柜", "polygon": other}],
            applianceCabinets=[box],
        )
        self.assertFalse(room["unlocatedApplianceCabinet"])
        self.assertEqual(len(room["applianceCabinets"]), 3)
        self.assertIn(box, room["applianceCabinets"])
        self.assertIn(other, room["applianceCabinets"])
        self.assertEqual(Polygon(room["applianceCabinets"][0]).bounds, (3400, 2200, 4000, 3000))
        self.assertEqual(room["obstacles"], room["applianceCabinets"])
        self.assertEqual(room["fixedServices"], [])
        for run in room["bands"]:
            for blocker in room["applianceCabinets"]:
                self.assertEqual(Polygon(run["polygon"]).intersection(Polygon(blocker)).area, 0)
