import copy
from itertools import combinations, product
import json
import math
import unittest

from shapely.geometry import LineString, Point, Polygon

from geometry import parse_room
import services


def rect(x, z, w, d):
    return [[x, z], [x+w, z], [x+w, z+d], [x, z+d]]


def kitchen(**features):
    return parse_room({"ground_contour_points": rect(0, 0, 4000, 3000), **features})


def layout():
    return {
        "bands": [{"id": "A"}, {"id": "C"}], "shape": "双排型", "warnings": [],
        "items": [
            {"type": "sink", "band": "A", "normal": [0, -1], "polygon": rect(1600, 3000, 800, -600)},
            {"type": "cooktop", "band": "C", "normal": [0, 1], "polygon": rect(1500, 0, 900, 600)},
        ],
    }


def valid_choice(catalog):
    # Simulate an explicit choice of compatible IDs on the calling side.
    options = catalog["options"]
    for values in product(*(group + [None] for group in options.values())):
        selected = {key: value["id"] for key, value in zip(options, values) if value}
        if len(selected) == catalog["maxGroups"] and not any(
            code in value["conflicts"] for value in values if value for code in selected.values()
        ):
            return selected
    raise AssertionError("catalog cannot satisfy its advertised group count")


class TestServices(unittest.TestCase):
    def test_gas_pair_prefers_far_corners_while_flue_stays_near_hob(self):
        plan = layout()
        hob = Polygon(plan["items"][1]["polygon"])
        options = services.catalog(kitchen(), plan)["options"]
        gas = options["gas"]
        for option in gas:
            distances = [Polygon(part["polygon"]).distance(hob) for part in option["parts"]]
            self.assertEqual(option["cooktopGap"], round(min(distances)))
        self.assertTrue(gas[0]["corner"])
        self.assertEqual(gas[0]["cooktopGap"], max(c["cooktopGap"] for c in gas if c["corner"]))
        self.assertGreater(gas[0]["cooktopGap"], services.GAS_GAP_PREFERENCE)
        self.assertEqual(options["flue"][0]["nearCooktop"],
                         min(c["nearCooktop"] for c in options["flue"] if c["corner"]))

    def test_tight_gas_corner_keeps_pair_and_reports_actual_shortfall(self):
        # Only a narrow strip to the left of the hob is available.
        room = kitchen(obstacles=[rect(0, 400, 380, 2600), rect(1280, 0, 2720, 2400)],
                       walls=[{"holes": [{"type": "window", "line2d": [[0, 3000], [4000, 3000]]},
                                         {"type": "window", "line2d": [[4000, 2400], [4000, 3000]]}]}])
        plan = layout()
        plan["items"][1]["polygon"] = rect(380, 0, 900, 600)
        catalog = services.catalog(room, plan)
        gas = catalog["options"]["gas"]
        self.assertTrue(gas[0]["corner"])
        self.assertEqual(gas[0]["cooktopGap"], 230)
        self.assertTrue(all(c["cooktopGap"] < services.GAS_GAP_PREFERENCE for c in gas))
        self.assertEqual(catalog["maxGroups"], 1)
        result = services.apply(plan, catalog, {"gas": gas[0]["id"]})
        self.assertEqual(min(p["cooktopGap"] for p in result["services"]), 230)
        self.assertTrue(any("距灶台边缘约 230 mm" in w for w in result["warnings"]))

    def test_model_must_choose_and_ids_restore_exact_footprints(self):
        room, plan = kitchen(), layout()
        before = copy.deepcopy(plan)
        catalog = services.catalog(room, plan)
        self.assertEqual(catalog["maxGroups"], 3)
        self.assertEqual(catalog, services.catalog(room, plan))
        self.assertEqual(len(catalog["options"]["waste"]), 4)
        all_ids = {s["id"]: s for opts in catalog["options"].values() for s in opts}
        self.assertEqual(len(all_ids), sum(len(v) for v in catalog["options"].values()))
        for options in catalog["options"].values():
            self.assertLessEqual(len(options), 10)
            self.assertTrue(options[0]["corner"])
            for candidate in options:
                for blocked in candidate["conflicts"]:
                    self.assertIn(candidate["id"], all_ids[blocked]["conflicts"])
        chosen = valid_choice(catalog)
        result = services.apply(plan, catalog, chosen)
        self.assertEqual(result["serviceChoices"], chosen)
        self.assertEqual(plan, before)
        self.assertEqual(result["items"], plan["items"])
        self.assertEqual({s["type"] for s in result["services"]}, set(services.DEFAULTS))
        for left, right in combinations(result["services"], 2):
            self.assertLess(Polygon(left["polygon"]).intersection(Polygon(right["polygon"])).area, 1)
        for gas in catalog["options"]["gas"]:
            pipe, meter = gas["parts"]
            self.assertEqual((pipe["type"], meter["type"]), ("gasPipe", "gasMeter"))
            self.assertAlmostEqual(Polygon(pipe["polygon"]).distance(Polygon(meter["polygon"])), 0)
        json.dumps(result, allow_nan=False)

    def test_unknown_missing_conflicting_and_corrupt_choices_are_rejected(self):
        plan = layout()
        with self.assertRaisesRegex(ValueError, "水槽"):
            services.catalog(kitchen(), {"items": []})
        catalog = services.catalog(kitchen(), plan)
        ids = valid_choice(catalog)
        for bad in (None, {}, {"gas": ids["gas"]}, {**ids, "unknown": "F1"},
                    {**ids, "flue": "G1"}, {**ids, "gas": []}):
            with self.subTest(bad=bad), self.assertRaises(ValueError):
                services.apply(plan, catalog, bad)
        f = catalog["options"]["flue"][0]
        w = next(code for code in f["conflicts"] if code.startswith("W"))
        with self.assertRaisesRegex(ValueError, "重叠"):
            services.apply(plan, catalog, {**ids, "flue": f["id"], "waste": w})
        selected = next(s for s in catalog["options"]["flue"] if s["id"] == ids["flue"])
        selected["parts"][0]["polygon"] = rect(-100, -100, 300, 300)
        with self.assertRaisesRegex(ValueError, "超出"):
            services.apply(plan, catalog, ids)

    def test_rotated_room_preserves_routes_after_coordinate_rounding(self):
        c, s = math.cos(0.1), math.sin(0.1)

        def rotate(p):
            return [p[0]*c - p[1]*s, p[0]*s + p[1]*c]

        def move(p):
            x, z = rotate(p)
            return [x - 2829.112409817, z + 534.51892318]

        room = parse_room({"ground_contour_points": [move(p) for p in rect(0, 0, 4000, 3000)]})
        plan = layout()
        for item in plan["items"]:
            item["normal"] = rotate(item["normal"])
            item["polygon"] = [move(p) for p in item["polygon"]]
        catalog = json.loads(json.dumps(services.catalog(room, plan)))
        self.assertEqual(len(catalog["options"]["waste"]), 4)
        for slot in catalog["options"]["waste"]:
            restricted = {**catalog, "options": {**catalog["options"], "waste": [slot]}}
            result = services.apply(plan, catalog, valid_choice(restricted))
            waste = next(p for p in result["services"] if p["type"] == "waste")
            self.assertEqual(waste["route"][-1], waste["point"])

    def test_corner_routes_can_turn_but_cannot_cross_cabinets_doors_or_fridge(self):
        cabinet = rect(550, 2400, 650, 600)
        room = kitchen(applianceCabinets=[cabinet], walls=[{"holes": [
            {"type": "door", "line2d": [[400, 0], [1250, 0]]},
            {"type": "window", "line2d": [[0, 1600], [0, 3000]]},
        ]}])
        plan = layout()
        catalog = services.catalog(room, plan)
        waste = catalog["options"]["waste"]
        self.assertTrue(any(c["routeTurns"] > 0 for c in waste))
        self.assertTrue(any(c["wall"] not in ("上墙", "下墙") for c in catalog["options"]["gas"]))
        for c in waste:
            part = c["parts"][0]
            self.assertTrue(part["corner"])
            route = LineString(part["route"])
            self.assertEqual(list(route.coords)[0], (2000, 2700))
            self.assertEqual(list(route.coords)[-1], tuple(part["point"]))
            self.assertTrue(route.disjoint(Polygon(cabinet)))
            self.assertTrue(route.disjoint(Polygon(room["doors"][0]["sweep"])))
            self.assertTrue(any(Polygon(part["polygon"]).covers(Point(p)) for p in room["outline"]))
        for slots in catalog["options"].values():
            for slot in slots:
                for part in slot["parts"]:
                    footprint = Polygon(part["polygon"])
                    self.assertTrue(footprint.disjoint(LineString(room["windows"][0]["line"])))
                    for obs in room["obstacles"] + [it["polygon"] for it in plan["items"]]:
                        self.assertLess(footprint.intersection(Polygon(obs)).area, 1)
        plan["items"].append({"type": "fridge", "polygon": rect(2750, 2400, 600, 600)})
        blocked = services.catalog(room, plan)
        self.assertEqual(blocked["options"]["waste"], [])
        result = services.apply(plan, blocked, valid_choice(blocked))
        self.assertTrue(any("废水立管" in warning for warning in result["warnings"]))

    def test_far_corner_remains_selectable_and_blocking_both_sides_leaves_no_route(self):
        plan = layout()
        plan["items"][0]["polygon"] = rect(600, 3000, 800, -600)
        catalog = services.catalog(kitchen(), plan)
        options = catalog["options"]["waste"]
        self.assertTrue(any(c["location"] == "左上角" for c in options))
        far = next(c for c in options if c["location"] == "右上角")
        restricted = {**catalog, "options": {**catalog["options"], "waste": [far]}}
        result = services.apply(plan, catalog, valid_choice(restricted))
        waste = next(p for p in result["services"] if p["type"] == "waste")
        self.assertEqual(waste["location"], "右上角")
        self.assertGreater(LineString(waste["route"]).length, 2800)
        blocked = kitchen(applianceCabinets=[rect(250, 2400, 350, 600), rect(1450, 2400, 600, 600)])
        self.assertEqual(services.catalog(blocked, plan)["options"]["waste"], [])

    def test_cooktop_blocks_direct_route_but_allows_other_direction(self):
        plan = layout()
        hob = rect(500, 3000, 900, -600)
        plan["items"][1].update(band="A", normal=[0, -1], polygon=hob)
        slots = services.catalog(kitchen(), plan)["options"]["waste"]
        routes = {s["location"]: LineString(s["parts"][0]["route"]) for s in slots}
        self.assertTrue(all(path.disjoint(Polygon(hob)) for path in routes.values()))
        self.assertGreater(routes["左上角"].bounds[2], 3800)
        self.assertLess(routes["左上角"].bounds[1], 200)
        self.assertGreater(routes["右上角"].bounds[1], 2400)

    def test_cooktop_and_dishwasher_block_both_directions_even_for_fixed_waste(self):
        plan = layout()
        plan["items"][1].update(band="A", normal=[0, -1], polygon=rect(500, 3000, 900, -600))
        plan["items"].append({"type": "dishwasher", "polygon": rect(2600, 2400, 600, 600)})
        self.assertEqual(services.catalog(kitchen(), plan)["options"]["waste"], [])
        room = kitchen(utilities=[{"type": "waste", "point": [100, 2900]}])
        catalog = services.catalog(room, plan)
        result = services.apply(plan, catalog, valid_choice(catalog))
        pipe = next(p for p in result["services"] if p["type"] == "waste")
        self.assertTrue(pipe["fixed"])
        self.assertEqual(pipe["point"], [100, 2900])
        self.assertFalse(pipe.get("route"))
        self.assertTrue(any("废水立管" in w and "路径" in w for w in result["warnings"]))

    def test_every_instance_of_same_appliance_blocks_the_route_corridor(self):
        plan = layout()
        # The left appliance overlaps the pipe corridor, but misses its centreline.
        for x, z in [(500, 2250), (2600, 2400)]:
            plan["items"].append({"type": "oven", "polygon": rect(x, z, 600, 600)})
        self.assertEqual(services.catalog(kitchen(), plan)["options"]["waste"], [])
        plan["items"].pop()
        self.assertTrue(services.catalog(kitchen(), plan)["options"]["waste"])

    def test_fixed_points_and_polygon_preserved_only_missing_partner_generated(self):
        room = kitchen(utilities=[
            {"type": "gasPipe", "point": [50, 50]},
            {"type": "waste", "polygon": rect(0, 2800, 200, 200)},
        ])
        plan = layout()
        catalog = services.catalog(room, plan)
        self.assertEqual(catalog["options"]["waste"], [])
        self.assertLessEqual(catalog["options"]["gas"][0]["partnerGap"], 1)
        for candidate in catalog["options"]["gas"]:
            self.assertEqual([s["type"] for s in candidate["parts"]], ["gasMeter"])
        placed = services.apply(plan, catalog, valid_choice(catalog))["services"]
        fixed = {part["type"]: part for part in placed if part["fixed"]}
        self.assertEqual(fixed["gasPipe"]["point"], [50, 50])
        self.assertEqual(fixed["gasPipe"]["polygon"], [])
        self.assertEqual(fixed["waste"]["polygon"], rect(0, 2800, 200, 200))
        self.assertEqual(fixed["waste"]["route"][-1], [100, 2900])

    def test_fixed_waste_outside_corner_and_blocked_remains_in_place(self):
        room = kitchen(utilities=[{"type": "waste", "point": [2000, 100]}],
                       applianceCabinets=[rect(500, 2400, 600, 600), rect(2600, 2400, 600, 600)])
        room["unlocatedApplianceCabinet"] = True
        plan = layout()
        catalog = services.catalog(room, plan)
        result = services.apply(plan, catalog, valid_choice(catalog))
        waste = next(p for p in result["services"] if p["type"] == "waste")
        self.assertTrue(waste["fixed"])
        self.assertEqual(waste["point"], [2000, 100])
        self.assertFalse(waste.get("route"))
        for msg in ("不在墙角", "未找到", "电器柜尚无坐标"):
            self.assertTrue(any(msg in w for w in result["warnings"]))
        self.assertFalse(any("蓝色路径" in w for w in result["warnings"]))

    def test_partial_when_groups_compete_for_one_small_space(self):
        room = kitchen(obstacles=[rect(0, 0, 3640, 3000), rect(3640, 0, 360, 2640)])
        plan = layout()
        catalog = services.catalog(room, plan)
        self.assertEqual(catalog["maxGroups"], 1)
        result = services.apply(plan, catalog, valid_choice(catalog))
        self.assertTrue(any("冲突" in w for w in result["warnings"]))
        self.assertTrue(any("废水立管" in w for w in result["warnings"]))

    def test_all_fixed_accepts_only_empty_decision(self):
        room = kitchen(utilities=[{"type": kind, "point": p} for kind, p in (
            ("flue", [150, 150]), ("gasPipe", [3950, 50]), ("gasMeter", [3750, 75]), ("waste", [100, 2900]),
        )])
        plan = layout()
        catalog = services.catalog(room, plan)
        self.assertEqual(catalog["maxGroups"], 0)
        result = services.apply(plan, catalog, {})
        self.assertEqual(len(result["services"]), 4)
        self.assertTrue(all(p["fixed"] for p in result["services"]))
        with self.assertRaises(ValueError):
            services.apply(plan, catalog, {"gas": "G1"})


if __name__ == "__main__":
    unittest.main()
