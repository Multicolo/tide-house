"""花影落闲庭「自己的日程」：驱动 / 日常 / 自主 / 休息分开记。

「自我方案」（陪伴角色·自我与自主性适配方案）里跟日程有关的几条落在这里：

- R1 身体优先：日程只读 energy / satiety / mood / loneliness，不另建第二套生命状态；
- R2 驱动 ≠ 自主：``kind`` 分开记，免得把「一天去了三次冰箱」当成很自主；
- R6 允许休息：低电量先砍出门，一天至少留一段 rest，不为了凑段数硬加活动；
- §5.1 没项目 / 没想问的事就省略，不硬凑。

这里只做纯函数，读写在 state.py；不碰 persona，不碰说话风格。
"""

from __future__ import annotations

import random
from typing import Any

from .rooms import ALL_ROOMS, is_outside

KINDS = ("drive", "routine", "agency", "rest")

# 面板上的小标签：刻意用短词，不要抢活动文案
KIND_LABELS = {
    "drive": "身体",
    "routine": "日常",
    "agency": "自己的事",
    "rest": "歇会儿",
}

# 屋外还有私人沙滩 / 浅海：在 ROOMS 里，但对她来说同样算「出门」
TRIP_EXTRA = frozenset({"beach", "shallows"})

_REST_POSES = frozenset({"sleep", "nap", "lie", "curl", "float"})
_DRIVE_POSES = frozenset({"cook", "taste", "wash", "open_fridge", "brush", "bath", "mirror"})

_DRIVE_WORDS = (
    "吃", "煮", "做饭", "洗", "刷", "冰箱", "饿", "饱", "上厕所", "喝水", "洗完", "起床",
)
_AGENCY_WORDS = (
    "想", "弄明白", "试试", "研究", "分出", "分类", "画", "记", "琢磨", "量", "数",
    "写", "织", "比一比", "挑", "修", "拆", "给",
)
_REST_WORDS = (
    "睡得", "睡着", "睡着了", "打盹", "赖床", "赖着", "发呆", "放空",
    "眯了一会儿", "什么都没想", "泡澡", "泡脚", "泡在", "泡着", "蜷", "歇",
)

# 换主意 / 说不：不是失败，是这一天的正常褶皱
CHANGED_MIND = (
    "换好鞋又觉得麻烦，站在门口想了想，回来了",
    "本来要出门，走到玄关就懒得动了",
    "外套都穿上了，还是决定今天待在家里",
    "在门口站了会儿，转身把鞋放回去",
)

_HOME_REST = (("living", "curl"), ("bedroom", "lie"), ("balcony", "watch"))


def _minutes(value: Any) -> int:
    text = str(value or "").strip()
    try:
        hour, minute = text.split(":")[:2]
        return int(hour) * 60 + int(minute)
    except (TypeError, ValueError):
        return 0


def _start(item: dict[str, Any]) -> int:
    if "_start" in item:
        return int(item.get("_start") or 0)
    return _minutes(item.get("start"))


def _duration(item: dict[str, Any]) -> int:
    if "_end" in item and "_start" in item:
        return max(0, int(item["_end"]) - int(item["_start"]))
    return max(0, _minutes(item.get("end")) - _minutes(item.get("start")))


def is_trip(item: dict[str, Any]) -> bool:
    """出门（含屋外的私人沙滩 / 浅海）。"""
    room = str(item.get("room") or "").strip()
    return is_outside(room) or room in TRIP_EXTRA


def infer_kind(item: dict[str, Any]) -> str:
    """旧数据没有 kind 时按姿势 / 关键词推断（确定性的，同样的输入同样的结果）。"""
    kind = str(item.get("kind") or "").strip().lower()
    if kind in KINDS:
        return kind
    pose = str(item.get("pose") or "").strip()
    activity = str(item.get("activity") or "")
    if pose in _REST_POSES or any(word in activity for word in _REST_WORDS):
        return "rest"
    if pose in _DRIVE_POSES or any(word in activity for word in _DRIVE_WORDS):
        return "drive"
    if any(word in activity for word in _AGENCY_WORDS):
        return "agency"
    return "routine"


def trip_limit(energy: float) -> int:
    """拍板点 #3：最多 2 段；体力 <50 最多 1 段；体力 <35 不出门。"""
    energy = float(energy or 0)
    if energy < 35:
        return 0
    if energy < 50:
        return 1
    return 2


def _home_rest(item: dict[str, Any], rng: random.Random) -> dict[str, Any]:
    room, pose = _HOME_REST[rng.randrange(len(_HOME_REST))]
    poses = ALL_ROOMS[room]["poses"]
    if pose not in poses:
        pose = poses[0]
    out = dict(item)
    out["room"] = room
    out["pose"] = pose
    out["kind"] = "rest"
    out["activity"] = CHANGED_MIND[rng.randrange(len(CHANGED_MIND))]
    return out


def tune_for_body(
    items: list[dict[str, Any]],
    *,
    energy: float = 60,
    satiety: float = 55,
    mood: float = 68,
    loneliness: float = 18,
    day: str = "",
) -> list[dict[str, Any]]:
    """按身体状态把日程收一收。确定性：同一天同样的输入结果一样。

    只读 energy / satiety / mood / loneliness，不写回任何数值。
    """
    if not items:
        return []
    rng = random.Random(f"{day}|body")
    out = []
    for raw in items:
        if not isinstance(raw, dict):
            continue
        item = dict(raw)
        item["kind"] = infer_kind(item)
        out.append(item)

    # 出门：超额的按顺序改成在家歇着（越晚的越先砍）
    limit = trip_limit(energy)
    trips = [index for index, item in enumerate(out) if is_trip(item)]
    for index in trips[limit:]:
        out[index] = _home_rest(out[index], rng)

    # 一天至少一段 rest：把 13:00 后最长的一段在家活动标成 rest（不硬改文案）
    if not any(item["kind"] == "rest" for item in out):
        best: tuple[int, int] | None = None
        for index, item in enumerate(out):
            if is_trip(item) or _start(item) < 13 * 60:
                continue
            duration = _duration(item)
            if best is None or duration > best[1]:
                best = (index, duration)
        if best:
            out[best[0]]["kind"] = "rest"

    # 自主段 0–2 段，多的降级成日常
    kept = 0
    for item in out:
        if item["kind"] != "agency":
            continue
        kept += 1
        if kept > 2:
            item["kind"] = "routine"

    return out


def schedule_stats(items: list[dict[str, Any]]) -> dict[str, Any]:
    """给日志 / 面板用的轻量统计（不进 state.json）。"""
    counts = {kind: 0 for kind in KINDS}
    trips = 0
    for item in items or []:
        kind = infer_kind(item)
        counts[kind] = counts.get(kind, 0) + 1
        if is_trip(item):
            trips += 1
    return {"counts": counts, "trips": trips, "segments": len(items or [])}
