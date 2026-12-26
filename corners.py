"""从已确认布置带的实际交集生成左右封板转角矮柜候选，模型只选择编号。"""
from copy import deepcopy
from itertools import combinations
import math

from shapely.geometry import Polygon

from geometry import DEPTH
from planner import FRONT
import services

EPS = 0.01
MIN_OPEN = 300  # 从封板末端量至柜体末端，恰好 300 mm 可以独立成柜
MAX_NORMAL = 1200
FRONT_PROXIMITY = 100
CODES = {
    None: ("B005379", "B004950"),
    "sink": ("B005423", "B004951"),
    "cooktop": ("B005424", "B005201"),
}


def _points(poly):
    return [[round(x, 4), round(z, 4)] for x, z in list(poly.exterior.coords)[:-1]]


def _overlap(a, b):
    return a.intersects(b) and a.intersection(b).area > 1


class _Run:
    """以已裁剪带的后沿为局部坐标轴，不假设带方向与图纸坐标轴一致。"""
    def __init__(self, band):
        self.key = band["id"]
        self.poly = Polygon(band["polygon"])
        self.start, end, front = band["polygon"][:3]
        self.length = math.dist(self.start, end)
        self.depth = math.dist(end, front)
        self.u = tuple((b-a)/self.length for a, b in zip(self.start, end))
        self.n = tuple((b-a)/self.depth for a, b in zip(end, front))

    def point(self, t, d):
        return [round(x + u*t + n*d, 4) for x, u, n in zip(self.start, self.u, self.n)]

    def box(self, lo, hi, depth, rear=0):
        return Polygon([self.point(lo, rear), self.point(hi, rear), self.point(hi, depth), self.point(lo, depth)])

    def span(self, poly, *, across=False):
        axis = self.n if across else self.u
        ts = [(x-self.start[0])*axis[0] + (z-self.start[1])*axis[1] for x, z in poly.exterior.coords]
        return min(ts), max(ts)


class _Layout:
    def __init__(self, room, plan):
        self.runs = [_Run(b) for b in sorted(plan["bands"], key=lambda b: b["id"])]
        self.floor = Polygon(room["outline"]).buffer(EPS, join_style=2)
        self.prefs = room.get("preferences", {})
        self.items = [(i, Polygon(i["polygon"])) for i in plan.get("items", [])]
        self.fixed = [Polygon(p) for p in room.get("obstacles", []) + room.get("applianceCabinets", [])]
        self.fixed.extend(Polygon(d["sweep"]) for d in room.get("doors", []) if d.get("sweep"))
        self.pipes = []
        for part in plan.get("services", room.get("fixedServices", [])):
            kind = part["type"]
            spec = room.get("serviceSizes", {}).get(kind, {})
            self.pipes.append((part.get("name", kind), services._shape({**spec, **part})))

    def proposals(self, key, host, adjacent, joint):
        """交集给出遮挡长度，沿所属带延伸到可开门区。每次只占一个封板端。"""
        lo, hi = host.span(joint)
        bottom, top = host.span(joint, across=True)
        partial = joint.area < host.depth*adjacent.depth - 1
        # 从交集靠近带端的一边向带内延伸，换另一条带再试另一面柜门。
        direction = 1 if lo < host.length - hi else -1
        anchor = lo if direction == 1 else hi
        room_width = host.length - anchor if direction == 1 else anchor
        blocked = hi - lo
        # 微斜的邻带可能在柜门前方比在交集内多遮住几毫米。
        front = host.box(0, host.length, host.depth + FRONT, host.depth).intersection(adjacent.poly)
        if front.area > 1:
            edge = host.span(front)[1 if direction == 1 else 0]
            blocked = max(blocked, direction*(edge - anchor))

        # 人在室内面朝墙，右手方向为 (-nz, nx)，封板在延伸方向的反侧。
        right = -direction * (-host.n[1]*host.u[0] + host.n[0]*host.u[1]) > 0
        panel = "right" if right else "left"
        pref = self.prefs.get("corner" + panel.title(), self.prefs.get("corner", {}))
        cabinet_depth = min(host.depth, pref.get("depth", DEPTH))
        minimum = pref.get("minWidth", 600)
        maximum = min(pref.get("maxWidth", MAX_NORMAL), MAX_NORMAL)
        nominal = min(max(pref.get("width", 1000), minimum), maximum)
        limit = room_width
        neighbor = None
        for item, poly in self.items:
            if item.get("band") != host.key:
                continue
            start, end = sorted(direction*(t-anchor) for t in host.span(poly))
            if end <= EPS or start >= limit:
                continue
            limit = start
            neighbor = item, end

        # 旧引擎的小阴角可用一只 600 柜。封板只占实际投影，余下部分仍可开门。
        choices = []
        extension = round(limit - blocked, 3)
        if extension < MIN_OPEN:
            # 仅可吸收同带紧邻的水槽或灶台，不能跨过冰箱去找更远的设备。
            if neighbor is None or extension < -EPS:
                return
            item, end = neighbor
            if item["type"] not in ("sink", "cooktop"):
                return
            choices.append((end, item["type"], max(cabinet_depth, item["depth"])))
        else:
            widths = []
            if partial:
                widths.append(min(limit, maximum, max(DEPTH, blocked + MIN_OPEN)))
            standard = min(limit, nominal)
            if standard >= minimum - EPS:
                widths.append(standard)
            compact = max(minimum, blocked + MIN_OPEN)
            if compact <= min(limit, maximum) and all(abs(w - compact) > 1 for w in widths):
                widths.append(compact)
            choices = [(w, None, cabinet_depth) for w in dict.fromkeys(widths)]
        for width, merge, depth in choices:
            if round(width - blocked, 3) < MIN_OPEN or width > room_width + EPS:
                continue
            a, b = sorted((anchor, anchor + direction*width))
            cut = anchor + direction*blocked
            door_start, door_end = sorted((cut, anchor + direction*width))
            body = host.box(a, b, depth)
            usable = host.box(door_start, door_end, depth)
            access = host.box(door_start, door_end, depth + FRONT, depth)
            if not host.poly.buffer(EPS, join_style=2).covers(body) or not self.floor.covers(access):
                continue
            # 原引擎只把柜前检测区内紧贴柜体的遮挡算作封板。远处的门区
            # 可和通道共用，柜体自身仍必须完全避开门区和所有障碍。
            def blocks_front(p):
                return body.distance(p) <= FRONT_PROXIMITY + 1 and _overlap(access, p)

            if any(_overlap(body, p) or blocks_front(p) for p in self.fixed):
                continue
            if any(blocks_front(band.poly) or (band != adjacent and _overlap(body, band.poly))
                   for band in self.runs if band != host):
                continue
            if any(blocks_front(p) or (_overlap(body, p) and
                    not (merge and it["type"] == merge and it.get("band") == host.key))
                   for it, p in self.items):
                continue
            # 封板区允许为已有管线留缺口，不能把它们计入可用储物区或挡住柜门。
            if any(_overlap(usable, p) or blocks_front(p) for _, p in self.pipes):
                continue
            reservations = [(name, body.intersection(p)) for name, p in self.pipes if _overlap(body, p)]
            name = ("右" if right else "左") + "封板转角" + {None: "", "sink": "水槽", "cooktop": "灶具"}[merge] + "矮柜"
            yield dict(id=key, type="corner_base_cabinet", name=name, panel=panel,
                       bimcode=CODES[merge][right], band=host.key, bandIds=sorted((host.key, adjacent.key)),
                       normal=list(host.n), polygon=_points(body), junction=_points(joint), partial=partial,
                       junctionSize=[round(hi-lo, 3), round(top-bottom, 3)], mergedWith=merge,
                       **({"extensionBeforeMerge": max(0, extension)} if merge else {}),
                       remainingWidth=round(max(0, limit-width), 3) if not merge else None,
                       width=round(width, 3), depth=round(depth, 3), height=pref.get("height", 800),
                       panelWidth=round(blocked, 3), openingWidth=round(width-blocked, 3),
                       panelLine=[host.point(anchor, depth), host.point(cut, depth)],
                       doorLine=[host.point(cut, depth), host.point(anchor+direction*width, depth)],
                       reservedServices=[n for n, _ in reservations],
                       cutouts=[_points(p) for _, p in reservations if p.geom_type == "Polygon"])


def _capacity(groups):
    """计算互不冲突的转角数上限，不代替模型选方向。"""
    best = 0

    def visit(index, occupied):
        nonlocal best
        if len(occupied) + len(groups) - index <= best:
            return
        if index == len(groups):
            best = len(occupied)
            return
        for slot in groups[index]:
            if not occupied.intersection(slot["conflicts"]):
                visit(index+1, occupied | {slot["id"]})
        visit(index+1, occupied)

    visit(0, set())
    return best


def catalog(room, plan):
    site = _Layout(room, plan)
    options, warnings = {}, []
    for a, b in combinations(site.runs, 2):
        joint = a.poly.intersection(b.poly)
        if joint.area <= 1:
            continue
        key = "C" + str(len(options)+1)
        slots = options[key] = []
        label = f"{key}（{a.key}×{b.key}）"
        if abs(sum(x*y for x, y in zip(a.u, b.u))) > math.sin(math.radians(2)):
            warnings.append(f"{label} 两带夹角超出直角柜适用范围，需复核异形柜。")
            continue
        for host, other in ((a, b), (b, a)):
            for cabinet in site.proposals(key, host, other, joint):
                slots.append(dict(id=f"{key}-{len(slots)+1}", cabinet=cabinet, conflicts=[]))
        if not slots:
            warnings.append(f"{label} 未找到可用封板方向。独立柜净伸出至少 300 mm，短段须能并入同带水槽或灶台，请核对设备、管线和柜前空间。")
    if not options:
        warnings.append("已选布置带之间没有面积交集，无需填充转角矮柜。")
    for left, right in combinations(options.values(), 2):
        for x in left:
            for y in right:
                a, b = x["cabinet"], y["cabinet"]
                if _overlap(Polygon(a["polygon"]), Polygon(b["polygon"])) or (
                        a["mergedWith"] and a["mergedWith"] == b["mergedWith"]):
                    x["conflicts"].append(y["id"])
                    y["conflicts"].append(x["id"])
    return dict(options=options, maxCorners=_capacity([s for s in options.values() if s]), warnings=warnings,
                separateCooktop=site.prefs.get("separateCooktop", False))


def context(catalog):
    fields = ("bandIds", "band", "name", "width", "panelWidth", "openingWidth", "partial",
              "junctionSize", "mergedWith", "extensionBeforeMerge", "remainingWidth", "reservedServices")
    return dict(maxCorners=catalog["maxCorners"], constraints=catalog["warnings"],
                options={key: [dict(id=s["id"], conflicts=s["conflicts"],
                                    **{k: s["cabinet"][k] for k in fields if k in s["cabinet"]}) for s in slots]
                         for key, slots in catalog["options"].items()})


def apply(plan, catalog, selection):
    if not isinstance(selection, dict) or not selection.keys() <= catalog["options"].keys():
        raise ValueError("cornerChoices 只能包含本轮转角编号")
    placed, chosen = [], {}
    warnings = list(plan.get("warnings", [])) + catalog["warnings"]
    for key, slots in catalog["options"].items():
        if key not in selection:
            if slots:
                warnings.append(f"{key} 与其余转角柜争用柜位，暂未填充。")
            continue
        slot = next((s for s in slots if s["id"] == selection[key]), None)
        if slot is None:
            raise ValueError(f"{key} 的方案编号无效，请从该角候选中选择")
        if any(code in slot["conflicts"] for code in chosen.values()):
            raise ValueError(f"{slot['id']} 与另一转角柜占位冲突，请更换方向或缩短柜体")
        chosen[key] = slot["id"]
        if catalog.get("separateCooktop") and slot["cabinet"]["mergedWith"] == "cooktop":
            warnings.append(f"{key} 涉及集成灶或高机身灶具，仅合并平面占位，需复核设备型号和柜体适配性。")
        placed.append(deepcopy(slot["cabinet"]))
    if len(placed) != catalog["maxCorners"]:
        raise ValueError(f"请填充 {catalog['maxCorners']} 处互不冲突的转角")
    return {**plan, "cornerChoices": chosen, "cornerCabinets": placed,
            "warnings": list(dict.fromkeys(warnings))}
