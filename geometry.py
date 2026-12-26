"""Read InGemini kitchen inputs and enumerate wall runs, without choosing a layout.

Coordinates are [x,z] in mm, with +z pointing up on the plan. Like Oxi's
GeometryParser and ValidZoneGenerator, we work from the floor contour, not
the nominal room dimensions (which can include wall finishes).
"""

import math

from shapely.geometry import LineString, Polygon
from shapely.ops import unary_union


DEPTH = 600
MIN_RUN = 500
DOOR_CLEARANCE = 800
APPLIANCES = {
    "refrigerator": "fridge",
    "sink_cabinet": "sink",
    "cooktop_cabinet": "cooktop",
}
SERVICES = {
    "waste_pipe": "下水管",
    "flue_riser_tube": "烟道",
    "gas_riser": "燃气表",
    "gas_riser_tube": "燃气立管",
    "masonry_pipe": "包管",
}
# The plan uses Oxi's minimum clearance rectangles, not the bare diameter
# of a pipe. Labels may specify a larger cross-section or a different height.
SERVICE_DEFAULTS = {
    "flue": ("烟道", 300, 300, 2800),
    "gasPipe": ("燃气管", 100, 100, 1400),
    "gasMeter": ("燃气表", 250, 150, 220),
    "waste": ("废水立管", 200, 200, 2800),
}
_ALIASES = {
    "flue": "flue fluerisertube exhaust exhaustpipe 烟道 排烟道 排烟管",
    "gasPipe": "gas gaspipe gasrisertube 燃气管 燃气立管 燃气管道 天然气管",
    "gasMeter": "gasmeter gasriser 燃气表 天然气表 煤气表",
    "waste": "waste wastepipe waterpipe drain drainpipe 下水管 废水立管 排水立管 废水管 排水管 污水立管",
    "cabinet": "appliancecabinet 电器柜 电器高柜 厨房电器柜",
    "appliance": (
        "appliance cooktop cooktopcabinet hob stove fridge refrigerator dishwasher dishwashercabinet "
        "dishwasherlowcabinet oven steamer microwave microwaveoven sterilizer washingmachine "
        "灶台 灶柜 灶台柜 燃气灶 电器 冰箱 洗碗机 洗碗机柜 烤箱 蒸箱 蒸烤箱 微波炉 消毒柜 洗衣机"
    ),
}
_CATEGORY = {name: key for key, names in _ALIASES.items() for name in names.split()}


def kitchen_rooms(raw: dict) -> list[dict]:
    """Return only kitchen configs. Never mistake a layout result for an input."""
    if not isinstance(raw, dict):
        return []
    body = raw.get("data", raw)
    if not isinstance(body, dict):
        return []
    configs = body.get("room_configs")
    if configs is None:
        if "ground_contour_points" in body:
            body = {"room_data": body, "room_type": body.get("room_type", body.get("roomType"))}
        configs = [body]
        kinds = {"kitchen", "厨房", ""}
    else:
        kinds = {"kitchen", "厨房"}
    if not isinstance(configs, list):
        return []
    return [
        room for room in configs if isinstance(room, dict)
        and isinstance(room.get("room_data"), dict)
        and str(room.get("room_type") or room.get("roomType") or "").strip().lower() in kinds
    ]


def _number(value):
    if isinstance(value, (int, float)) and not isinstance(value, bool) and abs(value) <= 1e8:
        return float(value)
    raise ValueError("坐标或尺寸不是有效的毫米数值")


def _point(p):
    if isinstance(p, dict):
        p = p.get("point", p)
    if isinstance(p, dict):
        return [_number(p.get("x")), _number(p.get("z"))]
    if isinstance(p, (list, tuple)) and len(p) == 2:
        return [_number(v) for v in p]
    raise ValueError("坐标需要提供 x 和 z")


def _polygon(points):
    if not isinstance(points, list) or not (3 <= len(points) <= 512):
        raise ValueError("请提供 3 至 512 个厨房轮廓点")
    shape = Polygon([_point(p) for p in points])
    if not shape.is_valid or shape.area < 1:
        raise ValueError("厨房或障碍轮廓相交或面积无效，请检查各顶点顺序")
    return shape.simplify(0)


def _dimensions(poly):
    left, bottom, right, top = poly.bounds
    return {
        "area": round(poly.area / 1_000_000, 2),
        "width": round(right - left, 3),
        "height": round(top - bottom, 3),
    }


def floor_dimensions(config: dict) -> dict:
    """Fast catalog summary using exactly the same contour as parse_room."""
    return _dimensions(_polygon(config["room_data"].get("ground_contour_points")))


def _items(data, key):
    items = data.get(key) or []
    if not isinstance(items, list) or not all(isinstance(item, dict) for item in items):
        raise ValueError(f"{key} 需要是对象列表")
    return items


def _kind(item):
    for field in ("category_type", "categoryType", "type", "ai_name", "name", "category_name"):
        raw = item.get(field)
        if isinstance(raw, str):
            key = raw.strip().lower().replace("_", "").replace("-", "").replace(" ", "")
            if key in _CATEGORY:
                return _CATEGORY[key]
    return None


def _sizes(item):
    dims = {}
    for key, dest in (("bbox_width", "width"), ("bbox_depth", "depth"), ("bbox_height", "height"),
                      ("wide", "width"), ("width", "width"), ("depth", "depth"),
                      ("height", "height"), ("minWide", "minWidth"), ("maxWide", "maxWidth")):
        value = item.get(key)
        if type(value) in (int, float) and 0.5 < value < 100_000:
            dims[dest] = round(value)
    return dims


def _location(item):
    for key in ("point", "position", "center"):
        value = item.get(key)
        if isinstance(value, dict) and "point" in value:
            value = value["point"]
        if isinstance(value, dict):
            # The older pipes[].center format also used a 2-D (x, y) pair.
            if key == "center" and "z" not in value and "y" in value:
                value = {"x": value.get("x"), "z": value["y"]}
            if value.get("x") is None or value.get("z") is None:
                continue
        elif isinstance(value, (list, tuple)) and len(value) == 3:
            value = [value[0], value[2]]
        elif not isinstance(value, (list, tuple)) or len(value) != 2:
            continue
        return _point(value)
    return None


def _footprint(item, point, rectangular, dims):
    for key in ("polygon", "poly", "poly_points", "footprint", "points"):
        if item.get(key):
            return _polygon(item[key])
    if point is None:
        return None
    if rectangular and "width" in dims and "depth" in dims:
        width, depth = dims["width"], dims["depth"]
    elif type(item.get("radius")) in (float, int) and 0 < item["radius"] <= 10_000:
        width = depth = 2 * item["radius"]
    else:
        return None
    # A positioned appliance or cabinet has its centre in the plan. Rotate its footprint
    # when the exported model supplies a front normal.
    nx, nz = _point(item.get("front_normal") or item.get("frontNormal") or [0, 1])
    length = math.hypot(nx, nz)
    if length < 1e-9:
        raise ValueError("设备朝向不能是零向量")
    normal, axis = [nx / length, nz / length], [nz / length, -nx / length]
    start = _offset(_offset(point, normal, -depth / 2), axis, -width / 2)
    return Polygon(_rectangle(start, _offset(start, axis, width), normal, depth))


def _equipment(room, floor):
    """Keep catalog dimensions separate from actual locations on the plan."""
    preferences, utilities, service_labels, obstacles = {}, [], set(), []
    fixed, cabinets, requested, cabinet_dims = {}, [], 0, {}
    sizes = {kind: dict(width=w, depth=d, height=h)
             for kind, (_, w, d, h) in SERVICE_DEFAULTS.items()}
    labels = _items(room, "labels") + _items(floor, "labels")
    sources = [("labels", labels), ("utilities", _items(floor, "utilities")),
               ("pipes", _items(floor, "pipes"))]
    for key in ("obstacles", "applianceCabinets"):
        items = floor.get(key) or []
        if not isinstance(items, list):
            raise ValueError(f"{key} 需要是多边形列表")
        sources.append((key, items))
    for key in ("appliances", "room_items"):
        sources.append((key, _items(room, key) + _items(floor, key)))

    for source, items in sources:
        for obj in items:
            item = obj if isinstance(obj, dict) else {"polygon": obj}
            if isinstance(item.get("baseData"), dict):
                item = {**item["baseData"], **item}
            category = item.get("category_type") or item.get("categoryType") or item.get("ai_name")
            category = category if isinstance(category, str) else ""
            kind = "cabinet" if source == "applianceCabinets" else _kind(item)
            # Mixed Oxi lists contain sinks, worktops and ordinary cabinets too.
            if source == "room_items" and kind not in ("cabinet", "appliance"):
                continue
            if source == "appliances" and not kind:
                if (category or item.get("type") or item.get("name")) in ("sink", "sink_cabinet", "水槽", "水槽柜"):
                    continue
                kind = "appliance"
            dims = _sizes(item)
            if source == "labels":
                if category in APPLIANCES and dims:
                    preferences.setdefault(APPLIANCES[category], dims)
                if category == "cooktop_cabinet":
                    # Some anonymous fixtures keep only the minimum height, not the
                    # model name. A unit taller than the drawn worktop needs its own bay.
                    min_height = item.get("minHeight")
                    integrated = item.get("bimcode") == "B001927" or any(
                        "集成灶" in str(item.get(k, "")) for k in ("definitionLabel", "name", "bimCategoryName"))
                    if integrated or (type(min_height) in (int, float) and min_height > 850):
                        preferences["separateCooktop"] = True
                if category == "corner_base_cabinet" and dims:
                    # Anonymous inputs can omit the label side. Use their dimensions for both sides.
                    side = item.get("definitionLabel") or item.get("name", "")
                    field = ("cornerLeft" if "左封板" in str(side) else
                             "cornerRight" if "右封板" in str(side) else "corner")
                    preferences.setdefault(field, dims)
                    preferences.setdefault("corner", dims)
                if category in SERVICES:
                    service_labels.add(SERVICES[category])
                if not kind and category not in SERVICES:
                    continue
                if kind == "cabinet":
                    count = item.get("num")
                    requested += count if type(count) is int and count > 0 else 1
                    cabinet_dims = dims
            elif kind == "cabinet" and requested == 1:
                # A separate obstacle may supply only the location of the
                # one cabinet whose dimensions are already in the labels.
                dims = {**cabinet_dims, **dims}
            if kind in sizes:
                size = sizes[kind]
                for axis in ("width", "depth"):
                    size[axis] = max(size[axis], dims.get(axis, 0))
                size["height"] = dims.get("height", size["height"])

            point = _location(item)
            shape = _footprint(item, point, kind in ("cabinet", "appliance"), dims)
            if shape is not None:
                obstacles.append(shape)
                point = point or list(shape.centroid.coords[0])
            if kind == "cabinet":
                if shape is not None and not any(shape.equals(other) for other in cabinets):
                    cabinets.append(shape)
                continue
            if kind == "appliance":
                continue
            if point is None or (source == "obstacles" and not kind):
                continue
            name = (SERVICES.get(category) if source == "labels" else item.get("name"))
            name = str(name or (SERVICE_DEFAULTS[kind][0] if kind else "管线"))[:32]
            utilities.append({"name": name, "point": point})
            if kind in sizes:
                key = (kind, *point)
                entry = fixed.setdefault(key, dict(type=kind, name=name, point=point))
                if shape is not None:
                    entry["polygon"] = _vertices(shape)

    return dict(preferences=preferences, utilities=utilities, serviceLabels=sorted(service_labels),
                serviceSizes=sizes, fixedServices=list(fixed.values()),
                applianceCabinets=[_vertices(shape) for shape in cabinets],
                unlocatedApplianceCabinet=requested > len(cabinets)), obstacles


def _vertices(shape):
    return [list(p) for p in list(shape.exterior.coords)[:-1]]


def _offset(p, direction, distance):
    return [p[i] + direction[i] * distance for i in (0, 1)]


def _rectangle(a, b, normal, depth):
    return [list(a), list(b), _offset(b, normal, depth), _offset(a, normal, depth)]


def _openings(floor, poly):
    doors, windows, seen = [], [], set()
    for wall in _items(floor, "walls"):
        for hole in _items(wall, "holes"):
            line = hole.get("line2d")
            if not isinstance(line, list) or len(line) < 2:
                raise ValueError("门窗需要提供 line2d 两个端点")
            a, b = _point(line[0]), _point(line[-1])
            length = math.dist(a, b)
            key = tuple(sorted((tuple(a), tuple(b))))
            if length < 1 or key in seen:
                continue
            seen.add(key)
            opening = {"line": [a, b], "width": round(length, 3)}
            for field in ("height", "groundHeight"):
                if hole.get(field) is not None:
                    opening[field] = _number(hole[field])
            if str(hole.get("type")).lower() in ("window", "窗", "窗户"):
                windows.append(opening)
                continue
            # Keep the inward passage clear even for Decoration_door and arches.
            # Use the larger intersection to tolerate reversed wall/door lines.
            normal = [(a[1] - b[1]) / length, (b[0] - a[0]) / length]
            options = [_rectangle(a, b, normal, d) for d in (DOOR_CLEARANCE, -DOOR_CLEARANCE)]
            opening["sweep"] = max(options, key=lambda pts: Polygon(pts).intersection(poly).area)
            doors.append(opening)
    return doors, windows


def _polygons(shape):
    if shape.geom_type == "Polygon":
        if shape.area > 1e-4:
            yield shape
    else:
        for part in getattr(shape, "geoms", ()):
            yield from _polygons(part)


def _intervals(a, b, normal, free):
    """Project each connected obstruction onto the wall, keeping full-depth runs.

    A midpoint or front-edge test would miss a pipe entirely inside a cabinet.
    The same projection removes partial-depth sections at concave corners.
    """
    length = math.dist(a, b)
    axis = [(b[i] - a[i]) / length for i in (0, 1)]
    blocked = Polygon(_rectangle(a, b, normal, DEPTH)).difference(free)
    cuts = []
    for part in _polygons(blocked):
        offsets = [(x - a[0]) * axis[0] + (z - a[1]) * axis[1] for x, z in part.exterior.coords]
        cuts.append((min(offsets), max(offsets)))
    cursor = 0
    for start, end in sorted(cuts) + [(length, length)]:
        if start - cursor >= MIN_RUN:
            yield _offset(a, axis, cursor), _offset(a, axis, start)
        cursor = max(end, cursor)


def _window_ranges(a, b, windows):
    line = LineString((a, b))
    ranges = []
    for window in windows:
        span = LineString(window["line"])
        if span.distance(line) > 2:
            continue
        lo, hi = sorted(line.project(point) for point in span.boundary.geoms)
        if hi - lo > 1:
            ranges.append([round(lo, 3), round(hi, 3)])
    return sorted(ranges)


def _letter(index):
    prefix, number = divmod(index, 26)
    return (_letter(prefix - 1) if prefix else "") + chr(65 + number)


def _bands(poly, obstacles, windows):
    free = poly.difference(unary_union(obstacles)) if obstacles else poly
    ring = poly.exterior
    sign = 1 if ring.is_ccw else -1
    runs = []
    points = list(ring.coords)
    for a, b in zip(points, points[1:]):
        length = math.dist(a, b)
        if length < MIN_RUN:
            continue
        dx, dz = b[0] - a[0], b[1] - a[1]
        normal = [-sign * dz / length, sign * dx / length]
        # Standardize the offset direction independently of polygon winding.
        if abs(dx) >= abs(dz):
            side = "上" if normal[1] < 0 else "下"
            if dx < 0:
                a, b = b, a
        else:
            side = "右" if normal[0] < 0 else "左"
            if dz > 0:
                a, b = b, a
        for start, end in _intervals(a, b, normal, free):
            ranges = _window_ranges(start, end, windows)
            runs.append({
                "side": side, "start": start, "end": end, "normal": normal,
                "length": round(math.dist(start, end), 6), "depth": DEPTH,
                "polygon": _rectangle(start, end, normal, DEPTH),
                "hasWindow": bool(ranges), "windowRanges": ranges,
            })
    runs.sort(key=lambda run: ("上右下左".index(run["side"]), -run["start"][1], run["start"][0]))
    for i, run in enumerate(runs):
        run["id"] = _letter(i)
    return runs


def parse_room(raw: dict, room_index: int = 0) -> dict:
    """Extract one kitchen. All output is JSON-safe, with no other rooms or BIM IDs."""
    kitchens = kitchen_rooms(raw)
    if not kitchens:
        raise ValueError("输入中未找到厨房，请选择含 Kitchen 或 厨房 的原始户型 JSON")
    if type(room_index) is not int or not 0 <= room_index < len(kitchens):
        raise ValueError("所选厨房编号无效")
    room = kitchens[room_index]
    floor = room["room_data"]
    poly = _polygon(floor.get("ground_contour_points"))
    doors, windows = _openings(floor, poly)
    equipment, obstacles = _equipment(room, floor)
    obstacles.extend(Polygon(d["sweep"]) for d in doors)
    return {
        "roomCount": len(kitchens), "roomIndex": room_index,
        "outline": _vertices(poly),
        **_dimensions(poly),
        "doors": doors, "windows": windows, **equipment,
        "obstacles": [_vertices(obj) for obj in obstacles],
        "bands": _bands(poly, obstacles, windows),
    }
