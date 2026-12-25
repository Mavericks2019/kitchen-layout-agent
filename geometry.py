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


def _equipment(room, floor):
    """Labels supply nominal sizes. A service label alone is not a measured position."""
    preferences, utilities, service_labels, obstacles = {}, [], [], []
    for label in _items(room, "labels"):
        base = label.get("baseData")
        if not isinstance(base, dict):
            base = {}
        kind = label.get("category_type") or base.get("categoryType") or label.get("ai_name")
        if not isinstance(kind, str):
            continue
        if kind in APPLIANCES:
            dims = {}
            for source, target in (("wide", "width"), ("depth", "depth"), ("height", "height"),
                                   ("minWide", "minWidth"), ("maxWide", "maxWidth")):
                val = base.get(source)
                if isinstance(val, (float, int)) and 0 < val < 100_000:
                    dims[target] = round(val)
            if dims:
                preferences.setdefault(APPLIANCES[kind], dims)
        elif kind in SERVICES:
            name = SERVICES[kind]
            service_labels.append(name)
            position = label.get("point") or label.get("position") or base.get("point") or base.get("position")
            if position is not None:
                utilities.append({"name": name, "point": _point(position)})

    # Optional measured points and footprints provided alongside Oxi's contour.
    for item in _items(floor, "utilities"):
        name = str(item.get("name") or "管线")[:32]
        footprint = _polygon(item["polygon"]) if item.get("polygon") else None
        position = item.get("point") or item.get("position")
        if footprint is not None:
            obstacles.append(footprint)
            if position is None:
                position = footprint.centroid.coords[0]
        if position is not None:
            utilities.append({"name": name, "point": _point(position)})
    footprints = floor.get("obstacles") or []
    if not isinstance(footprints, list):
        raise ValueError("obstacles 需要是多边形列表")
    for obj in footprints:
        obstacles.append(_polygon(obj.get("polygon") if isinstance(obj, dict) else obj))
    return preferences, utilities, sorted(set(service_labels)), obstacles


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
    preferences, utilities, service_labels, obstacles = _equipment(room, floor)
    obstacles.extend(Polygon(d["sweep"]) for d in doors)
    return {
        "roomCount": len(kitchens), "roomIndex": room_index,
        "outline": [list(p) for p in list(poly.exterior.coords)[:-1]],
        **_dimensions(poly),
        "doors": doors, "windows": windows, "utilities": utilities,
        "serviceLabels": service_labels, "preferences": preferences,
        "obstacles": [[list(p) for p in list(obj.exterior.coords)[:-1]] for obj in obstacles],
        "bands": _bands(poly, obstacles, windows),
    }
