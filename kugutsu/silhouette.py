"""段1c-a。検査済みの仕様とメモリ上の2値マスクを照合する。"""

import math
from dataclasses import dataclass
from enum import Enum


class State(Enum):
    PASS = "合格"
    FAIL = "不合格"
    UNVERIFIED = "未検証"


@dataclass(frozen=True)
class Result:
    state: State = State.UNVERIFIED
    deviation_m: float | None = None


def metres_per_pixel(camera):
    width, height = camera.get("width_px"), camera.get("height_px")
    if any(type(n) is not int or n <= 0 for n in (width, height)):
        return None
    pixels = {"horizontal": width, "vertical": height}.get(camera.get("fov_axis"))
    angle = camera.get("fov_deg")
    eye, target = camera.get("position_m"), camera.get("look_at")
    if not pixels or angle is None or not 0 < angle < 180:
        return None
    if not eye or not target or len(eye) != 3 or len(target) != 3:
        return None
    distance = math.dist(eye, target)
    scale = 2 * distance * math.tan(math.radians(angle) / 2) / pixels
    return scale if math.isfinite(scale) and scale > 0 else None


def _contour(mask, width, height):
    """画像外は背景。穴を含め、4近傍に背景のある前景画素の中心を返す。"""
    if mask is None or len(mask) != height or any(len(row) != width for row in mask):
        return None
    points = set()
    for y, row in enumerate(mask):
        for x, value in enumerate(row):
            if value not in (0, 1):
                return None
            if value and (
                x == 0 or x == width - 1 or y == 0 or y == height - 1
                or not row[x - 1] or not row[x + 1]
                or not mask[y - 1][x] or not mask[y + 1][x]
            ):
                points.add((x, y))
    return points


def _directed(source, target):
    # 一致する点の最近距離は 0。
    return max((min(math.dist(p, q) for q in target) for p in source - target),
               default=0.0)


def _unique(rows, key, value):
    matches = [row for row in rows if row.get(key) == value]
    return matches[0] if value and len(matches) == 1 else None


def compare_view(spec, view, references, actual):
    declaration = _unique(spec.get("silhouette", []), "view", view)
    if not declaration or declaration.get("reference_kind") != "render":
        return Result()
    camera = _unique(spec.get("cameras", []), "id", declaration.get("camera"))
    tol = declaration.get("tol_m")
    if not camera or tol is None or not math.isfinite(tol) or tol <= 0:
        return Result()
    scale = metres_per_pixel(camera)
    ref = declaration.get("reference")
    if scale is None or not _unique(spec.get("assets", []), "id", ref):
        return Result()
    width, height = camera["width_px"], camera["height_px"]
    a = _contour(references.get(ref), width, height)
    b = _contour(actual.get(view), width, height)
    if not a or not b:
        return Result()
    deviation = max(_directed(a, b), _directed(b, a)) * scale
    return Result(State.PASS if deviation <= tol else State.FAIL, deviation)


def compare(spec, references, actual):
    """参照は素材 id、検査対象は視点名で引く。決定4に従い不合格を優先。"""
    states = {compare_view(spec, view, references, actual).state
              for view in ("front", "diagonal", "left")}
    if State.FAIL in states:
        return State.FAIL
    if State.UNVERIFIED in states:
        return State.UNVERIFIED
    return State.PASS
