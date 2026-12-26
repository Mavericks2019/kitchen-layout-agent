"""Exercise the pipe stage through the same request boundary as the workspace."""
import json
import os
import unittest
from unittest.mock import patch

import agent
import catalog
import server


def response(**fields):
    return (agent.compact(dict(summary="小厨房", reason="保留水槽及灶台", **fields)), {"model": "mock"})


class ServiceFlow(unittest.TestCase):
    def setUp(self):
        with patch.dict(os.environ, KITCHEN_DATA_DIR=str(catalog.DEFAULT_ROOT)), \
                patch.object(agent, "MODEL", "deepseek-flash"), patch.object(agent, "request") as request:
            sample = next(s for s in catalog.samples() if "2d826471" in s["name"])
            data = server.dispatch("/api/room", dict(sample=sample["id"], example="services"))
        request.assert_not_called()
        _, items, pipes = data["example"]
        self.items = items["plan"]
        self.plan = pipes["plan"]
        self.payload = dict(token=data["token"], provider="official", stage="services",
                            feedback="废水立管放角落，排水路径避开电器柜", **agent.decision(self.items))

    def test_select_from_candidates_and_preserve_devices(self):
        reply = response(serviceChoices=self.plan["serviceChoices"], bands=[], placements={})
        with patch.object(agent, "request", return_value=reply) as call:
            result = server.dispatch("/api/agent", self.payload)
        messages, provider = call.call_args.args
        self.assertEqual(provider, "official")
        self.assertEqual(messages[0]["content"], agent.SERVICE_SYSTEM)
        context = json.loads(messages[1]["content"])
        self.assertEqual(context["current"], agent.decision(self.items))
        self.assertNotIn("_geometry", context)
        self.assertTrue(context["unlocatedApplianceCabinet"])
        self.assertEqual(context["maxGroups"], 3)
        self.assertEqual(context["gasGapPreference"], 600)
        self.assertEqual(context["zoneGoal"], {"junction": 1, "backEdge": 2, "wall": 0})
        gas = context["options"]["gas"]
        self.assertEqual(gas[0]["zone"], "junction")
        self.assertEqual(gas[0]["bandIds"], ["A", "E"])
        self.assertEqual(gas[0]["cooktopGap"], max(c["cooktopGap"] for c in gas if c["zone"] == "junction"))
        self.assertTrue(any(c["cornerGap"] == 0 and c["cooktopGap"] > 600 and c["zone"] == "wall"
                            for c in gas))
        # Reaching the lower-right corner would require crossing the hob or the door.
        waste = context["options"]["waste"]
        self.assertEqual([c["location"] for c in waste if c["corner"]], ["右上角"])
        self.assertEqual({c["zone"] for c in waste}, {"junction", "backEdge"})
        zones = []
        for group, choices in context["options"].items():
            self.assertIn(self.plan["serviceChoices"][group], {c["id"] for c in choices})
            for c in choices:
                self.assertNotIn("parts", c)
                if c["id"] == self.plan["serviceChoices"][group]:
                    zones.append(c["zone"])
        self.assertEqual({k: zones.count(k) for k in context["zoneGoal"]}, context["zoneGoal"])
        self.assertEqual(result["plan"], self.plan)
        self.assertEqual(result["plan"]["items"], self.items["items"])
        self.assertEqual(result["plan"]["bands"], self.items["bands"])
        self.assertTrue(any("电器柜" in w for w in self.plan["warnings"]))

    def test_feedback_can_retain_verified_choices(self):
        data = dict(self.payload, feedback="如果冲突就保留原方案", **agent.decision(self.plan))
        with patch.object(agent, "request", return_value=response(unchanged=True)) as call:
            result = server.dispatch("/api/agent", data)
        self.assertTrue(result["unchanged"])
        self.assertEqual(result["plan"], self.plan)
        self.assertEqual(json.loads(call.call_args.args[0][1]["content"])["current"], agent.decision(self.plan))

    def test_bad_choices_require_model_correction_no_local_fallback(self):
        invalid = response(serviceChoices={"waste": "W99"})
        valid = response(serviceChoices=self.plan["serviceChoices"])
        with patch.object(agent, "request", side_effect=[response(unchanged=True), invalid, valid]) as call:
            result = server.dispatch("/api/agent", self.payload)
        self.assertEqual(call.call_count, 3)
        self.assertEqual(result["plan"], self.plan)
        with patch.object(agent, "request", return_value=invalid) as call:
            with self.assertRaises(agent.AgentError):
                server.dispatch("/api/agent", self.payload)
            self.assertEqual(call.call_count, 3)

    def test_require_devices_and_validate_previous_choices_before_network(self):
        with patch.object(agent, "request") as call:
            for change in [dict(placements=None), dict(serviceChoices={"waste": "W99"})]:
                with self.assertRaises(ValueError):
                    server.dispatch("/api/agent", {**self.payload, **change})
        call.assert_not_called()
