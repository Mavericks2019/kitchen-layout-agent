"""Exercise the same room/plan/agent boundary as the web workspace, without network I/O."""
import json
import unittest
from unittest.mock import patch

import agent
import catalog
import planner
import server


class VariantFlow(unittest.TestCase):
    def test_demo_replays_only_the_recorded_deepseek_variants(self):
        with patch.object(agent, "MODEL", "deepseek-flash"), patch.object(agent, "request") as request, \
                patch.object(planner, "preview", side_effect=AssertionError("unexpected local preview")):
            data = server.load_room({"sample": "demo"})
        request.assert_not_called()
        main = data["result"]
        self.assertEqual(main["source"], "example")
        self.assertEqual(main["trace"]["provider"], "official")
        self.assertEqual([b["id"] for b in main["plan"]["bands"]], ["A", "B", "C"])
        self.assertEqual(len(main["alternatives"]), 2)
        for alt in main["alternatives"]:
            self.assertEqual(alt["source"], "example")
            self.assertTrue(alt["reason"])
            self.assertNotIn("trace", alt)
            selected = agent.decision(alt["plan"])
            checked = server.dispatch("/api/plan", dict(token=data["token"], **selected))
            self.assertEqual(checked["plan"], alt["plan"])

    def test_ai_places_on_selected_alternative_instead_of_first_choice(self):
        raw = json.loads(catalog.BUNDLED.read_bytes())
        data = server.dispatch("/api/room", {"raw": raw})
        preview = data["result"]
        self.assertEqual(preview["source"], "room")
        self.assertIsNone(preview["plan"])
        self.assertEqual(preview["alternatives"], [])
        payload = dict(token=data["token"], provider="official")
        response = dict(summary="矩形厨房", reason="三面台面", bands=[dict(id=k) for k in "ABC"],
                        alternatives=[dict(reason="左侧留空", bands=[dict(id=k) for k in "AB"])])
        with patch.object(agent, "request", return_value=(agent.compact(response), {"model": "mock"})) as call:
            first = server.dispatch("/api/agent", dict(payload, stage="bands", feedback="推荐几种不同布局"))
        context = json.loads(call.call_args.args[0][1]["content"])
        self.assertEqual(context["current"], {})
        self.assertNotIn("options", context)
        self.assertEqual(first["alternatives"][0]["source"], "ai")
        chosen = first["alternatives"][0]["plan"]
        selection = agent.decision(chosen)
        self.assertNotEqual(chosen["bands"], first["plan"]["bands"])
        placement = planner.options(data["room"], selection["bands"])[0]
        response = dict(summary="矩形厨房", reason="沿选定的两面墙摆放", placements=placement)
        with patch.object(agent, "request", return_value=(agent.compact(response), {"model": "mock"})) as send:
            final = server.dispatch("/api/agent", dict(payload, stage="items", feedback="水槽靠窗", **selection))
        self.assertEqual(json.loads(send.call_args.args[0][1]["content"])["current"], selection)
        self.assertEqual(final["plan"]["bands"], chosen["bands"])
        self.assertEqual(final["alternatives"], [])

    def test_empty_catalog_of_bands_does_not_invent_alternatives(self):
        data = server.load_room({"raw": {"ground_contour_points": [[0, 0], [300, 0], [300, 300], [0, 300]]}})
        self.assertIsNone(data["result"]["plan"])
        self.assertEqual(data["result"]["alternatives"], [])
