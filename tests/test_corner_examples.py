"""Real stepped walls with partial overlaps from the legacy all1 results."""
from itertools import product
import json
from pathlib import Path
import unittest

from shapely.geometry import LineString, Polygon, box

import corners
from geometry import parse_room
from planner import make_plan


DATA = Path(__file__).resolve().parents[1] / "data" / "all1"


def example(number, bands, *, fridge, sink, cooktop):
    room = parse_room(json.loads((DATA / f"InGeminiData_{number}.json").read_bytes()))
    devices = {"fridge": fridge, "sink": sink, "cooktop": cooktop}
    plan = make_plan(room, [{"id": key} for key in bands],
                     {k: {"band": b, "offset": t} for k, (b, t) in devices.items()})
    return plan, corners.catalog(room, plan)


class TestCornerExamples(unittest.TestCase):
    def check_partial(self, plan, catalog, pair, side, footprint, panel, door):
        groups = catalog["options"]
        # Select a full compatible set that contains this specific legacy footprint.
        for slots in product(*groups.values()):
            if any(a["id"] in b["conflicts"] for a in slots for b in slots):
                continue
            cab = next((s["cabinet"] for s in slots
                        if set(s["cabinet"]["bandIds"]) == set(pair)
                        and s["cabinet"]["band"] == pair[0]
                        and s["cabinet"]["mergedWith"] is None
                        and abs(s["cabinet"]["width"] - 600) < 0.01), None)
            if cab:
                break
        else:
            self.fail(f"No compatible set with a 600 mm cabinet on {pair[0]} at {pair}")

        self.assertTrue(cab["partial"])
        self.assertEqual(cab["panel"], side)
        self.assertEqual(cab["bimcode"], "B004950" if side == "right" else "B005379")
        self.assertLess(Polygon(cab["polygon"]).hausdorff_distance(footprint), 0.05)
        bands = {b["id"]: Polygon(b["polygon"]) for b in plan["bands"]}
        junction = bands[pair[0]].intersection(bands[pair[1]])
        self.assertLess(Polygon(cab["junction"]).hausdorff_distance(junction), 0.05)
        self.assertAlmostEqual(cab["panelWidth"], panel.length, delta=0.05)
        self.assertAlmostEqual(cab["openingWidth"], door.length, delta=0.05)
        self.assertGreater(cab["openingWidth"], 300)
        self.assertLess(LineString(cab["panelLine"]).hausdorff_distance(panel), 0.05)
        self.assertLess(LineString(cab["doorLine"]).hausdorff_distance(door), 0.05)

        choices = {key: slot["id"] for key, slot in zip(groups, slots)}
        result = corners.apply(plan, catalog, choices)
        self.assertEqual(result["cornerChoices"], choices)
        self.assertEqual(len(result["cornerCabinets"]), catalog["maxCorners"])
        self.assertIn(cab, result["cornerCabinets"])

    def test_570_upper_step_right_panel(self):
        # 3459cd39: only 85.04 × 186.45 mm overlaps, on the high-Z end of G.
        plan, catalog = example(570, "GA", fridge=("G", 1719.71), sink=("A", 385.14),
                                cooktop=("G", 600))
        self.assertEqual(catalog["maxCorners"], 1)
        self.check_partial(plan, catalog, "GA", "right",
                           box(-5358.64, 3635.70, -4758.64, 4235.70),
                           LineString([(-4758.64, 4049.25), (-4758.64, 4235.70)]),
                           LineString([(-4758.64, 3635.70), (-4758.64, 4049.25)]))

    def test_620_lower_step_left_panel_with_other_corner(self):
        # df37bb68: 68.996 × 110.802 mm at F/E and a full-depth junction at A/F.
        plan, catalog = example(620, "AFE", fridge=("E", 852.92), sink=("A", 900.1),
                                cooktop=("F", 1384.79))
        self.assertEqual(catalog["maxCorners"], 2)
        self.check_partial(plan, catalog, "FE", "left",
                           box(-5646.609, 2567.012, -5046.609, 3167.012),
                           LineString([(-5046.609, 2567.012), (-5046.609, 2677.814)]),
                           LineString([(-5046.609, 2677.814), (-5046.609, 3167.012)]))
