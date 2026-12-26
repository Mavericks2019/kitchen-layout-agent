"""管线概念占位。枚举可供模型选择的局部位置，最终落点必须由调用者指定。"""
from copy import deepcopy
from dataclasses import dataclass
from itertools import combinations, product
import math

from shapely import prepare
from shapely.geometry import LineString, MultiPoint, Point, Polygon
from shapely.ops import substring, unary_union

from geometry import DEPTH, SERVICE_DEFAULTS as DEFAULTS

GROUPS = {"flue": ("flue",), "gas": ("gasPipe", "gasMeter"), "waste": ("waste",)}
PREFIX = {"flue": "F", "gas": "G", "waste": "W"}
EPS = 0.005  # 输入设备轮廓保留三位小数
GAS_GAP_PREFERENCE = DEPTH  # 一个柜深，仅用于方案排序和提示
ZONES = ("junction", "backEdge", "wall")


def _sizes(room):
    sizes = {}
    for kind, (_, w, d, h) in DEFAULTS.items():
        spec = dict(width=w, depth=d, height=h)
        for key, val in room.get("serviceSizes", {}).get(kind, {}).items():
            if key not in spec:
                continue
            if type(val) not in (int, float) or not 0 < val < 100_000:
                raise ValueError(f"{DEFAULTS[kind][0]}尺寸无效")
            spec[key] = val
        sizes[kind] = spec
    return sizes


def _xy(point):
    return [round(point.x, 6), round(point.y, 6)]


def _coords(poly):
    return [[round(x, 6), round(z, 6)] for x, z in list(poly.exterior.coords)[:-1]]


def _shape(service):
    if service.get("polygon"):
        return Polygon(service["polygon"])
    # 实测点无轮廓时，按标称尺寸避让，不杜撰实测边界。
    p = Point(service["point"])
    w, d = service["width"] / 2, service["depth"] / 2
    return Polygon([(p.x-w, p.y-d), (p.x+w, p.y-d), (p.x+w, p.y+d), (p.x-w, p.y+d)])


def _location(p, bounds, corner):
    x0, z0, x1, z1 = bounds
    x = (p.x - x0) / (x1 - x0)
    z = (p.y - z0) / (z1 - z0)
    side = "左" if x < 0.4 else "右" if x > 0.6 else ""
    level = "下" if z < 0.4 else "上" if z > 0.6 else ""
    return (side + level or "中部") + ("角" if corner else "侧")


@dataclass
class _Wall:
    start: tuple
    end: tuple
    axis: tuple
    normal: tuple
    length: float
    side: str

    def at(self, t, depth=0):
        return tuple(x + u*t + n*depth for x, u, n in zip(self.start, self.axis, self.normal))

    def box(self, t, width, depth):
        return Polygon([self.at(t), self.at(t + width), self.at(t + width, depth), self.at(t, depth)])


def _walls(floor):
    ring = floor.exterior
    sign = 1 if ring.is_ccw else -1
    points = list(ring.coords)
    walls = []
    for a, b in zip(points, points[1:]):
        length = math.dist(a, b)
        if length < EPS:
            continue
        u, v = (b[0] - a[0]) / length, (b[1] - a[1]) / length
        nx, nz = -sign*v, sign*u
        side = ("左" if nx > 0 else "右") if abs(nx) > abs(nz) else ("下" if nz > 0 else "上")
        walls.append(_Wall(a, b, (u, v), (nx, nz), length, side + "墙"))
    # 只把室内凸角计入可贴合的墙角，排除共线顶点和外凸柱角。
    corners = set()
    for i, wall in enumerate(walls):
        prev = walls[i-1]
        if sum(n*u for n, u in zip(prev.normal, wall.axis)) > 0.25:
            corners.add(wall.start)
    return walls, corners


@dataclass
class _Recess:
    key: str
    polygon: Polygon
    walls: list

    def position(self, bounds):
        return dict(zone="recess", recessId=self.key, recessPolygon=_coords(self.polygon),
                    location=_location(self.polygon.centroid, bounds, False), corner=False, bandIds=[])

    def fit(self, kind, size):
        # 沿凹口的第一条短边定向。烟道依旧规则居中，立管必须容纳完整的输入尺寸。
        first, second = self.walls[:2]
        w, d = size["width"], size["depth"]
        if kind == "flue":
            w, d = min(DEFAULTS[kind][1], first.length), min(DEFAULTS[kind][2], second.length)
        center = self.polygon.centroid.coords[0]
        body = Polygon([tuple(c + u*w/2*a + v*d/2*n for c, a, n in zip(center, first.axis, first.normal))
                        for u, v in ((-1, -1), (1, -1), (1, 1), (-1, 1))])
        if self.polygon.buffer(EPS).covers(body):
            return body, dict(size, width=round(w, 6), depth=round(d, 6))


def _recesses(floor, walls):
    """从原始墙线补出室外小阴角。凹槽两端可能指向同一块区域。"""
    found = []
    for i, wall in enumerate(walls):
        prev = walls[i-1]
        if not (250 < prev.length < 600 and 250 < wall.length < 600):
            continue
        if sum(n*u for n, u in zip(prev.normal, wall.axis)) >= 0:
            continue
        opposite = tuple(a+b-c for a, b, c in zip(prev.start, wall.end, wall.start))
        region = Polygon([prev.start, wall.start, wall.end, opposite])
        if region.area <= 1 or region.intersection(floor).area > 1:
            continue
        same = next((r for r in found if r.polygon.intersection(region).area >=
                     0.98 * min(region.area, r.polygon.area)), None)
        if same:
            same.walls.extend(w for w in (prev, wall) if w not in same.walls)
        else:
            found.append(_Recess(f"R{len(found)+1}", region, [prev, wall]))
    return found


def _fixed(room, sizes, corners, bounds):
    fixed = []
    for src in room.get("fixedServices", []):
        kind = src["type"]
        if kind not in sizes:
            continue
        poly = Polygon(src["polygon"]) if src.get("polygon") else None
        pt = Point(src["point"]) if src.get("point") else poly.centroid
        spec = sizes[kind]
        corner = any((poly.distance(Point(c)) < 1 if poly is not None else
                      pt.distance(Point(c)) <= math.hypot(spec["width"], spec["depth"])/2 + 1)
                     for c in corners)
        fixed.append(dict(type=kind, name=src.get("name") or DEFAULTS[kind][0], **spec,
                          point=list(pt.coords[0]), polygon=deepcopy(src.get("polygon") or []),
                          location=_location(pt, bounds, corner), corner=corner, fixed=True))
    return fixed


@dataclass
class _Band:
    key: str
    outline: Polygon
    padded: Polygon
    rear: Polygon
    axis: tuple


class _BandZones:
    """只使用本轮已选、已裁剪的带。前两点是靠墙后沿。"""
    def __init__(self, plan):
        self.bands = []
        for band in plan.get("bands", []):
            points = band.get("polygon")
            if not points:
                continue
            outline = Polygon(points)
            shape = outline.buffer(EPS, join_style=2)
            prepare(shape)
            rear = LineString(points[:2])
            axis = tuple((b - a) / rear.length for a, b in zip(*points[:2]))
            self.bands.append(_Band(band["id"], outline, shape, rear.buffer(EPS, cap_style=2), axis))

    def locate(self, footprint, parts=None):
        # 管表按整组轮廓判定，避免仅中心在交集或只搭到一条边就算转角。
        inside = [b for b in self.bands if b.padded.covers(footprint)]
        for a, b in combinations(inside, 2):
            if abs(a.axis[0]*b.axis[1] - a.axis[1]*b.axis[0]) > 0.01:
                return "junction", [a.key, b.key]
        for band in inside:
            if all(band.rear.intersection(p.boundary).length > 1 for p in (parts or [footprint])):
                return "backEdge", [band.key]
        return "wall", []


class _Site:
    def __init__(self, room, plan):
        items = {item["type"]: item for item in plan.get("items", [])}
        if not {"sink", "cooktop"} <= items.keys():
            raise ValueError("请先确定水槽和灶台，再布置管线")
        self.floor = Polygon(room["outline"])
        self.walls, self.corners = _walls(self.floor)
        self.recesses = _recesses(self.floor, self.walls)
        self.zones = _BandZones(plan)
        self.corner_points = MultiPoint(list(self.corners))
        self.sizes = _sizes(room)
        self.fixed = _fixed(room, self.sizes, self.corners, self.floor.bounds)
        self.present = {part["type"] for part in self.fixed}
        self.hob = Polygon(items["cooktop"]["polygon"])
        self.sink = Polygon(items["sink"]["polygon"])
        self.sink_normal = items["sink"].get("normal")
        self.warnings = []
        fixed_polys = [p["polygon"] for p in self.fixed if p["polygon"]]
        barriers = [Polygon(p) for p in room.get("obstacles", []) if p not in fixed_polys]
        barriers += [Polygon(p) for p in room.get("applianceCabinets", [])]
        barriers += [Polygon(d["sweep"]) for d in room.get("doors", []) if d.get("sweep")]
        barriers += [LineString(d["line"]).buffer(0.5) for d in room.get("doors", [])]
        # 只豁免排水起点。按实例遍历，避免同类型的多台电器被覆盖。
        barriers += [Polygon(it["polygon"]) for it in plan["items"] if it is not items["sink"]]
        self.route_blocks = unary_union(barriers + [_shape(p) for p in self.fixed if p["type"] != "waste"])
        self.blocks = barriers + [self.sink] + [_shape(p) for p in self.fixed]
        self.blocks += [LineString(w["line"]).buffer(0.5) for w in room.get("windows", [])]
        self.free = self.floor.difference(unary_union(self.blocks)).buffer(EPS, join_style=2)
        prepare(self.free)
        self.inset = self.sizes["waste"]["depth"] / 2
        inset = self.floor.buffer(-self.inset, join_style=2)
        self.loops = [p.exterior for p in getattr(inset, "geoms", [inset]) if not p.is_empty]
        for part in self.fixed:
            recess = next((r for r in self.recesses if r.polygon.contains(Point(part["point"]))), None)
            if recess:
                part.update(recess.position(self.floor.bounds))
            if part["type"] != "waste":
                continue
            route = self.route(part["point"], recess)
            if route:
                part["route"] = route
            else:
                self.warnings.append("实测废水立管原位保留，未找到避开灶台、电器、电器柜和门区的沿墙路径，请调整设备位置。")
            if not part["corner"] and not recess:
                self.warnings.append("实测废水立管不在墙角，已保留原位。")

    def needs_recess(self, group):
        return (group == "flue" and bool(self.recesses)) or (group == "waste" and len(self.recesses) >= 2)

    def route(self, point, recess=None):
        """沿内缩墙线的两个方向分别尝试，从水槽中心接到立管中心。"""
        if recess:
            # 先沿室内墙线到短墙，再垂直接入凹口。只有末段可离开厨房。
            paths = []
            allowed = self.floor.union(recess.polygon).buffer(EPS)
            for wall in recess.walls:
                t = LineString([wall.start, wall.end]).project(Point(point))
                port = wall.at(t, self.inset)
                indoor = self.route(port)
                if not indoor:
                    continue
                path = LineString([*indoor, point]).simplify(0.01)
                corridor = path.buffer(self.inset - EPS, cap_style=2, join_style=2)
                if allowed.covers(corridor) and not self.route_blocks.intersects(corridor):
                    paths.append(path)
            return _best_route(paths)
        center = self.sink.centroid
        anchor = center
        if self.sink_normal:
            rear = LineString(list(self.sink.exterior.coords)[:2]).centroid
            anchor = Point(rear.x + self.inset*self.sink_normal[0], rear.y + self.inset*self.sink_normal[1])
        target = Point(point)
        paths = []
        for loop in self.loops:
            if loop.distance(anchor) > self.inset*3 or loop.distance(target) > self.inset*3:
                continue
            s, t = loop.project(anchor), loop.project(target)
            for a, b in ((s, t), (t, s)):
                if a <= b:
                    segment = list(substring(loop, a, b).coords)
                else:
                    segment = list(substring(loop, a, loop.length).coords) + list(substring(loop, 0, b).coords)
                if a != s:
                    segment.reverse()
                path = LineString([center.coords[0], *segment, target.coords[0]]).simplify(0.01)
                corridor = path.buffer(self.inset - EPS, cap_style=2, join_style=2)
                if (self.floor.buffer(EPS).covers(path) and not self.route_blocks.intersects(corridor)):
                    paths.append(path)
        return _best_route(paths)


def _best_route(paths):
    if not paths:
        return []
    path = min(paths, key=lambda line: (len(line.coords), line.length))
    return [[round(x, 6), round(z, 6)] for x, z in path.coords]


@dataclass
class _Choice:
    shape: object
    details: dict
    priority: tuple


def _anchors(site, wall, width, waste):
    """同时取裁剪后的带端点和交叠边界，避免短墙段只能采样到房间墙角。"""
    last = wall.length - width
    if last < -EPS:
        return []
    slots = {0.0, last}
    if waste and not site.zones.bands:
        return sorted(slots)
    line = LineString([wall.start, wall.end])

    def span(p):
        projection = [(x - wall.start[0])*wall.axis[0] + (z - wall.start[1])*wall.axis[1]
                      for x, z in p.exterior.coords]
        return min(projection), max(projection)

    for band in site.zones.bands:
        if band.outline.distance(line) < EPS:
            lo, hi = span(band.outline)
            slots.update((max(0, lo), min(last, hi - width), (lo + hi - width)/2))
    if not waste:
        slots.add(last / 2)
        for t in range(50, 901, 50):
            slots.update((t, last - t))
    for p in site.blocks:
        if p.is_empty or p.distance(line) > DEPTH:
            continue
        lo, hi = span(p)
        slots.update((lo - width - 1, hi + 1))
    return sorted(t for t in slots if 0 <= t <= last + EPS)


def _recess_choices(site, group):
    choices = []
    occupied = {p.get("recessId") for p in site.fixed}
    for recess in site.recesses:
        if recess.key in occupied:
            continue
        fitted = recess.fit(group, site.sizes[group])
        if not fitted:
            continue
        body, size = fitted
        if any(body.intersection(block).area > 1 for block in site.blocks):
            continue
        position = recess.position(site.floor.bounds)
        part = dict(type=group, name=DEFAULTS[group][0], point=_xy(body.centroid),
                    polygon=_coords(body), **size, **position, fixed=False)
        info = dict(**position, wall="小阴角", conflicts=[], parts=[part],
                    footprint=[size["width"], size["depth"]])
        if group == "waste":
            route = site.route(part["point"], recess)
            if not route:
                continue
            part["route"] = route
            info["routeTurns"] = max(0, len(route) - 3)
            rank = (info["routeTurns"], LineString(route).length)
        else:
            info["nearCooktop"] = round(body.distance(site.hob))
            rank = (info["nearCooktop"],)
        choices.append(_Choice(body, info, rank))
    return sorted(choices, key=lambda c: c.priority)


def _choices(site, group, kinds):
    if site.needs_recess(group):
        return _recess_choices(site, group)
    width = sum(site.sizes[k]["width"] for k in kinds)
    partner = next((_shape(p) for p in site.fixed if group == "gas" and p["type"] in GROUPS["gas"]), None)
    choices = []
    seen = set()
    for wall in site.walls:
        for cursor in _anchors(site, wall, width, group == "waste"):
            start = cursor < EPS
            end = wall.length - cursor - width < EPS
            corner = (start and wall.start in site.corners) or (end and wall.end in site.corners)
            order = kinds[::-1] if cursor > (wall.length - width)/2 else kinds
            t = cursor
            shapes = {}
            for k in order:
                spec = site.sizes[k]
                poly = wall.box(t, spec["width"], spec["depth"])
                if not site.free.covers(poly):
                    break
                shapes[k] = poly
                t += spec["width"]
            if len(shapes) != len(kinds):
                continue
            # 按布置带轮廓的精度去重。取整到毫米可能把恰好压在裁剪边界的点吞掉。
            signature = tuple(tuple(round(v, 3) for v in shapes[k].bounds) for k in kinds)
            if signature in seen:
                continue
            footprint = unary_union(list(shapes.values())) if len(kinds) > 1 else shapes[kinds[0]]
            zone, band_ids = site.zones.locate(footprint, shapes.values())
            if group == "waste" and not corner and zone == "wall":
                continue
            seen.add(signature)
            tier = ZONES.index(zone)
            location = _location(footprint.centroid, site.floor.bounds, corner)
            position = dict(location=location, corner=corner, zone=zone, bandIds=band_ids)
            info = dict(**position, wall=wall.side, conflicts=[], parts=[])
            for kind in kinds:
                box = shapes[kind]
                info["parts"].append(dict(type=kind, name=DEFAULTS[kind][0], point=_xy(box.centroid),
                                          polygon=_coords(box), **site.sizes[kind], **position, fixed=False))
            if group == "waste":
                route = site.route(info["parts"][0]["point"])
                if not route:
                    continue
                info["parts"][0]["route"] = route
                info["routeTurns"] = max(0, len(route) - 3)
                rank = (tier, not corner, info["routeTurns"])
            elif group == "gas":
                # The closest edge of either part governs the pair. A fixed
                # counterpart stays put and the missing partner stays adjacent.
                gap = round(footprint.distance(site.hob))
                corner_gap = 0 if corner or not site.corners else round(footprint.distance(site.corner_points))
                info.update(cooktopGap=gap, cornerGap=corner_gap)
                if partner is not None:
                    info["partnerGap"] = round(footprint.distance(partner))
                shortfall = max(0, GAS_GAP_PREFERENCE - gap)
                rank = (info.get("partnerGap", 0), zone == "wall", shortfall, tier, not corner, corner_gap, -gap)
            else:
                info["nearCooktop"] = round(footprint.distance(site.hob))
                info["endOffset"] = round(min(cursor, wall.length - width - cursor))
                rank = (tier, not corner, info["nearCooktop"], info["endOffset"])
            choices.append(_Choice(footprint, info, rank))
    choices.sort(key=lambda c: c.priority)
    return choices


def _spread(choices):
    """保留不同墙角及不同墙面的位置，避免把名额耗在同一角的相邻步长上。"""
    # Preserve both orientations of a corner pair. The perpendicular wall
    # may be the only way to avoid a flue or a riser near the same corner.
    kept = choices[:1]
    for c in choices[1:]:
        if c.details["corner"] and "cooktopGap" in c.details and c.details["zone"] == choices[0].details["zone"]:
            kept.append(c)
            if len(kept) == 6:
                break
    for dist in (400, 150, 0):
        for c in choices:
            if any(c is other or c.shape.centroid.distance(other.shape.centroid) < dist for other in kept):
                continue
            kept.append(c)
            if len(kept) == 10:
                return sorted(kept, key=lambda choice: choice.priority)
    return sorted(kept, key=lambda choice: choice.priority)


def _conflict(a, b):
    if a.details.get("recessId") and a.details["recessId"] == b.details.get("recessId"):
        return True
    return a.shape.intersects(b.shape) and a.shape.intersection(b.shape).area > 1


def _compatible(choices, size):
    """按区域组合检查可满足性。只保留可达的数量目标，编号仍由模型选择。"""
    buckets = {}
    for key in ("waste", "flue", "gas"):
        if not choices[key]:
            continue
        buckets[key] = {}
        for c in choices[key]:
            d = c.details
            category = (d["zone"], d.get("partnerGap", 0) > 1,
                        d.get("cooktopGap", GAS_GAP_PREFERENCE) < GAS_GAP_PREFERENCE)
            buckets[key].setdefault(category, []).append(c)
    profiles = []
    for keys in combinations(buckets, size):
        for categories in product(*(buckets[k] for k in keys)):
            zones, apart, close = zip(*categories)
            priority = (-zones.count("recess"), "recess" in zones and "flue" not in keys,
                        any(apart), zones.count("wall"), any(close), -zones.count("junction"))
            profiles.append((priority, keys, categories))
    for _, keys, categories in sorted(profiles, key=lambda p: p[0]):
        for combo in product(*(buckets[k][cat] for k, cat in zip(keys, categories))):
            if not any(_conflict(a, b) for a, b in combinations(combo, 2)):
                return dict(zip(keys, combo))
    return {}


def catalog(room, plan):
    """Enumerate compatible wall-mounted groups. Keep absolute geometry server-side."""
    geometry = {k: room[k] for k in ("outline", "obstacles", "doors", "windows", "applianceCabinets",
                "serviceSizes", "fixedServices", "unlocatedApplianceCabinet") if k in room}
    site = _Site(geometry, plan)
    warnings = list(site.warnings)
    raw, shortlist = {}, {}
    for group, kinds in GROUPS.items():
        missing = tuple(k for k in kinds if k not in site.present)
        choices = _choices(site, group, missing) if missing else []
        raw[group] = choices
        shortlist[group] = _spread(choices)
        if missing and not choices:
            names = "、".join(DEFAULTS[k][0] for k in missing)
            reason = ("未找到能沿墙接到水槽并避开灶台、电器、电器柜和门区的位置，请调整设备位置"
                      if group == "waste" else "无足够的连续实墙空间避开门窗、设备和固定障碍")
            if site.needs_recess(group):
                reason = ("没有可用小阴角能沿墙接到水槽并避开灶台、电器、电器柜和门区，请调整设备位置"
                          if group == "waste" else "小阴角空间不足或已有占位，请复核凹口，厨房内不另放烟道")
            warnings.append(f"{names}暂未布置，{reason}。")

    # 先查完整集合，再压缩。避免十个相近的候选挤掉唯一能共存的转角组合。
    available = sum(bool(v) for v in raw.values())
    maximum = available
    feasible = {}
    while maximum and not (feasible := _compatible(raw, maximum)):
        maximum -= 1
    zones = [c.details["zone"] for c in feasible.values()]
    goal = {zone: zones.count(zone) for zone in ZONES}
    if "recess" in zones:
        goal["recess"] = zones.count("recess")
    for key, c in feasible.items():
        if not any(c is slot for slot in shortlist[key]):
            shortlist[key][-1] = c
            shortlist[key].sort(key=lambda choice: choice.priority)
    if maximum < available:
        warnings.append(f"候选位置互相占用，最多可同时布置 {maximum} 组，请保留其余组待调整。")
    for key, slots in shortlist.items():
        for i, slot in enumerate(slots, 1):
            slot.details["id"] = PREFIX[key] + str(i)
    for a, b in combinations(shortlist.values(), 2):
        for left, right in product(a, b):
            if _conflict(left, right):
                left.details["conflicts"].append(right.details["id"])
                right.details["conflicts"].append(left.details["id"])
    return dict(options={key: [c.details for c in slots] for key, slots in shortlist.items()},
                fixed=site.fixed, maxGroups=maximum, zoneGoal=goal, warnings=warnings, _geometry=geometry)


def apply(plan, catalog, selection):
    """Validate the model's group IDs atomically. Never fill in missing decisions locally."""
    if not isinstance(selection, dict) or not selection.keys() <= GROUPS.keys():
        raise ValueError("管线选择必须是仅含 flue、gas、waste 组的对象")
    selected = {}
    warnings = list(catalog["warnings"])
    site = _Site(catalog["_geometry"], plan)
    services = list(site.fixed)
    bodies = []
    for group, kinds in GROUPS.items():
        slots = catalog["options"][group]
        if group not in selection:
            if slots:
                absent = "、".join(DEFAULTS[k][0] for k in kinds if k not in site.present)
                warnings.append(f"{absent}暂未布置，候选位置与其他管线冲突。")
            continue
        slot = next((c for c in slots if c["id"] == selection[group]), None)
        if slot is None:
            raise ValueError(f"{group} 组编号无效，请使用该组候选 id，已固定或无候选的组请省略")
        if any(c in selected.values() for c in slot["conflicts"]):
            raise ValueError(f"{slot['id']} 与其他已选位置重叠，请避开 conflicts 中的编号")
        if [p["type"] for p in slot["parts"]] != [k for k in kinds if k not in site.present]:
            raise ValueError("管线候选部件缺失或重复")
        if site.needs_recess(group):
            # 只接受从房间原始轮廓重新生成的凹口、占位及排水路径。
            if not any(c.details["parts"] == slot["parts"] and c.details["recessId"] == slot.get("recessId")
                       for c in _recess_choices(site, group)):
                raise ValueError("小阴角位置、占位尺寸或排水路径无效，请重新选择")
            part, = slot["parts"]
            body = _shape(part)
            if (any(p.get("recessId") == part["recessId"] for p in services) or
                    any(body.intersection(p).area > 1 for p in bodies)):
                raise ValueError("烟道和废水立管必须分放在不同的小阴角")
            bodies.append(body)
            services.append(deepcopy(part))
            selected[group] = slot["id"]
            continue
        for part in slot["parts"]:
            body = Polygon(part["polygon"])
            size = site.sizes[part["type"]]
            if (not body.is_valid or body.area < 1 or abs(body.area - size["width"]*size["depth"]) > 1 or
                    body.centroid.distance(Point(part["point"])) > EPS or not site.free.covers(body) or
                    any(body.intersection(p).area > 1 for p in bodies)):
                raise ValueError(f"{part['name']}与已有占位重叠或超出厨房，请重新选择")
            if part["type"] == "waste":
                if site.zones.locate(body)[0] == "wall" and body.distance(site.corner_points) >= EPS:
                    raise ValueError("废水立管应在布置带转角、靠墙后沿或备用墙角")
                # 复用候选中心，不能对已舍入的四个角重新求质心后再精确比较路线。
                if not part.get("route") or part["route"] != site.route(part["point"]):
                    raise ValueError("废水立管与水槽的沿墙路径受阻，请另选位置")
            bodies.append(body)
            services.append(deepcopy(part))
        selected[group] = slot["id"]
    if len(selected) != catalog["maxGroups"]:
        raise ValueError(f"管线组合不完整，需选择 {catalog['maxGroups']} 组互不重叠的候选编号")
    if site.recesses and catalog["options"]["flue"] and "flue" not in selected:
        raise ValueError("请优先选择小阴角烟道")
    for part in services:
        if part["type"] in GROUPS["gas"] and part.get("polygon"):
            gap = round(_shape(part).distance(site.hob))
            part["cooktopGap"] = gap
            if gap < GAS_GAP_PREFERENCE:
                warnings.append(f"{part['name']}距灶台边缘约 {gap} mm，低于布局偏好 {GAS_GAP_PREFERENCE} mm。")
    if catalog["_geometry"].get("unlocatedApplianceCabinet"):
        warnings.append("电器柜尚无坐标，蓝色路径需预留并在落位后复核。" if any(s.get("route") for s in services)
                        else "电器柜尚无坐标，确定排水路径后需复核柜体位置。")
    return {**plan, "services": services, "serviceChoices": selected,
            "warnings": list(dict.fromkeys([*plan.get("warnings", []), *warnings]))}
