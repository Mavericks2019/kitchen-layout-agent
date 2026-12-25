"""Opt-in smoke test using two paid turns on the configured provider."""
import json
import os
import unittest
from pathlib import Path

import agent
import catalog
import geometry


@unittest.skipUnless(os.getenv("KITCHEN_LIVE_TEST") == "1", "需要显式启用在线测试")
class LiveTest(unittest.TestCase):
    def test_modify_and_place(self):
        room = geometry.parse_room(catalog.load_sample("demo"))
        initial = json.loads((Path(__file__).resolve().parents[1] / "sample/first-turn.json").read_text("utf-8"))["result"]
        history = [{"user": agent.FIRST, "assistant": {**agent.decision(initial["plan"]), "reason": initial["reason"]}}]
        text = "改成 L 型，只保留窗户所在的 A 带和右面的 B 带，B 带末端再留出 200 mm。"
        revised = agent.run_turn(room, "bands", text, initial["plan"], history)
        print(agent.compact(revised), flush=True)
        bands = {b["id"]: b["end"] for b in revised["plan"]["bands"]}
        self.assertEqual(bands, {"A": 2973, "B": 3864})
        history.append({"user": text, "assistant": {**agent.decision(revised["plan"]), "reason": revised["reason"]}})
        done = agent.run_turn(room, "items", "把水槽放在窗下，冰箱放在右边最下端，灶台放右边。", revised["plan"], history)
        print(agent.compact(done), flush=True)
        items = {i["type"]: i["band"] for i in done["plan"]["items"]}
        self.assertEqual(items, dict(fridge="B", sink="A", cooktop="B"))
