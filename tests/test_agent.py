import json
import unittest
from unittest.mock import Mock, patch

import agent
import catalog
import geometry
import planner
import server


def answer(**kwargs):
    return agent.compact(dict(summary="户型概览", reason="避开门洞", **kwargs)), {"model": "deepseek-flash"}


class TestAgent(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.source = json.loads(catalog.BUNDLED.read_bytes())
        cls.room = geometry.parse_room(cls.source)
        cls.plan = planner.make_plan(cls.room, [{"id": "A"}, {"id": "B"}])

    def test_history_retry_and_legal_revision(self):
        attempts = iter([("oops", {"model": "x"}), answer(bands=[{"id": "Z"}]),
                         answer(bands=[{"id": "B", "end": 3200}])])
        turns = []

        def provider(messages):
            turns.append(messages.copy())
            return next(attempts)

        history = [{"user": "选两面墙", "assistant": agent.decision(self.plan)}]
        result = agent.run_turn(self.room, "bands", "只选右侧，留 3200 mm", self.plan, history, send=provider)
        self.assertEqual([m["role"] for m in turns[0]], ["system", "user", "assistant", "user"])
        self.assertEqual(len(turns[2]), 8)
        self.assertIn("未知布置带", turns[2][-1]["content"])
        self.assertNotIn("bimResId", turns[0][-1]["content"])
        self.assertIn("current", json.loads(turns[0][-1]["content"]))
        self.assertEqual(result["plan"]["bands"][0]["end"], 3200)
        self.assertEqual(len(result["trace"]["attempts"]), 3)
        self.assertEqual(len(self.plan["bands"]), 2)

    def test_preserve_bands_and_place_all_items(self):
        def provider(messages):
            ctx = json.loads(messages[-1]["content"])
            return answer(bands=[{"id": "D"}], placements=ctx["options"][0])

        result = agent.run_turn(self.room, "items", "窗边放水槽", self.plan, send=provider)
        self.assertEqual(self.plan["bands"], result["plan"]["bands"])
        self.assertEqual(len(result["plan"]["items"]), 3)
        decision = agent.decision(result["plan"])
        self.assertEqual(result["plan"], planner.make_plan(self.room, decision["bands"], decision["placements"]))

    def test_exhausted_attempts_do_not_change_current(self):
        fake = Mock(return_value=answer(placements={}))
        original = agent.compact(self.plan)
        with self.assertRaises(agent.AgentError):
            agent.run_turn(self.room, "items", "所有三件都重叠", self.plan, send=fake)
        self.assertEqual(fake.call_count, 3)
        self.assertEqual(agent.compact(self.plan), original)
        resp = agent.run_turn(self.room, "items", "做不到就保留原图", self.plan,
                              send=lambda m: answer(unchanged=True))
        self.assertTrue(resp["unchanged"])
        self.assertEqual(resp["plan"], self.plan)

    def test_small_kitchen_can_remove_and_restore_fridge(self):
        room = geometry.parse_room({"ground_contour_points": [[0, 0], [3100, 0], [3100, 1550], [0, 1550]]})
        initial = planner.local_items(room, [{"id": "A"}], fridge_mode="required")
        previous = agent.decision(initial)["placements"]
        def remove(messages):
            ctx = json.loads(messages[1]["content"])
            self.assertEqual(ctx["fridgePolicy"], "omit")
            self.assertTrue(all("fridge" not in choice for choice in ctx["options"]))
            if len(messages) == 2:
                return answer(placements=previous)
            self.assertIn("省略 fridge", messages[-1]["content"])
            return answer(placements=ctx["options"][0])
        result = agent.run_turn(room, "items", "不放冰箱", initial, fridge_mode="omit", send=remove)
        self.assertEqual(set(agent.decision(result["plan"])["placements"]), {"sink", "cooktop"})
        self.assertEqual(len(result["trace"]["attempts"]), 2)
        restored = agent.run_turn(room, "items", "加回冰箱", result["plan"], fridge_mode="required",
                                  send=lambda _: answer(placements=previous))
        self.assertEqual(restored["plan"], initial)

    def test_replay_2d826471(self):
        sample = next((s for s in catalog.samples() if "2d826471" in s["name"]), None)
        if not sample or agent.MODEL != "deepseek-flash":
            self.skipTest("需要实际厨房样本和匹配的模型")
        data = server.load_room({"sample": sample["id"], "example": True})
        self.assertTrue(data["smallKitchen"])
        before, after = data["example"]
        self.assertEqual(before["plan"]["bands"], after["plan"]["bands"])
        self.assertEqual({i["type"]: i["width"] for i in after["plan"]["items"]}, {"sink": 800, "cooktop": 900})
        self.assertFalse(after["plan"]["warnings"])

    @patch.object(agent, "OFFICIAL_KEY", "unit-test")
    @patch.object(agent.httpx.Client, "post", autospec=True)
    def test_flash_request_and_output_filter(self, post):
        post.return_value.status_code = 200
        post.return_value.json.return_value = {
            "choices": [{"message": {"reasoning_content": "ignored", "content": '{"ok":true}'}}],
            "usage": {"completion_tokens_details": {"reasoning_tokens": 14}},
        }
        with self.assertLogs("kitchen.network"):
            text, report = agent.request([{"role": "user", "content": "test"}], provider="official")
        body = post.call_args.kwargs["json"]
        self.assertEqual(body["thinking"], {"type": "enabled"})
        self.assertEqual(body["reasoning_effort"], "max")
        self.assertEqual(body["response_format"], {"type": "json_object"})
        self.assertFalse(post.call_args.args[0].follow_redirects)
        self.assertTrue(post.call_args.args[0].is_closed)
        self.assertEqual(report["reasoningTokens"], 14)
        self.assertNotIn("ignored", text + agent.compact(report))
        post.return_value.status_code = 401
        with self.assertLogs("kitchen.network"), self.assertRaisesRegex(agent.AgentError, "401"):
            agent.request([], provider="official")

    def test_upload_and_manual_validation(self):
        data = server.dispatch("/api/room", {"raw": self.source})
        self.assertEqual(data["result"]["source"], "room")
        self.assertIsNone(data["result"]["plan"])
        params = {"token": data["token"], "bands": [{"id": "A"}, {"id": "B"}], "localItems": True}
        result = server.dispatch("/api/plan", params)
        self.assertEqual(len(result["plan"]["items"]), 3)
        with self.assertRaises(ValueError):
            server.dispatch("/api/plan", dict(params, token="missing"))
        with self.assertRaises(ValueError):
            server.dispatch("/api/plan", dict(params, bands=[{"id": "A", "start": -1}]))

    @patch.multiple(agent, OFFICIAL_KEY="official-placeholder", RELAY_KEY="relay-placeholder",
                    RELAY_ENDPOINT="https://relay.example.invalid/v1/chat/completions")
    @patch.object(agent.httpx.Client, "post", autospec=True)
    def test_provider_isolation(self, post):
        self.assertEqual(agent.provider_status(), dict(official=True, relay=True, astra=True))
        post.return_value = agent.httpx.Response(200, json={"choices": [{"message": {"content": "{}"}}]})
        for route, url, key in [("relay", agent.RELAY_ENDPOINT, agent.RELAY_KEY),
                                ("official", agent.OFFICIAL_ENDPOINT, agent.OFFICIAL_KEY)]:
            with self.assertLogs("kitchen.network") as logs:
                _, report = agent.request([], provider=route)
            client, endpoint = post.call_args.args
            self.assertEqual(endpoint, url)
            self.assertEqual(client.trust_env, route == "relay")
            self.assertEqual(post.call_args.kwargs["headers"]["Authorization"], "Bearer " + key)
            self.assertEqual(report["provider"], route)
            self.assertNotIn(key, str(logs.output) + str(report))
        post.reset_mock()
        with self.assertRaises(ValueError):
            agent.request([], provider="https://example.invalid")
        with patch.object(agent, "RELAY_KEY", agent.OFFICIAL_KEY), self.assertRaises(agent.AgentError):
            agent.request([], provider="relay")
        with patch.object(agent, "OFFICIAL_KEY", ""), self.assertRaises(agent.AgentError):
            agent.request([], provider="official")
        post.assert_not_called()
        post.return_value = agent.httpx.Response(401)
        with self.assertLogs("kitchen.network"), self.assertRaises(agent.AgentError):
            agent.request([], provider="official")
        self.assertEqual(post.call_count, 1)
        self.assertEqual(post.call_args.args[1], agent.OFFICIAL_ENDPOINT)
