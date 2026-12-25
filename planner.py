"""沿墙布置带与厨房设备的二维校验、预览与候选。距离均以原始带起点为零，单位 mm。"""
from dataclasses import dataclass
from itertools import combinations
import math

import numpy as np
import shapely
from shapely.geometry import LineString, Polygon


NAMES = {"fridge": "冰箱", "sink": "水槽", "cooktop": "灶台"}
ESSENTIAL = ("sink", "cooktop")
DEFAULT_WIDTH = {"fridge": 800, "sink": 800, "cooktop": 800}
FRONT = 800
MIN_BAND = 500
EPS = 0.01


def is_small_kitchen(room):
    """Use the original contour in mm². The displayed area rounds to two decimals."""
    return Polygon(room["outline"]).area < 5_000_000


def fridge_policy(room, fridge_mode="auto"):
    if fridge_mode not in ("auto", "omit", "required"):
        raise ValueError("冰箱模式仅支持 auto、omit 或 required")
    if not is_small_kitchen(room):
        if fridge_mode == "omit":
            raise ValueError("仅净面积小于 5 m² 的厨房可不放冰箱")
        return "required"
    return "optional" if fridge_mode == "auto" else fridge_mode


def dimensions(room):
    sizes = {}
    for kind in NAMES:
        p = room.get("preferences", {}).get(kind) or {}
        width = p.get("width") or DEFAULT_WIDTH[kind]
        minimum = min(width, p.get("minWidth") or 600)
        sizes[kind] = dict(width=width, depth=p.get("depth") or 600, minWidth=minimum)
    return sizes


def _number(n, label):
    if type(n) not in (int, float) or not -1e8 < n < 1e8:
        raise ValueError(f"{label}必须是有效的毫米数")
    return n


def _dot(a, b):
    return a[0] * b[0] + a[1] * b[1]


def _project(p, origin, direction):
    return _dot((p[0] - origin[0], p[1] - origin[1]), direction)


class _Band:
    def __init__(self, source, trim):
        self.id = source["id"]
        self.side = source["side"]
        self.origin = source["start"]
        self.normal = source["normal"]
        self.depth = source["depth"]
        self.windows = source.get("windowRanges", [])
        dx, dz = (t - s for s, t in zip(self.origin, source["end"]))
        length = math.hypot(dx, dz)
        self.axis = dx / length, dz / length
        limit = source["length"]
        self.start = _number(trim.get("start", 0), f"{self.id} 起点")
        self.end = _number(trim.get("end", limit), f"{self.id} 终点")
        if not 0 <= self.start < self.end <= limit or self.end - self.start < MIN_BAND:
            raise ValueError(f"{self.id} 带起止范围为 0～{limit} mm，需保留至少 {MIN_BAND} mm")
        self.poly = self.box(self.start, self.end, self.depth)

    def point(self, offset, depth=0):
        return tuple(o + a * offset + n * depth for o, a, n in zip(self.origin, self.axis, self.normal))

    def box(self, start, end, depth):
        return Polygon([self.point(start), self.point(end), self.point(end, depth), self.point(start, depth)])

    def interval(self, points):
        offsets = [_project(p, self.origin, self.axis) for p in points]
        return min(offsets), max(offsets)

    def describe(self):
        return dict(id=self.id, side=self.side, start=self.start, end=self.end,
                    length=round(self.end - self.start, 3), depth=self.depth,
                    polygon=_coords(self.poly), normal=self.normal)


def _coords(poly):
    return [[round(x, 3), round(z, 3)] for x, z in list(poly.exterior.coords)[:-1]]


def _parts(geom):
    if geom.geom_type == "Polygon" and geom.area > 1:
        yield geom
    elif hasattr(geom, "geoms"):
        for part in geom.geoms:
            yield from _parts(part)


def _shape(bands):
    if len(bands) == 1:
        return "一字型"
    pairs = list(combinations(bands, 2))
    if all(_dot(a.normal, b.normal) > 0.999 and abs(_project(b.origin, a.origin, a.normal)) < 2
           for a, b in pairs):
        return "一字型"
    corners = sum(abs(_dot(a.normal, b.normal)) < 0.15 and a.poly.distance(b.poly) < 2 for a, b in pairs)
    opposite = any(_dot(a.normal, b.normal) < -0.98 for a, b in pairs)
    if len(bands) == 2:
        if corners:
            return "L 型"
        if opposite:
            return "双排型"
    if len(bands) == 3 and corners == 2 and opposite:
        return "U 型"
    return "组合型"


def _check_pairs(bands):
    for a, b in combinations(bands, 2):
        alignment = _dot(a.normal, b.normal)
        if alignment < -0.98:
            lo, hi = a.interval(b.poly.exterior.coords)
            if min(a.end, hi) - max(a.start, lo) > EPS:
                distance = _project(b.origin, a.origin, a.normal)
                clearance = distance - a.depth - b.depth
                if 0 < distance and clearance < FRONT - EPS:
                    raise ValueError(f"{a.id}、{b.id} 对排通道仅 {round(clearance)} mm，"
                                     f"至少留 {FRONT} mm，请取消一条或将两条错开")
        if abs(alignment) > 0.98 and a.poly.intersection(b.poly).area > 1:
            raise ValueError(f"{a.id}、{b.id} 两条平行布置带重叠，请缩短或取消一条")
        if a.poly.intersection(b.poly).area >= min(a.poly.area, b.poly.area) - 1:
            raise ValueError(f"{a.id}、{b.id} 在转角完全重合，请延长较短的带或取消一条")


def _subtract(spans, lo, hi):
    kept = []
    for start, end in spans:
        if lo > start:
            kept.append((start, min(end, lo)))
        if hi < end:
            kept.append((max(start, hi), end))
    return kept


class _Room:
    def __init__(self, room, fridge_mode="auto"):
        self.policy = fridge_policy(room, fridge_mode)
        self.required = tuple(NAMES) if self.policy == "required" else ESSENTIAL
        self.equipment = "冰箱、水槽和灶台" if self.policy == "required" else "水槽和灶台"
        self.sources = {b["id"]: b for b in room["bands"]}
        self.sizes = dimensions(room)
        # 允许轮廓和候选带坐标序列化时的亚毫米舍入误差。
        self.inside = Polygon(room["outline"]).buffer(0.5, join_style=2)
        doors = room.get("doors", [])
        sweeps = [d["sweep"] for d in doors if d.get("sweep")]
        self.fixed = [Polygon(p).buffer(-0.5) for p in room.get("obstacles", []) if p not in sweeps]
        self.avoid = self.fixed + [Polygon(p).buffer(-0.5) for p in sweeps]
        self.entries = [LineString(d["line"]) for d in doors]
        self.windows = [LineString(w["line"]) for w in room.get("windows", [])]
        self.utilities = room.get("utilities", [])

    def select(self, selection):
        if not isinstance(selection, list) or not selection:
            raise ValueError("请至少选择一条布置带")
        bands = {}
        for trim in selection:
            if not isinstance(trim, dict) or not isinstance(trim.get("id"), str):
                raise ValueError('布置带格式应为 {"id":"A","start":0,"end":2000}')
            key = trim["id"]
            if key not in self.sources:
                raise ValueError(f"未知布置带，可用编号为 {'、'.join(self.sources)}")
            if key in bands:
                raise ValueError(f"{key} 带重复，每条只可使用一次")
            b = _Band(self.sources[key], trim)
            if not self.inside.covers(b.poly) or any(b.poly.intersection(p).area > 1 for p in self.avoid):
                raise ValueError(f"{key} 带超出房间或遮挡门、固定障碍，请缩短或改选其他带")
            bands[key] = b
        _check_pairs(bands.values())
        return bands

    def free(self, kind, band, bands):
        """将工作区内的阻挡物投影回墙面，得到能够完整容纳设备的连续段。"""
        depth = self.sizes[kind]["depth"]
        body = band.box(band.start, band.end, depth)
        work = band.box(band.start, band.end, depth + FRONT)
        blocked = [work.difference(self.inside)]
        blocked.extend(work.intersection(other.poly) for other in bands.values() if other != band)
        blocked.extend(work.intersection(p) for p in self.fixed)
        blocked.extend(body.intersection(p) for p in self.avoid)
        spans = [(band.start, band.end)]
        for geom in blocked:
            for part in _parts(geom):
                spans = _subtract(spans, *band.interval(part.exterior.coords))
        if kind != "sink":
            for lo, hi in band.windows:
                spans = _subtract(spans, lo, hi)
            # 侧贴窗时为灶台留 50 mm，避免仅靠背墙窗投影漏掉邻墙窗。
            for line in self.windows:
                if line.distance(body) < 50:
                    lo, hi = band.interval(line.coords)
                    margin = 50 if kind == "cooktop" and hi - lo < 50 else 0
                    if hi - lo + 2 * margin > EPS:
                        spans = _subtract(spans, lo - margin, hi + margin)
        return [(lo, hi) for lo, hi in spans if hi - lo + EPS >= self.sizes[kind]["minWidth"]]


@dataclass
class _Item:
    kind: str
    band: _Band
    offset: float
    width: float
    depth: float

    def __post_init__(self):
        self.body = self.band.box(self.offset, self.offset + self.width, self.depth)
        self.work = self.band.box(self.offset, self.offset + self.width, self.depth + FRONT)
        self.center = self.band.point(self.offset + self.width / 2, self.depth / 2)

    def placement(self):
        return dict(band=self.band.id, offset=self.offset, width=self.width)

    def describe(self):
        return dict(type=self.kind, name=NAMES[self.kind], depth=self.depth, polygon=_coords(self.body),
                    normal=self.band.normal, **self.placement())


def _place(scene, bands, kind, placement):
    name = NAMES[kind]
    if not isinstance(placement, dict) or not isinstance(placement.get("band"), str):
        raise ValueError(f"{name}缺少布置带 band")
    key = placement["band"]
    if key not in bands:
        raise ValueError(f"{name}只能放在已选的 {'、'.join(bands)} 带上")
    band = bands[key]
    spec = scene.sizes[kind]
    start = _number(placement.get("offset"), f"{name}起始位置 offset")
    width = _number(placement.get("width", spec["width"]), f"{name}宽度")
    if not spec["minWidth"] <= width <= spec["width"]:
        raise ValueError(f"{name}宽度需在 {spec['minWidth']}～{spec['width']} mm 之间")
    spans = scene.free(kind, band, bands)
    allowed = [(lo, hi - width) for lo, hi in spans if hi - lo + EPS >= width]
    if not any(lo - EPS <= start <= hi + EPS for lo, hi in allowed):
        ranges = "、".join(f"{lo:.1f}～{hi:.1f}" for lo, hi in allowed)
        hint = f"可选 offset 为 {ranges} mm" if ranges else "请换带或检查设备宽度"
        raise ValueError(f"{name}在 {key} 带超界或受阻，需避开转角、门窗并留 {FRONT} mm 前方空间，{hint}")
    return _Item(kind, band, start, width, spec["depth"])


def _check_items(items):
    warnings = []
    for a, b in combinations(items, 2):
        distance = a.body.distance(b.body)
        names = f"{NAMES[a.kind]}和{NAMES[b.kind]}"
        if a.body.intersection(b.body).area > 1:
            raise ValueError(f"{names}重叠，请调整 offset 或换带")
        if a.work.intersection(b.body).area > 1 or b.work.intersection(a.body).area > 1:
            raise ValueError(f"{names}阻挡操作区，前方需留 {FRONT} mm")
        if {a.kind, b.kind} == {"sink", "cooktop"}:
            if distance <= 80:
                raise ValueError("水槽与灶台边缘间隔需大于 80 mm，建议在中间留备餐区")
            if distance < 400:
                warnings.append("水槽与灶台间距不足 400 mm，备餐空间偏紧。")
        if {a.kind, b.kind} == {"fridge", "cooktop"} and distance < 300:
            warnings.append("冰箱与灶台间距不足 300 mm，建议拉开距离。")
    return warnings


def _plan(scene, bands, placements=None):
    items = []
    warnings = []
    if placements is not None:
        if not isinstance(placements, dict) or not set(ESSENTIAL) <= placements.keys() <= NAMES.keys():
            raise ValueError("设备方案必须包含 sink 和 cooktop，其他设备仅支持 fridge")
        if scene.policy == "required" and "fridge" not in placements:
            raise ValueError("当前方案必须同时放置冰箱 fridge、水槽 sink 和灶台 cooktop")
        if scene.policy == "omit" and "fridge" in placements:
            raise ValueError("已选择不放冰箱，请省略 fridge，仅提供 sink 和 cooktop")
        items = [_place(scene, bands, k, placements[k]) for k in NAMES if k in placements]
        warnings = _check_items(items)
        for item in items:
            if item.width < scene.sizes[item.kind]["width"]:
                warnings.append(f"{NAMES[item.kind]}已按紧凑尺寸预留 {item.width} mm，需核实实际型号。")
    elif sum(b.end - b.start for b in bands.values()) < sum(scene.sizes[k]["minWidth"] for k in scene.required):
        warnings.append(f"当前布置带总长不足以容纳{scene.equipment}，请延长或加选墙面。")
    return dict(bands=[b.describe() for b in bands.values()], items=[item.describe() for item in items],
                shape=_shape(bands.values()), warnings=warnings)


def make_plan(room, selection, placements=None, *, fridge_mode="auto"):
    """仅校验指定的位置。模型可沿可用带自由选择 offset，无须命中本地候选点。"""
    scene = _Room(room, fridge_mode)
    return _plan(scene, scene.select(selection), placements)


def _anchors(band, lo, hi, width, widths):
    """Use exact ends, adjacent modules and window centers, plus a sparse interior grid."""
    last = hi - width
    if last < lo - EPS:
        return []
    anchors = {lo, last, (lo + last) / 2}
    for w in widths.values():
        anchors.update((lo + w, last - w))
    for start, end in band.windows:
        anchors.add((start + end - width) / 2)
    step = max(200, math.ceil((last - lo) / 12 / 100) * 100)
    anchors.update(range(math.ceil(lo / step) * step, math.floor(last) + 1, step))
    return sorted({round(x, 3) for x in anchors if lo - EPS <= x <= last + EPS})


def _priority(scene, item, lo, hi):
    """Local preferences rank legal suggestions only. They never override a model decision."""
    center = item.offset + item.width / 2
    edge = min(item.offset - lo, hi - item.offset - item.width)
    if item.kind == "fridge":
        to_entry = min((line.distance(item.body) for line in scene.entries), default=0)
        return 4 * math.exp(-edge / 100) - to_entry / 900
    score = min(1, edge / 300)
    if item.kind == "sink":
        # A corner may prevent centering the sink under a window. In that
        # case favor the usable overlap instead of ignoring daylight.
        daylight = 0
        for a, b in item.band.windows:
            overlap = min(item.offset + item.width, b) - max(item.offset, a)
            daylight = max(daylight, 7 * overlap / item.width)
            if a <= center <= b:
                daylight = max(daylight, 9 - abs((a + b) / 2 - center) / 160)
        score += daylight
    tokens = ("水", "waste", "water") if item.kind == "sink" else ("烟", "气", "flue", "gas")
    near = [math.dist(item.center, u["point"]) for u in scene.utilities
            if any(t in u["name"].lower() for t in tokens)]
    if near:
        score -= min(near) / 500
    return score


def _pair_scores(left, right):
    """Evaluate all pairs once. A deeper fridge can invalidate a nominal 800 mm aisle."""
    a = np.array([v.body for v in left])[:, None]
    b = np.array([v.body for v in right])[None, :]
    aw = np.array([v.work for v in left])[:, None]
    bw = np.array([v.work for v in right])[None, :]
    conflicts = shapely.intersects(aw, shapely.buffer(b, -0.001))
    conflicts |= shapely.intersects(bw, shapely.buffer(a, -0.001))
    gap = shapely.distance(a, b)
    if left[0].kind == "sink" and right[0].kind == "cooktop":
        conflicts |= gap <= 80
        score = -np.maximum(650 - gap, 0) / 120 - np.maximum(gap - 1150, 0) / 550
    elif right[0].kind == "cooktop":
        score = -np.maximum(350 - gap, 0) / 65
    else:
        score = -np.abs(gap - 850) / 900
    return np.where(conflicts, -np.inf, score)


def _suggest(scene, bands, spans, widths, count):
    groups, ratings = [], []
    for kind, width in widths.items():
        choices = []
        for key, band in bands.items():
            for lo, hi in spans[kind, key]:
                for x in _anchors(band, lo, hi, width, widths):
                    item = _Item(kind, band, x, width, scene.sizes[kind]["depth"])
                    choices.append((_priority(scene, item, lo, hi), item))
        if not choices:
            return []
        choices.sort(key=lambda pair: -pair[0])
        groups.append([item for _, item in choices[:48]])
        ratings.append(np.array([value for value, _ in choices[:48]]))
    # Broadcast each appliance's rating and each pair's clearance across the
    # 2-D (sink, cooktop) or 3-D (fridge, sink, cooktop) placement grid.
    scores = np.zeros(tuple(len(g) for g in groups))
    axes = range(len(groups))
    for i in axes:
        scores += ratings[i].reshape(tuple(-1 if d == i else 1 for d in axes))
    for i, j in combinations(axes, 2):
        pair = _pair_scores(groups[i], groups[j])
        scores += pair.reshape(tuple(len(groups[d]) if d in (i, j) else 1 for d in axes))
    result = []
    for _ in range(count):
        indices = np.unravel_index(np.argmax(scores), scores.shape)
        if not np.isfinite(scores[indices]):
            break
        items = [group[i] for group, i in zip(groups, indices)]
        result.append({v.kind: v.placement() for v in items})
        # Spread suggestions across walls and positions instead of returning near duplicates.
        scores[indices] = -np.inf
        for axis, (group, chosen) in enumerate(zip(groups, items)):
            penalty = np.array([0 if v.band != chosen.band else 1 + 2 * math.exp(
                -abs(v.offset - chosen.offset) / 650) for v in group])
            scores -= penalty.reshape(tuple(-1 if i == axis else 1 for i in axes))
    return result


def _candidates(scene, bands, spans, kinds, count):
    if any(not any(spans[k, key] for key in bands) for k in kinds):
        return []
    variable = [k for k in kinds if scene.sizes[k]["minWidth"] < scene.sizes[k]["width"]]
    # Only change a dimension if all layouts with fewer changes failed.
    for n in range(len(variable) + 1):
        for narrow in combinations(variable, n):
            widths = {k: scene.sizes[k]["minWidth" if k in narrow else "width"] for k in kinds}
            results = _suggest(scene, bands, spans, widths, count)
            if results:
                return results
    return []


def _options(scene, bands, count=8):
    kinds = ESSENTIAL if scene.policy == "omit" else tuple(NAMES)
    spans = {(k, key): scene.free(k, b, bands) for k in kinds for key, b in bands.items()}
    full = _candidates(scene, bands, spans, kinds, count)
    if scene.policy != "optional":
        return full
    pair = _candidates(scene, bands, spans, ESSENTIAL, count)
    if not full or not pair:
        return full or pair

    # Keep both choices visible to the model. Prefer a full-size sink and
    # cooktop if adding a fridge requires shrinking units or crowds the hob.
    standard_pair = all(v["width"] == scene.sizes[k]["width"] for k, v in pair[0].items())
    first, second = full, pair
    if standard_pair and _plan(scene, bands, full[0])["warnings"]:
        first, second = pair, full
    return (first[:4] + second + first[4:])[:count]


def options(room, selection, *, fridge_mode="auto"):
    """Return up to eight complete, directly usable placement dictionaries."""
    scene = _Room(room, fridge_mode)
    return _options(scene, scene.select(selection))


def local_items(room, selection, *, fridge_mode="auto"):
    scene = _Room(room, fridge_mode)
    bands = scene.select(selection)
    suggestions = _options(scene, bands, 1)
    if not suggestions:
        raise ValueError(f"在当前布置带上未找到同时容纳{scene.equipment}的方案，请延长布置带或增选无窗墙面")
    return _plan(scene, bands, suggestions[0])


def preview(room, *, fridge_mode="auto"):
    """Try practical one-, two- and three-wall layouts, preferring useful connected worktop."""
    scene = _Room(room, fridge_mode)
    runs = []
    for key in scene.sources:
        try:
            runs.append(scene.select([{"id": key}])[key])
        except ValueError:
            continue
    if not runs:
        raise ValueError("未找到可用布置带，请检查厨房轮廓和门洞")
    shortlist = sorted(runs, key=lambda b: b.end, reverse=True)[:8]
    ranked = []
    for n in range(1, min(3, len(shortlist)) + 1):
        for group in combinations(shortlist, n):
            try:
                _check_pairs(group)
            except ValueError:
                continue
            usable = [b.poly.area / b.depth - sum(b.poly.intersection(o.poly).area / b.depth
                      for o in group if o != b) for b in group]
            if min(usable) < MIN_BAND - EPS:
                continue
            bonus = {"L 型": 750, "双排型": 200, "U 型": 900, "组合型": -800}.get(_shape(group), 0)
            score = sum(usable) + bonus + 1200 * any(b.windows for b in group)
            order = sorted(group, key=lambda b: (len(b.id), b.id))
            ranked.append((score, {b.id: b for b in order}))
    ranked.sort(key=lambda pair: -pair[0])
    if not ranked:
        raise ValueError("没有足够长的布置带")
    for _, bands in ranked[:16]:
        if _options(scene, bands, 1):
            return _plan(scene, bands)
    plan = _plan(scene, ranked[0][1])
    if not plan["warnings"]:
        plan["warnings"].append(f"当前布置带未找到合适的{scene.equipment}位置，可尝试更换或调整墙面。")
    return plan
