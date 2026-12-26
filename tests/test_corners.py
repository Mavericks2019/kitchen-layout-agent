"""Corner geometry, real replay, and model-feedback boundary."""
import copy
import json
import os
import unittest
from unittest.mock import patch

from shapely.geometry import Polygon

import agent
import catalog
import corners
import geometry
import planner
import server


def rect(x, z, w, d):
    return [[x, z], [x+w, z], [x+w, z+d], [x, z+d]]


def example(bands="AB", **fields):
    room = geometry.parse_room({"ground_contour_points": rect(0, 0, 4000, 3000), **fields})
    selection = [{"id": k} for k in bands] if isinstance(bands, str) else bands
    return room, planner.make_plan(room, selection)


class CornerGeometry(unittest.TestCase):
    def test_side_is_relative_to_cabinet_not_screen_or_selection_order(self):
        room, plan = example("DCBA")
        result = corners.catalog(room, plan)
        self.assertEqual(result["maxCorners"], 4)
        sides = {}
        for slots in result["options"].values():
            for slot in slots:
                c = slot["cabinet"]
                self.assertFalse(c["partial"])
                self.assertEqual(c["panelWidth"], 600)
                self.assertGreaterEqual(c["openingWidth"], 300)
                self.assertEqual(c["bimcode"], "B005379" if c["panel"] == "left" else "B004950")
                sides[tuple(c["bandIds"]), c["band"]] = c["panel"]
        self.assertEqual(sides[(("A", "B"), "A")], "right")
        self.assertEqual(sides[(("A", "B"), "B")], "left")
        self.assertEqual(sides[(("C", "D"), "C")], "right")
        self.assertEqual(sides[(("C", "D"), "D")], "left")
        plan["bands"].reverse()
        self.assertEqual(corners.catalog(room, plan), result)

    def test_exact_trim_and_line_contact(self):
        room, plan = example([{"id": "A", "end": 3632.75}, {"id": "B", "start": 180}])
        slots = corners.catalog(room, plan)["options"]["C1"]
        c = next(s["cabinet"] for s in slots if s["cabinet"]["band"] == "A")
        self.assertEqual(c["junctionSize"], [232.75, 420])
        self.assertEqual(c["panelWidth"], 232.75)
        self.assertEqual(c["openingWidth"], 367.25)
        self.assertAlmostEqual(Polygon(c["junction"]).area, 232.75*420)
        room, plan = example([{"id": "A", "end": 3400}, {"id": "B"}])
        self.assertFalse(corners.catalog(room, plan)["options"])

    def test_only_same_run_adjacent_equipment_can_be_merged(self):
        room, plan = example()
        plan["items"] = [{"type": "cooktop", "band": "A", "depth": 600,
                          "polygon": rect(2600, 2400, 800, 600)}]
        def on_a():
            return [s["cabinet"] for s in corners.catalog(room, plan)["options"]["C1"]
                    if s["cabinet"]["band"] == "A"]
        merged, = on_a()
        self.assertEqual((merged["mergedWith"], merged["bimcode"]), ("cooktop", "B005201"))
        plan["items"][0]["type"] = "fridge"
        self.assertFalse(on_a())

    def test_all_four_merges_include_the_gap_and_leave_appliance_in_place(self):
        for leg, kind, side, code in (("B", "sink", "right", "B004951"), ("D", "sink", "left", "B005423"),
                                      ("B", "cooktop", "right", "B005201"), ("D", "cooktop", "left", "B005424")):
            for gap in (0, 120, 200, 299.99, 300, 300.01):
                with self.subTest(side=side, kind=kind, gap=gap):
                    room, plan = example("A"+leg)
                    x = 2600-gap if side == "right" else 600+gap
                    plan["items"] = [dict(type=kind, band="A", depth=600, polygon=rect(x, 2400, 800, 600))]
                    before = copy.deepcopy(plan)
                    result = corners.catalog(room, plan)
                    slots = [s for s in result["options"]["C1"] if s["cabinet"]["band"] == "A"]
                    self.assertTrue(slots)
                    applied = corners.apply(plan, result, {"C1":slots[0]["id"]})
                    self.assertEqual(applied["items"], before["items"])
                    for slot in slots:
                        c = slot["cabinet"]
                        self.assertEqual(c["panel"], side)
                        if gap < 300:
                            self.assertEqual((c["bimcode"], c["mergedWith"]), (code, kind))
                            self.assertEqual(c["extensionBeforeMerge"], gap)
                            self.assertEqual(c["openingWidth"], 800+gap)
                            self.assertEqual(c["width"], 1400+gap)
                        else:
                            self.assertIsNone(c["mergedWith"])
                            self.assertGreaterEqual(c["openingWidth"], 300)
                            self.assertLessEqual(c["openingWidth"], gap)

    def test_partial_intersection_uses_the_real_panel_endpoint(self):
        room, plan = example([{"id":"A", "end":3600}, {"id":"B"}])
        for gap in (250, 300):
            plan["items"] = [dict(type="sink", band="A", depth=600, polygon=rect(2600-gap, 2400, 800, 600))]
            slot = next(s["cabinet"] for s in corners.catalog(room, plan)["options"]["C1"]
                        if s["cabinet"]["band"] == "A")
            self.assertEqual(slot["panelWidth"], 200)
            self.assertEqual(slot["openingWidth"], 1050 if gap == 250 else 300)
            self.assertEqual(slot["mergedWith"], "sink" if gap == 250 else None)

    def test_closed_side_can_reserve_a_riser_but_opening_cannot(self):
        room, plan = example()
        plan["services"] = [{"name": "烟道", "type": "flue", "polygon": rect(3500, 2600, 300, 300)}]
        before = copy.deepcopy(plan)
        result = corners.catalog(room, plan)
        slot = result["options"]["C1"][0]
        cabinet = corners.apply(plan, result, {"C1": slot["id"]})["cornerCabinets"][0]
        self.assertEqual(plan, before)
        self.assertEqual(cabinet["reservedServices"], ["烟道"])
        self.assertEqual(Polygon(cabinet["cutouts"][0]).area, 90000)
        plan["services"][0]["polygon"] = rect(3200, 2600, 300, 300)
        slots = corners.catalog(room, plan)["options"]["C1"]
        self.assertTrue(slots)
        self.assertTrue(all(s["cabinet"]["band"] == "B" for s in slots))

    def test_adjacent_corners_cannot_occupy_the_same_span(self):
        room, plan = example("ABD")
        # A short shared top run allows the two outer runs to own the corners.
        for b in plan["bands"]:
            if b["id"] == "A":
                b["polygon"] = rect(0, 3000, 1700, -600)
            if b["id"] == "B":
                b["polygon"] = [[1700,3000],[1700,0],[1100,0],[1100,3000]]
        result = corners.catalog(room, plan)
        self.assertEqual(result["maxCorners"], 2)
        both = {key: next(s["id"] for s in slots if s["cabinet"]["band"] == "A")
                for key, slots in result["options"].items()}
        with self.assertRaisesRegex(ValueError, "冲突"):
            corners.apply(plan, result, both)
        with self.assertRaisesRegex(ValueError, "2"):
            corners.apply(plan, result, {})


@patch.dict(os.environ, KITCHEN_DATA_DIR=str(catalog.DEFAULT_ROOT))
@patch.object(agent, "MODEL", "deepseek-flash")
class CornerAgent(unittest.TestCase):
    def test_double_recess_has_full_opposite_door_and_clear_entry(self):
        with patch.object(agent, "request") as request:
            data = server.dispatch("/api/room", dict(sample="double-recess", example="corners"))
        request.assert_not_called()
        room = data["room"]
        door, = room["doors"]
        self.assertEqual(door["line"], [[0, 0], [4800, 0]])
        passage = Polygon(door["sweep"])
        self.assertEqual(passage.bounds, (0, 0, 4800, 800))
        self.assertEqual({b["side"] for b in room["bands"]}, {"上", "左", "右"})
        self.assertEqual(len(data["example"]), 4)
        for turn in data["example"]:
            self.assertEqual(turn["source"], "example")
            plan = turn["plan"]
            for key in ("bands", "items", "services", "cornerCabinets"):
                for part in plan.get(key, []):
                    self.assertLess(Polygon(part["polygon"]).intersection(passage).area, 1)
        self.assertEqual(len(plan["cornerCabinets"]), 2)
        self.assertEqual({s["type"]: s["point"] for s in plan["services"] if s["zone"] == "recess"},
                         {"flue": [200, 3000], "waste": [4600, 3000]})

    def load(self, number):
        sample = catalog.samples()[number-1]
        with patch.object(agent, "request") as request:
            data = server.dispatch("/api/room", dict(sample=sample["id"], example="corners"))
        request.assert_not_called()
        self.assertEqual(len(data["example"]), 4)
        return data, data["example"][-1]["plan"]

    def test_service_links_replay_the_same_single_exterior_flue(self):
        for number in (570, 620):
            with self.subTest(number=number):
                data, final = self.load(number)
                sample = catalog.samples()[number-1]
                with patch.object(agent, "request") as request:
                    replay = server.dispatch("/api/room", dict(sample=sample["id"], example="services"))
                request.assert_not_called()
                self.assertEqual(replay["example"], data["example"][:3])
                pipes = replay["example"][-1]["plan"]["services"]
                self.assertEqual(pipes, final["services"])
                flue, = [part for part in pipes if part["type"] == "flue"]
                self.assertEqual(flue["zone"], "recess")
                self.assertTrue(Polygon(flue["polygon"]).disjoint(Polygon(data["room"]["outline"])))

    def test_real_sample_replays_and_feedback_preserves_unrelated_geometry(self):
        data, plan = self.load(620)
        self.assertEqual([c["panel"] for c in plan["cornerCabinets"]], ["right", "left"])
        prev = data["example"][-2]["plan"]
        options = corners.catalog(data["room"], prev)["options"]["C2"]
        new_id = next(s["id"] for s in options if s["cabinet"]["panel"] == "right")
        payload = dict(token=data["token"], stage="corners", feedback="C2 换右封板，其余不动",
                       provider="official", **agent.decision(plan))
        valid = {**plan["cornerChoices"], "C2": new_id}
        def reply(choices):
            return (agent.compact(dict(summary="局部交叠", reason="换成右封板", cornerChoices=choices)), {"model":"mock"})
        with patch.object(agent, "request", side_effect=[reply({"C1":"C2-1"}), reply(valid)]) as send:
            result = server.dispatch("/api/agent", payload)["plan"]
        self.assertEqual(send.call_count, 2)
        messages = send.call_args.args[0]
        self.assertEqual(messages[0]["content"], agent.CORNER_SYSTEM)
        context = json.loads(messages[1]["content"])
        self.assertEqual(context["current"], agent.decision(plan))
        self.assertNotIn("polygon", agent.compact(context["options"]))
        self.assertEqual(result["cornerChoices"], valid)
        self.assertEqual(result["cornerCabinets"][0], plan["cornerCabinets"][0])
        for key in ("bands", "items", "services", "serviceChoices"):
            self.assertEqual(result[key], plan[key])
        with patch.object(agent, "request") as send:
            for changes in ({"cornerChoices":{"C1":"bad"}}, {"serviceChoices":None}):
                with self.assertRaises(ValueError):
                    server.dispatch("/api/agent", {**payload, **changes})
            send.assert_not_called()

    def test_upper_recess_example_keeps_the_cabinet_open_after_pipes(self):
        data, plan = self.load(570)
        bands, items, pipes, _ = data["example"]
        self.assertEqual([b["id"] for b in bands["plan"]["bands"]], ["A", "G"])
        self.assertIn("A、G", bands["reason"])
        self.assertEqual(items["plan"]["items"], plan["items"])
        self.assertEqual(pipes["plan"]["services"], plan["services"])
        cabinet, = plan["cornerCabinets"]
        self.assertEqual((cabinet["band"], cabinet["panel"], cabinet["bimcode"]), ("G", "right", "B004950"))
        self.assertEqual((cabinet["width"], cabinet["panelWidth"], cabinet["openingWidth"]), (600, 186.45, 413.55))
        for part in plan["services"]:
            self.assertLess(Polygon(part["polygon"]).intersection(Polygon(cabinet["polygon"])).area, 1)

    def test_compact_sink_merge_and_unchanged(self):
        data, plan = self.load(7)
        cabinet, = plan["cornerCabinets"]
        self.assertEqual((cabinet["width"], cabinet["depth"], cabinet["mergedWith"]), (1400,580,"sink"))
        self.assertEqual(cabinet["bimcode"], "B005423")
        self.assertEqual(len(plan["items"]), 2)
        answer = agent.compact(dict(summary="紧凑厨房", reason="保留已选柜体", unchanged=True))
        with patch.object(agent, "request", return_value=(answer, {"model":"mock"})):
            turn = server.dispatch("/api/agent", dict(token=data["token"], stage="corners",
                                   feedback="冲突则保留", **agent.decision(plan)))
        self.assertEqual(turn["plan"], plan)

    def test_zero_candidates_does_not_call_or_impersonate_model(self):
        data, plan = self.load(7)
        empty = dict(options={}, warnings=["没有交集"], maxCorners=0)
        with patch.object(corners, "catalog", return_value=empty), patch.object(agent, "request") as send:
            turn = agent.run_turn(data["room"], "corners", "检查转角", data["example"][-2]["plan"])
        send.assert_not_called()
        self.assertEqual(turn["source"], "geometry")
        self.assertEqual(turn["plan"]["cornerCabinets"], [])
        self.assertEqual(turn["plan"]["services"], plan["services"])
