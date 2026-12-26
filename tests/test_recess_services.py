"""Exterior service pockets in the original kitchen contour, in millimetres."""
from itertools import product
import json
from pathlib import Path
import unittest

from shapely.geometry import LineString, Point, Polygon, box

from geometry import parse_room
import agent
import planner
import services


def scene(width=400, depth=400, *, double=True, reverse=False, fixed=()):
    # Top wall runs from the left pocket to the optional right pocket.
    outline = [[0, 0], [4800, 0]]
    outline += [[4800, 2800], [4400, 2800], [4400, 3200]] if double else [[4800, 3200]]
    outline += [[width, 3200], [width, 3200-depth], [0, 3200-depth]]
    room = parse_room({
        "room_data": {"ground_contour_points": outline[::-1] if reverse else outline,
                      "utilities": list(fixed)},
        "labels": [{"category_type": "flue_riser_tube", "baseData": {"wide": 400, "depth": 400}}],
    })
    top = next(b["id"] for b in room["bands"] if b["side"] == "上" and b["length"] > 3000)
    bottom = next(b["id"] for b in room["bands"] if b["side"] == "下")
    plan = planner.make_plan(room, [{"id": top}, {"id": bottom}], {
        "sink": {"band": top, "offset": 2000-width},
        "cooktop": {"band": bottom, "offset": 1500},
        "fridge": {"band": bottom, "offset": 3200},
    })
    return room, plan


def choose(catalog):
    options = catalog["options"]
    for slots in product(*(values + [None] for values in options.values())):
        selected = {key: slot["id"] for key, slot in zip(options, slots) if slot}
        if len(selected) != catalog["maxGroups"]:
            continue
        if not any(code in slot["conflicts"] for slot in slots if slot for code in selected.values()):
            return selected
    raise AssertionError("No compatible selection for the advertised group count")


class RecessServiceTests(unittest.TestCase):
    def check_recess(self, slot, floor):
        self.assertEqual(slot["zone"], "recess")
        self.assertRegex(slot["recessId"], r"^R[1-9]\d*$")
        part, = slot["parts"]
        for field in ("zone", "recessId", "recessPolygon"):
            self.assertEqual(part[field], slot[field])
        pocket = Polygon(part["recessPolygon"])
        body = Polygon(part["polygon"])
        self.assertTrue(pocket.buffer(0.005).covers(body))
        self.assertLess(pocket.intersection(floor).area, 1)
        if part["type"] == "flue":
            self.assertLess(pocket.centroid.distance(body.centroid), 0.005)
            self.assertLess(body.centroid.distance(Point(part["point"])), 0.005)
        return body

    def test_real_cases_have_one_centered_flue_and_keep_interior_product_size(self):
        for number in (570, 620):
            with self.subTest(number=number):
                path = Path(__file__).resolve().parents[1] / "data" / "all1" / f"InGeminiData_{number}.json"
                room = parse_room(json.loads(path.read_bytes()))
                plan = planner.local_items(room, planner.preview(room)["bands"])
                catalog = services.catalog(room, plan)
                flue, = catalog["options"]["flue"]
                body = self.check_recess(flue, Polygon(room["outline"]))
                self.assertAlmostEqual(body.area, 300*300, delta=1)
                self.assertEqual(room["serviceSizes"]["flue"]["width"], 400)
                self.assertEqual(room["serviceSizes"]["flue"]["depth"], 400)
                self.assertFalse(any(s["zone"] == "recess" for s in catalog["options"]["waste"]))
                result = services.apply(plan, catalog, choose(catalog))
                placed = next(p for p in result["services"] if p["type"] == "flue")
                self.assertEqual(placed["polygon"], flue["parts"][0]["polygon"])

    def test_strict_short_edge_limits_and_independent_dimension_caps(self):
        for width, depth in [(250, 400), (400, 250), (600, 400), (400, 600)]:
            with self.subTest(width=width, depth=depth):
                room, plan = scene(width, depth, double=False)
                slots = services.catalog(room, plan)["options"]["flue"]
                self.assertTrue(slots)
                for slot in slots:
                    self.assertNotEqual(slot["zone"], "recess")
                    self.assertAlmostEqual(Polygon(slot["parts"][0]["polygon"]).area, 400*400, delta=1)
        for width, depth in [(251, 599), (599, 251)]:
            with self.subTest(width=width, depth=depth):
                room, plan = scene(width, depth, double=False)
                catalog = services.catalog(room, plan)
                slot, = catalog["options"]["flue"]
                body = self.check_recess(slot, Polygon(room["outline"]))
                self.assertTrue(Polygon(slot["recessPolygon"]).equals(box(0, 3200-depth, width, 3200)))
                left, bottom, right, top = body.bounds
                self.assertAlmostEqual(right-left, min(width, 300))
                self.assertAlmostEqual(top-bottom, min(depth, 300))
                services.apply(plan, catalog, choose(catalog))

    def test_two_pockets_are_exclusive_and_waste_stays_on_the_wall(self):
        for reverse in (False, True):
            with self.subTest(reverse=reverse):
                room, plan = scene(reverse=reverse)
                floor = Polygon(room["outline"])
                catalog = services.catalog(room, plan)
                self.assertEqual(catalog["maxGroups"], 3)
                slots = catalog["options"]
                for group in ("flue", "waste"):
                    self.assertTrue(slots[group])
                    for slot in slots[group]:
                        self.check_recess(slot, floor)
                for f, w in product(slots["flue"], slots["waste"]):
                    if f["recessId"] == w["recessId"]:
                        self.assertIn(w["id"], f["conflicts"])
                        self.assertIn(f["id"], w["conflicts"])
                result = services.apply(plan, catalog, choose(catalog))
                parts = {s["type"]: s for s in result["services"]}
                waste = parts["waste"]
                self.assertNotEqual(parts["flue"]["recessId"], waste["recessId"])
                for pocket in (box(0, 2800, 400, 3200), box(4400, 2800, 4800, 3200)):
                    self.assertTrue(any(pocket.equals(Polygon(parts[k]["recessPolygon"]))
                                        for k in ("flue", "waste")))
                route = LineString(waste["route"])
                self.assertEqual(route.coords[0], (2400, 2900))
                self.assertEqual(route.coords[-1], tuple(waste["point"]))
                self.assertTrue(floor.union(Polygon(waste["recessPolygon"])).buffer(0.005).covers(route))
                self.assertTrue(floor.boundary.buffer(300.01).covers(route))

    def test_two_concave_vertices_of_one_pocket_count_once(self):
        for n in (555, 605):
            with self.subTest(number=n):
                path = Path(__file__).resolve().parents[1] / "data" / "all1" / f"InGeminiData_{n}.json"
                room = parse_room(json.loads(path.read_bytes()))
                plan = planner.local_items(room, planner.preview(room)["bands"])
                options = services.catalog(room, plan)["options"]
                flue, = options["flue"]
                self.check_recess(flue, Polygon(room["outline"]))
                self.assertTrue(options["waste"])
                self.assertFalse(any(s["zone"] == "recess" for s in options["waste"]))

    def test_model_sees_distinct_pockets_and_sizes_without_absolute_geometry(self):
        room, plan = scene()
        context = agent._service_context(room, services.catalog(room, plan))
        self.assertEqual(context["zoneGoal"]["recess"], 2)
        for group, width in (("flue", 300), ("waste", 200)):
            options = context["options"][group]
            self.assertEqual({s["recessId"] for s in options}, {"R1", "R2"})
            for slot in options:
                self.assertEqual(slot["footprint"], [width, width])
                self.assertNotIn("parts", slot)
                self.assertNotIn("recessPolygon", slot)

    def test_outside_geometry_and_last_drain_segment_are_revalidated(self):
        room, plan = scene()
        for group, key in (("flue", "polygon"), ("waste", "route")):
            with self.subTest(group=group):
                catalog = services.catalog(room, plan)
                ids = choose(catalog)
                slot = next(s for s in catalog["options"][group] if s["id"] == ids[group])
                slot["parts"][0][key][-1] = [-1000, -1000]
                with self.assertRaisesRegex(ValueError, "小阴角"):
                    services.apply(plan, catalog, ids)

    def test_fixed_flue_reserves_its_entire_pocket(self):
        room, plan = scene(fixed=[{"type": "flue", "point": [200, 3000]}])
        catalog = services.catalog(room, plan)
        self.assertFalse(catalog["options"]["flue"])
        part, = catalog["options"]["waste"]
        self.assertNotEqual(catalog["fixed"][0]["recessId"], part["recessId"])
        result = services.apply(plan, catalog, choose(catalog))
        self.assertEqual(sum(s["type"] == "flue" for s in result["services"]), 1)

    def test_only_the_reachable_pocket_can_take_waste(self):
        # The bottom row prevents a detour. A blocker left of the sink must
        # leave only the right pocket reachable, whichever ID was assigned.
        for kind in ("cooktop", "fridge", "oven", "dishwasher", "applianceCabinet"):
            with self.subTest(kind=kind):
                room, plan = scene()
                blocker = [[1000, 3200], [1600, 3200], [1600, 2600], [1000, 2600]]
                if kind == "applianceCabinet":
                    room["applianceCabinets"] = [blocker]
                else:
                    plan["items"] = [item for item in plan["items"] if item["type"] != kind]
                    plan["items"].append({"type": kind, "polygon": blocker})
                catalog = services.catalog(room, plan)
                self.assertTrue(catalog["options"]["waste"])
                for slot in catalog["options"]["waste"]:
                    self.assertEqual(slot["zone"], "recess")
                    part, = slot["parts"]
                    self.assertTrue(box(4400, 2800, 4800, 3200).covers(Point(part["point"])))
                    path = LineString(part["route"]).buffer(part["depth"]/2-0.005, cap_style=2)
                    self.assertTrue(path.disjoint(Polygon(blocker)))
                services.apply(plan, catalog, choose(catalog))

    def test_unreachable_pockets_never_authorize_crossing_an_appliance(self):
        room, plan = scene()
        barriers = [box(1000, 2600, 1600, 3200), box(3200, 2600, 3800, 3200)]
        room["applianceCabinets"] = [list(p.exterior.coords)[:-1] for p in barriers]
        catalog = services.catalog(room, plan)
        result = services.apply(plan, catalog, choose(catalog))
        self.assertTrue(any("废水立管" in warning and "小阴角" in warning for warning in result["warnings"]))
        self.assertFalse(any(p["type"] == "waste" for p in result["services"]))

    def test_measured_flue_and_waste_are_not_replaced(self):
        fixed = [{"type": "flue", "point": [175, 2980]}, {"type": "waste", "point": [4550, 2950]}]
        room, plan = scene(fixed=fixed)
        catalog = services.catalog(room, plan)
        self.assertEqual(catalog["options"]["flue"], [])
        self.assertEqual(catalog["options"]["waste"], [])
        result = services.apply(plan, catalog, choose(catalog))
        for existing in fixed:
            part, = [s for s in result["services"] if s["type"] == existing["type"]]
            self.assertTrue(part["fixed"])
            self.assertEqual(part["point"], existing["point"])
