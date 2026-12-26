import json
import unittest
from unittest.mock import Mock

import agent
import geometry
import planner


def bands(ids):
    return [{"id": key} for key in ids]


def proposal(ids, reason="备选"):
    return dict(bands=bands(ids), reason=reason)


def response(ids="AB", **fields):
    answer = dict(summary="矩形厨房", reason="从上墙转向右墙", bands=bands(ids))
    return agent.compact({**answer, **fields}), {"model": "mock"}


class TestAlternatives(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.room = geometry.parse_room(
            {"ground_contour_points": [[0, 0], [4000, 0], [4000, 3200], [0, 3200]]})
        cls.current = planner.make_plan(cls.room, bands("AB"))

    def turn(self, response_value, feedback=agent.FIRST, stage="bands"):
        send = Mock(return_value=response_value)
        result = agent.run_turn(self.room, stage, feedback, self.current, send=send)
        send.assert_called_once()
        self.assertEqual(len(result["trace"]["attempts"]), 1)
        self.assertNotIn("correction", result["trace"]["attempts"][0])
        context = json.loads(send.call_args.args[0][1]["content"])
        return result, context

    def test_three_plans_one_request_no_limit_on_wall_count(self):
        result, context = self.turn(response(alternatives=[
            proposal("AD", "左侧"), proposal("ABCD", "环绕"), proposal("BC", "超额")]))
        self.assertEqual(context["targetPlans"], 3)
        self.assertEqual(result["plan"], self.current)
        self.assertEqual(result["alternatives"], [
            dict(plan=planner.make_plan(self.room, bands(ids)), reason=reason, source="ai")
            for ids, reason in (("AD", "左侧"), ("ABCD", "环绕"))])
        main, _ = self.turn(response("ABCD", alternatives=[proposal("BC")]))
        self.assertEqual(len(main["plan"]["bands"]), 4)

    def test_duplicate_and_minor_shift_ignored_but_real_trim_accepted(self):
        tiny = dict(bands=[{"id": "A", "start": 4}, {"id": "B", "end": 3199}], reason="微调")
        result, _ = self.turn(response(alternatives=[proposal("BA"), tiny]))
        self.assertEqual(result["alternatives"], [])
        cut = dict(bands=[{"id": "B"}, {"id": "A", "start": 600}], reason="留空")
        result, _ = self.turn(response(alternatives=[cut, cut]))
        self.assertEqual(len(result["alternatives"]), 1)
        self.assertEqual(result["alternatives"][0]["plan"], planner.make_plan(self.room, cut["bands"]))

    def test_malformed_optional_data_does_not_retry_or_discard_other_plans(self):
        for proposals in (None, 1, "AB", {}, [None, "A"], [proposal("Z"), proposal("AA")],
                          [{"bands": [{"id": "A", "start": -100}], "reason": "越界"}, proposal("AC", " ")]):
            result, _ = self.turn(response(alternatives=proposals))
            self.assertEqual(result["plan"], self.current)
            self.assertEqual(result["alternatives"], [])
        result, _ = self.turn(response(alternatives=[proposal("X"), proposal("CD")]))
        self.assertEqual([a["plan"] for a in result["alternatives"]], [planner.make_plan(self.room, bands("CD"))])

    def test_shape_and_count_follow_feedback(self):
        reply = response(alternatives=[proposal("ABC"), proposal("CD")])
        result, _ = self.turn(reply, "请改成 L 型")
        self.assertEqual([a["plan"]["shape"] for a in result["alternatives"]], ["L 型"])
        result, _ = self.turn(reply, "目前是 L 型，想对比不同形状")
        self.assertEqual(len(result["alternatives"]), 2)
        result, context = self.turn(reply, "只给我一套方案")
        self.assertEqual(context["targetPlans"], 1)
        self.assertEqual(result["alternatives"], [])
        result, context = self.turn(reply, "只要两套")
        self.assertEqual(context["targetPlans"], 2)
        self.assertEqual(len(result["alternatives"]), 1)
        result, context = self.turn(reply, "给我两套 L 型方案")
        self.assertEqual(context["targetPlans"], 2)
        self.assertEqual([a["plan"]["shape"] for a in result["alternatives"]], ["L 型"])

    def test_old_reply_unchanged_and_items_have_no_alternatives(self):
        self.assertEqual(self.turn(response())[0]["alternatives"], [])
        result, _ = self.turn(response(unchanged=True, alternatives=[proposal("AD")]))
        self.assertTrue(result["unchanged"])
        self.assertEqual(result["plan"], self.current)
        self.assertEqual(result["alternatives"], [])
        placement = planner.options(self.room, bands("AB"))[0]
        result, context = self.turn(response(placements=placement, alternatives=[proposal("AD")]),
                                    "摆放设备", stage="items")
        self.assertNotIn("targetPlans", context)
        self.assertEqual(result["alternatives"], [])
        self.assertEqual(len(result["plan"]["items"]), 3)

    def test_invalid_primary_retries_and_keeps_only_corrected_alternatives(self):
        send = Mock(side_effect=[response("Z", alternatives=[proposal("CD")]),
                                 response(alternatives=[proposal("BC")])])
        result = agent.run_turn(self.room, "bands", agent.FIRST, self.current, send=send)
        self.assertEqual(send.call_count, 2)
        self.assertIn("未知布置带", result["trace"]["attempts"][0]["correction"])
        self.assertEqual(result["plan"], self.current)
        self.assertEqual(result["alternatives"][0]["plan"], planner.make_plan(self.room, bands("BC")))


if __name__ == "__main__":
    unittest.main()
