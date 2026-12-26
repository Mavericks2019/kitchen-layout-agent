"""Verify utility zones against the selected counter footprints, independently of candidate IDs."""
from itertools import product
import json
from pathlib import Path
import unittest

from shapely.affinity import rotate
from shapely.geometry import LineString, Polygon
from shapely.ops import unary_union

from geometry import parse_room
from planner import make_plan
import services


def rectangle():
    return parse_room({"ground_contour_points": [[0, 0], [5000, 0], [5000, 3500], [0, 3500]]})


def place(room, bands, fridge, sink, cooktop):
    locations = {"fridge": fridge, "sink": sink, "cooktop": cooktop}
    return make_plan(room, bands, {k: {"band": b, "offset": t} for k, (b, t) in locations.items()})


class TestServiceZones(unittest.TestCase):
    def checked_options(self, room, plan):
        catalog = services.catalog(room, plan)
        selected = {b["id"]: b["polygon"] for b in plan["bands"]}
        for group, options in catalog["options"].items():
            for candidate in options:
                with self.subTest(group=group, candidate=candidate["id"]):
                    parts = candidate["parts"]
                    shapes = [Polygon(p["polygon"]) for p in parts]
                    footprint = unary_union(shapes)
                    inside = {key for key, poly in selected.items()
                              if Polygon(poly).buffer(0.005).covers(footprint)}
                    rear = {key for key in inside
                            if all(LineString(selected[key][:2]).distance(p) <= 0.005 for p in shapes)}
                    zone = "junction" if len(inside) >= 2 else "backEdge" if rear else "wall"
                    self.assertEqual(candidate["zone"], zone)
                    self.assertIsInstance(candidate["bandIds"], list)
                    self.assertEqual(set(candidate["bandIds"]), inside if zone == "junction" else rear)
                    for part in parts:
                        self.assertEqual(part["zone"], zone)
                        self.assertEqual(part["bandIds"], candidate["bandIds"])
        return catalog

    def test_real_l_shape_prefers_junction_without_losing_a_group(self):
        raw = json.loads((Path(__file__).resolve().parents[1] / "sample/kitchen.json").read_bytes())
        room = parse_room(raw)
        plan = place(room, [{"id": "A"}, {"id": "B"}], ("B", 3164), ("A", 1050), ("B", 1500))
        catalog = self.checked_options(room, plan)
        options = catalog["options"]
        self.assertEqual(catalog["maxGroups"], 3)
        self.assertTrue(any(slots[0]["zone"] == "junction" for slots in options.values()))
        # Several groups can prefer the same corner. At least one complete
        # combination must remain possible and retain its metadata after apply.
        combo = next(slots for slots in product(*options.values())
                     if any(s["zone"] == "junction" for s in slots)
                     and not any(a["id"] in b["conflicts"] for a in slots for b in slots))
        choices = {k: slot["id"] for k, slot in zip(options, combo)}
        result = services.apply(plan, catalog, choices)
        expected = {p["type"]: slot for slot in combo for p in slot["parts"]}
        for part in result["services"]:
            slot = expected[part["type"]]
            self.assertEqual((part["zone"], part["bandIds"]), (slot["zone"], slot["bandIds"]))

    def test_trimming_one_leg_removes_junction_before_reaching_other_leg(self):
        room = rectangle()
        full = [{"id": "A"}, {"id": "B"}]
        trimmed = [{"id": "A", "start": 350, "end": 4100}, {"id": "B", "end": 3200}]
        positions = ("A", 350), ("A", 1900), ("B", 2000)
        original = self.checked_options(room, place(room, full, *positions))["options"]
        self.assertTrue(any(c["zone"] == "junction" for slots in original.values() for c in slots))
        shortened = self.checked_options(room, place(room, trimmed, *positions))["options"]
        zones = {c["zone"] for slots in shortened.values() for c in slots}
        self.assertNotIn("junction", zones)
        self.assertIn("backEdge", zones)

    def test_rotated_counters_still_offer_three_compatible_junctions(self):
        floor = rotate(Polygon(rectangle()["outline"]), 6, origin=(0, 0))
        room = parse_room({"ground_contour_points": list(floor.exterior.coords)[:-1]})
        plan = place(room, [{"id": key} for key in "ABCD"], ("B", 1500), ("A", 2000), ("C", 2000))
        catalog = self.checked_options(room, plan)
        self.assertEqual(catalog["zoneGoal"], {"junction": 3, "backEdge": 0, "wall": 0})
        options = catalog["options"]
        slots = next(combo for combo in product(*options.values())
                     if all(s["zone"] == "junction" for s in combo)
                     and not any(a["id"] in b["conflicts"] for a in combo for b in combo))
        result = services.apply(plan, catalog, {k: s["id"] for k, s in zip(options, slots)})
        self.assertTrue(all(s["zone"] == "junction" for s in result["services"]))

    def test_fractional_trim_retains_the_only_full_width_back_edge(self):
        room = rectangle()
        room["serviceSizes"]["flue"]["width"] = 400
        # Only 400 mm remain at the start. A 50 mm grid would miss this slot.
        plan = place(room, [{"id": "A", "start": 250.2, "end": 3150.2}],
                     ("A", 650.2), ("A", 1450.2), ("A", 2350.2))
        flue = self.checked_options(room, plan)["options"]["flue"]
        self.assertEqual(flue[0]["zone"], "backEdge")
        self.assertAlmostEqual(Polygon(flue[0]["parts"][0]["polygon"]).bounds[0], 250.2)

    def test_gas_pair_wider_than_the_corner_cannot_claim_the_junction(self):
        room = rectangle()
        room["serviceSizes"]["gasMeter"]["width"] = 560  # 100 + 560 > 600 mm overlap
        plan = place(room, [{"id": "A"}, {"id": "B"}], ("A", 0), ("A", 1900), ("B", 2000))
        gas = self.checked_options(room, plan)["options"]["gas"]
        self.assertTrue(gas)
        for slot in gas:
            self.assertEqual({p["type"] for p in slot["parts"]}, {"gasPipe", "gasMeter"})
            self.assertNotEqual(slot["zone"], "junction")

    def test_single_run_drains_along_its_back_edge_without_crossing_appliances(self):
        room = rectangle()
        plan = place(room, [{"id": "A", "start": 500, "end": 4500}],
                     ("A", 3600), ("A", 2300), ("A", 1200))
        slots = self.checked_options(room, plan)["options"]["waste"]
        self.assertTrue(slots)
        blockers = [Polygon(i["polygon"]) for i in plan["items"] if i["type"] != "sink"]
        for slot in slots:
            self.assertEqual(slot["zone"], "backEdge")
            pipe = slot["parts"][0]
            route = LineString(pipe["route"])
            self.assertEqual(tuple(pipe["point"]), route.coords[-1])
            corridor = route.buffer(pipe["depth"]/2 - 0.005, cap_style=2, join_style=2)
            self.assertTrue(all(corridor.disjoint(b) for b in blockers))

    def test_unselected_walls_do_not_become_back_edges(self):
        room = rectangle()
        # The only selected run has a 100 mm gap, too short for either group.
        plan = place(room, [{"id": "A", "start": 1200, "end": 3700}],
                     ("A", 1200), ("A", 2000), ("A", 2900))
        options = self.checked_options(room, plan)["options"]
        for group in ("flue", "gas"):
            self.assertTrue(options[group])
            self.assertTrue(all(c["zone"] == "wall" and not c["bandIds"] for c in options[group]))
        self.assertEqual(options["waste"], [])
