"""Read-only index of kitchen inputs. Client identifiers never become paths."""

import hashlib
import json
import os
import re
from functools import lru_cache
from pathlib import Path

from geometry import floor_dimensions, kitchen_rooms


DEFAULT_ROOT = Path(__file__).resolve().parent / "data"
DEMO_PATH = Path("20261208-225937/InGeminiData_001.json")
BUNDLED = Path(__file__).resolve().parent / "sample" / "kitchen.json"


def _root():
    return Path(os.getenv("KITCHEN_DATA_DIR") or DEFAULT_ROOT).resolve()


def _read(path, root):
    # Re-check confinement on every read, including after the scan was cached.
    if not path.resolve(strict=True).is_relative_to(root):
        raise ValueError("示例文件位于目录之外")
    return json.loads(path.read_bytes())


def _order(row):
    # The legacy batches use MMDD, newer batches use YYYYMMDD-HHMMSS.
    match = re.match(r"(\d{8}|\d{4})(?:-(\d{6}))?", row["group"])
    stamp = int(match[1] + (match[2] or "000000")) if match else 0
    return row["id"] != "demo", -stamp, row["group"], row["name"]


@lru_cache(maxsize=1)
def _index(root):
    rows, paths = [], {}
    for path in root.rglob("InGeminiData*.json"):
        relative = path.relative_to(root)
        # Original batches live directly under data/. Some older exports
        # also keep the original inputs in a nested .../inputs/ directory.
        if len(relative.parts) > 2 and path.parent.name.lower() != "inputs":
            continue
        if path.stem.lower().endswith("_result"):
            continue
        try:
            configs = kitchen_rooms(_read(path, root))
            if not configs:
                continue
            dimensions = floor_dimensions(configs[0])
        except (OSError, ValueError, RecursionError, OverflowError):
            continue
        sid = hashlib.sha256(relative.as_posix().encode()).hexdigest()[:20]
        # An external, unrenamed source batch can still supply the same demo.
        if relative == DEMO_PATH or (
            relative.parent == DEMO_PATH.parent
            and relative.name.startswith("InGeminiData_01537fc8-")
            and not (root / DEMO_PATH).is_file()
        ):
            sid = "demo"
        paths[sid] = path
        group = relative.parent.as_posix() if len(relative.parts) > 1 else root.name
        rows.append(dict(id=sid, group=group, name=path.name,
                         roomCount=len(configs), **dimensions))
    if not rows:
        dimensions = floor_dimensions(_read(BUNDLED, BUNDLED.parent))
        rows.append(dict(id="demo", group="内置示例", name=BUNDLED.name,
                         roomCount=1, **dimensions))
        paths["demo"] = BUNDLED
    return sorted(rows, key=_order), paths


def samples() -> list[dict]:
    """List kitchen inputs by batch. Restart the server to rescan the same root."""
    rows, _ = _index(_root())
    return [row.copy() for row in rows]


def load_sample(sample_id: str) -> dict:
    """Load the original input by a known ID, never by a user-supplied path."""
    # Synthetic examples stay outside the numbered source batches.
    if sample_id == "double-recess":
        return _read(BUNDLED.with_name("double-recess.json"), BUNDLED.parent)
    root = _root()
    _, paths = _index(root)
    if not isinstance(sample_id, str) or sample_id not in paths:
        raise ValueError("找不到该厨房示例，请从列表中重新选择")
    path = paths[sample_id]
    try:
        return _read(path, BUNDLED.parent if path == BUNDLED else root)
    except (OSError, ValueError) as exc:
        raise ValueError("厨房示例已移动或无法读取，请重新选择") from exc
