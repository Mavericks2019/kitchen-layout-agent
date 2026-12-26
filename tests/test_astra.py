"""Offline checks for the Astra relay and the kitchen workspace request boundary."""
from itertools import product
import json
import unittest
from unittest.mock import patch

import httpx

import agent
import catalog
import server


MODEL = "gpt-6.3-astra"
RELAY = "https://relay.example.invalid/v1/chat/completions"


def response(content, **fields):
    message = {"content": agent.compact(content)}
    return httpx.Response(200, json={"choices": [{"message": message}], **fields})


@patch.multiple(agent, OFFICIAL_KEY="offline-official", RELAY_KEY="offline-relay",
                RELAY_ENDPOINT=RELAY, MODEL="deepseek-flash")
@patch.object(httpx.Client, "post", autospec=True)
class TestAstra(unittest.TestCase):
    def check_route(self, call):
        client, url = call.args
        self.assertEqual(url, RELAY)
        self.assertTrue(client.trust_env)
        self.assertFalse(client.follow_redirects)
        self.assertEqual(call.kwargs["headers"]["Authorization"], "Bearer offline-relay")
        body = call.kwargs["json"]
        self.assertEqual(set(body), {"model", "messages", "response_format", "max_tokens"})
        self.assertEqual(body["model"], MODEL)
        self.assertEqual(body["response_format"], {"type": "json_object"})
        self.assertEqual(body["max_tokens"], agent.MAX_TOKENS)

    def test_relay_only_and_response_model_precedence(self, post):
        messages = [{"role": "user", "content": "试排"}]
        post.return_value = response({}, model=MODEL + "-revision")
        with patch.object(agent, "OFFICIAL_KEY", ""), self.assertLogs("kitchen.network") as logs:
            self.assertTrue(agent.provider_status()["astra"])
            _, report = agent.request(messages, provider="astra")
        self.check_route(post.call_args)
        self.assertEqual(post.call_args.kwargs["json"]["messages"], messages)
        self.assertEqual(report["model"], MODEL + "-revision")
        self.assertEqual(report["provider"], "astra")
        self.assertNotIn("offline-relay", str(logs.output) + str(report))

    def test_unconfigured_or_unsafe_relay_never_uses_official(self, post):
        for change in (dict(RELAY_KEY=""), dict(RELAY_KEY="offline-official"),
                       dict(RELAY_ENDPOINT="http://relay.example.invalid")):
            with self.subTest(change=change), patch.multiple(agent, **change):
                self.assertFalse(agent.provider_status()["astra"])
                with self.assertRaises(agent.AgentError):
                    agent.request([], provider="astra")
        with self.assertRaises(ValueError):
            agent.request([], provider=MODEL)
        post.assert_not_called()

    def test_errors_identify_astra_without_fallback(self, post):
        for failure in (httpx.Response(401), httpx.ReadTimeout("offline")):
            post.reset_mock()
            post.side_effect = [failure]
            with self.assertLogs("kitchen.network"), self.assertRaisesRegex(agent.AgentError, "(?i)astra") as error:
                agent.request([], provider="astra")
            self.assertNotIn("DeepSeek", str(error.exception))
            post.assert_called_once()
            self.check_route(post.call_args)

    def test_all_stages_and_correction_keep_astra(self, post):
        def reply(client, url, **kwargs):
            messages = kwargs["json"]["messages"]
            context = json.loads(messages[1]["content"])
            if context["stage"] == "bands":
                if post.call_count == 1:
                    return response(dict(summary="厨房", reason="待纠正", bands=[{"id": "Z"}]))
                self.assertIn("未知布置带", messages[-1]["content"])
                answer = dict(bands=[{"id": "A"}, {"id": "B"}])
            elif context["stage"] == "items":
                answer = dict(placements=context["options"][0])
            else:
                options = context["options"]
                slots = next(combo for combo in product(*options.values())
                             if all(a["id"] not in b["conflicts"] for a in combo for b in combo))
                answer = dict(serviceChoices={group: slot["id"] for group, slot in zip(options, slots)})
            return response(dict(summary="厨房", reason="保留入口", **answer))

        post.side_effect = reply
        data = server.dispatch("/api/room", {"raw": json.loads(catalog.BUNDLED.read_bytes())})
        payload = dict(token=data["token"], provider="astra", feedback="继续布置")
        with self.assertLogs("kitchen.network"):
            for stage in ("bands", "items", "services"):
                result = server.dispatch("/api/agent", dict(payload, stage=stage))
                trace = result["trace"]
                self.assertEqual(trace["model"], MODEL)
                self.assertEqual(trace["provider"], "astra")
                self.assertIsNone(trace["effort"])
                self.assertTrue(all(a["provider"] == "astra" for a in trace["attempts"]))
                payload.update(agent.decision(result["plan"]))
        self.assertEqual(len(result["plan"]["services"]), 4)
        self.assertEqual(post.call_count, 4)
        for call in post.call_args_list:
            self.check_route(call)
