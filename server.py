"""Single-user local HTTP application. Run with python server.py."""
import json
import os
import secrets
import threading
import webbrowser
from collections import OrderedDict
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from urllib.parse import urlsplit

from shapely.errors import ShapelyError

import agent
import catalog
import corners
import geometry
import planner
import services


PORT = int(os.environ.get("PORT", "3177"))
PUBLIC = agent.ROOT / "public"
FILES = {"index.html": "text/html", "style.css": "text/css", "app.js": "text/javascript",
         "drawing.js": "text/javascript", "logo.svg": "image/svg+xml"}
rooms = OrderedDict()
lock = threading.Lock()
active = threading.BoundedSemaphore(2)


def first_turn(room, sample_id):
    cache = agent.ROOT / "sample" / "first-turn.json"
    if sample_id == "demo" and cache.is_file():
        saved = json.loads(cache.read_text("utf-8"))
        result = saved["result"]
        if saved["context"] == agent.model_room(room) and result["trace"]["model"] == agent.MODEL:
            # Replay only the recorded DeepSeek choices. Rebuild all geometry locally.
            for option in [result, *result.get("alternatives", [])]:
                action = agent.decision(option["plan"])
                option["plan"] = planner.make_plan(room, action["bands"])
                option["source"] = "example"
            return result
    summary = (f"厨房净面积 {room['area']:.2f} m²，{len(room['doors'])} 处出入口，"
               f"{len(room['windows'])} 扇窗。共找到 {len(room['bands'])} 条候选布置带。")
    reason = ("可以先在输入框中写下偏好，再生成多套方案对比不同的墙面组合。"
              if room["bands"] else "未找到可用的布置带，请检查房间轮廓和可用墙面。")
    return dict(plan=None, alternatives=[], summary=summary, reason=reason, source="room")


def compact_example(room, with_services=False):
    """Replay only the saved Flash decisions matching this kitchen and model."""
    cache = agent.ROOT / "sample" / "compact-turn.json"
    if not cache.is_file():
        return []
    saved = json.loads(cache.read_text("utf-8"))
    if saved["context"] != agent.model_room(room):
        return []
    turns = []
    for name, feedback in [("bands", agent.FIRST), ("result", saved["feedback"])]:
        turn = saved[name]
        if turn["trace"]["model"] != agent.MODEL:
            return []
        action = agent.decision(turn["plan"])
        turn["plan"] = planner.make_plan(room, action["bands"], action["placements"])
        turn.update(user=feedback, source="example")
        turns.append(turn)
    cache = agent.ROOT / "sample" / "service-turn.json"
    if with_services and cache.is_file():
        saved = json.loads(cache.read_text("utf-8"))
        turn = saved["result"]
        base = turns[-1]["plan"]
        if turn["trace"]["model"] == agent.MODEL:
            try:
                verified = services.apply(base, services.catalog(room, base), turn["plan"]["serviceChoices"])
            except ValueError:
                return turns
            # IDs depend on the actual openings, cabinets and appliance layout.
            if verified == turn["plan"]:
                turn.update(user=saved["feedback"], source="example", plan=verified)
                turns.append(turn)
    return turns


def corner_example(room):
    """仅重放与当前输入、候选和实际几何仍然一致的历史选择。"""
    cache = agent.ROOT / "sample" / "corner-turns.json"
    if not cache.is_file():
        return []
    saved = next((e for e in json.loads(cache.read_text("utf8")) if e["context"] == agent.model_room(room)), None)
    if not saved:
        return []
    turn = saved["corner"]["result"]
    if turn["trace"]["model"] != agent.MODEL:
        return []
    action = agent.decision(turn["plan"])
    try:
        if "pipes" in saved:
            # 真实户型沿用旧布局，合成户型的四步均有模型记录。
            bands = planner.make_plan(room, action["bands"])
            base = planner.make_plan(room, action["bands"], action["placements"])
            pipes = saved["pipes"]["result"]
            if pipes["trace"]["model"] != agent.MODEL:
                return []
            plan = services.apply(base, services.catalog(room, base), action["serviceChoices"])
            if "bands" in saved:
                turns = []
                for key, step in (("bands", bands), ("items", base)):
                    record = saved[key]
                    if record["result"]["trace"]["model"] != agent.MODEL:
                        return []
                    turns.append(dict(record["result"], plan=step, user=record["feedback"], source="example"))
            else:
                summary = f"{room['area']:.2f} m² 厨房，含小阴角的{base['shape']}布局。"
                selected = "、".join(b["id"] for b in bands["bands"])
                turns = [dict(plan=bands, source="reference", summary=summary, reason=f"沿用旧方案的 {selected} 布置带。"),
                         dict(plan=base, source="reference", summary=summary, reason="复现旧方案的水槽、灶台和冰箱位置。")]
            turns.append(dict(pipes, plan=plan, user=saved["pipes"]["feedback"], source="example"))
        else:
            turns = compact_example(room, True)
            if len(turns) != 3:
                return []
            plan = turns[-1]["plan"]
        verified = corners.apply(plan, corners.catalog(room, plan), action["cornerChoices"])
    except ValueError:
        return []
    if verified != turn["plan"]:
        return []
    turn.update(plan=verified, user=saved["corner"]["feedback"], source="example")
    return [*turns, turn]


def load_room(data):
    sample_id = data.get("sample") if "raw" not in data else None
    raw = catalog.load_sample(sample_id) if "raw" not in data else data["raw"]
    if not isinstance(raw, dict):
        raise ValueError("请选择 InGeminiData 或含 room_data 的 JSON 对象。")
    room = geometry.parse_room(raw, data.get("index", 0))
    replay = data.get("example")
    example = []
    if sample_id and replay == "corners":
        example = corner_example(room)
    elif sample_id and (replay is True or replay == "services"):
        example = compact_example(room, replay == "services")
        if not example and replay == "services":
            example = corner_example(room)[:3]
    result = example[0] if example else first_turn(room, sample_id)
    token = secrets.token_urlsafe(16)
    with lock:
        rooms[token] = room
        while len(rooms) > 100:
            rooms.popitem(last=False)
    return dict(token=token, room=room, result=result, example=example,
                smallKitchen=planner.is_small_kitchen(room))


def dispatch(route, data):
    if route == "/api/room":
        return load_room(data)
    token = data.get("token")
    with lock:
        if not isinstance(token, str) or token not in rooms:
            raise ValueError("服务已重启或户型已过期，请重新载入户型。")
        rooms.move_to_end(token)
        room = rooms[token]
    selection = data.get("bands")
    fridge_mode = data.get("fridgeMode", "auto")
    if route == "/api/plan":
        if data.get("localItems") is True:
            plan = planner.local_items(room, selection, fridge_mode=fridge_mode)
        else:
            plan = planner.make_plan(room, selection, fridge_mode=fridge_mode)
        return dict(plan=plan)
    # Reconstruct the previous choice independently. The user may have just switched modes.
    current = planner.make_plan(room, selection, data.get("placements")) if selection else None
    if not active.acquire(blocking=False):
        raise agent.AgentError("已有两个请求处理中，请稍候再试。")
    try:
        return agent.run_turn(room, data.get("stage"), data.get("feedback"), current, data.get("history"),
                              fridge_mode=fridge_mode, provider=data.get("provider", agent.DEFAULT_PROVIDER),
                              service_choices=data.get("serviceChoices"), corner_choices=data.get("cornerChoices"))
    finally:
        active.release()


class Handler(BaseHTTPRequestHandler):
    def _send(self, status, content, mime="application/json"):
        if mime == "application/json":
            content = agent.compact(content).encode("utf-8")
        self.send_response(status)
        self.send_header("Content-Type", mime + "; charset=utf-8")
        self.send_header("Content-Length", str(len(content)))
        self.send_header("Cache-Control", "no-store")
        self.send_header("X-Content-Type-Options", "nosniff")
        self.send_header("Referrer-Policy", "no-referrer")
        self.send_header("Content-Security-Policy", "default-src 'self'; img-src 'self' blob: data:; style-src 'self' 'unsafe-inline'; frame-ancestors 'none'; base-uri 'none'; object-src 'none'")
        self.end_headers()
        self.wfile.write(content)

    def _local(self):
        addr = self.headers.get("Host", "")
        hosts = {f"localhost:{self.server.server_port}", f"127.0.0.1:{self.server.server_port}"}
        return addr in hosts and self.headers.get("Origin", "http://" + addr) == "http://" + addr

    def do_GET(self):
        if not self._local():
            return self._send(403, {"error": "仅限本机访问"})
        path = urlsplit(self.path).path
        if path == "/api/catalog":
            providers = agent.provider_status()
            return self._send(200, dict(samples=catalog.samples(), model=agent.MODEL, astraModel=agent.ASTRA_MODEL,
                                        effort="max", providers=providers, defaultProvider=agent.DEFAULT_PROVIDER,
                                        configured=any(providers.values())))
        filename = "index.html" if path == "/" else path[1:]
        if filename in FILES:
            return self._send(200, (PUBLIC / filename).read_bytes(), FILES[filename])
        self._send(404, {"error": "资源不存在"})

    def do_POST(self):
        if not self._local() or self.headers.get_content_type() != "application/json":
            return self._send(403, {"error": "请从本地页面提交 JSON 请求。"})
        if self.path not in ("/api/room", "/api/plan", "/api/agent"):
            return self._send(404, {"error": "接口不存在"})
        try:
            size = int(self.headers.get("Content-Length", "0"))
            if not 0 < size <= 16 * 1024 * 1024:
                return self._send(413, {"error": "输入内容为空或超过 16 MB。"})
            body = json.loads(self.rfile.read(size))
            if not isinstance(body, dict):
                raise ValueError("请求格式不正确")
            result = dispatch(self.path, body)
            self._send(200, result)
        except agent.AgentError as exc:
            self._send(502, {"error": str(exc)})
        except (json.JSONDecodeError, UnicodeError, RecursionError):
            self._send(400, {"error": "无法解析 JSON，请检查输入格式或编码。"})
        except ValueError as exc:
            self._send(400, {"error": str(exc)[:380]})
        except (TypeError, KeyError, AttributeError, OverflowError, IndexError, ShapelyError):
            self._send(400, {"error": "输入的厨房轮廓、设备或门窗数据无效。"})
        except (ConnectionError, TimeoutError):
            return
        except Exception as exc:
            print("Request failed:", type(exc).__name__, flush=True)
            self._send(500, {"error": "布局处理失败，原方案已保留。"})


def serve(open_browser=False):
    url = f"http://127.0.0.1:{PORT}/"
    with ThreadingHTTPServer(("127.0.0.1", PORT), Handler) as server:
        print(f"Kitchen Layout Agent  {url}  {agent.MODEL} / max  |  {agent.ASTRA_MODEL} / relay", flush=True)
        if open_browser:
            webbrowser.open(url)
        try:
            server.serve_forever()
        except KeyboardInterrupt:
            pass


if __name__ == "__main__":
    import sys
    serve("--open" in sys.argv)
