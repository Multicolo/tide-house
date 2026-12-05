# -*- coding: utf-8 -*-
"""潮汐小屋 · 界面层数据（M3）

Lysmor 的「生命面板 / 画廊 / 控制台」在服务器上能成立的形态：
把插件已有的 state 与照片目录整成三份只读视图模型，页面只管画，不自己算阈值。

这三块都是**只读**的：
  - 生命面板：情绪/体力/饱腹/孤独四条读数 + 状态分级 + 一句建议（不写回任何状态）
  - 画廊：photos/ 下的现场照片，按时间倒序（不删除、不移动）
  - 控制台：日程分布、日记字数、戳一戳、服务商、运行时长

纯函数，不依赖 AstrBot，方便单测（见 tools/test_insight.py）。
"""

from __future__ import annotations

import time
from pathlib import Path
from typing import Any

# (状态字段, 中文名, 低值方向说明, 分级阈值)
VITALS: list[dict[str, Any]] = [
    {
        "key": "mood",
        "label": "情绪",
        "unit": "",
        "low": [(30, "bad", "心情掉得厉害，去陪她说句话。"), (55, "warn", "有点闷，夸她一句就能回血。")],
        "high_note": "情绪不错。",
    },
    {
        "key": "energy",
        "label": "体力",
        "unit": "",
        "low": [(25, "bad", "体力见底，该让她歇会儿了。"), (45, "warn", "有点累，别硬拉着她玩。")],
        "high_note": "精神头还行。",
    },
    {
        "key": "satiety",
        "label": "饱腹",
        "unit": "",
        "low": [(25, "bad", "饿着，去厨房弄点吃的。"), (45, "warn", "有点饿，可以提醒她吃口东西。")],
        "high_note": "吃过了。",
    },
    {
        "key": "loneliness",
        "label": "孤独",
        "unit": "",
        # 孤独是反向指标：越高越糟
        "low": [(60, "warn", "自己待久了，会想人。"), (80, "bad", "孤独感很重，去找她聊聊。")],
        "high_note": "心里踏实。",
        "reverse": True,
    },
]


def _num(value: Any, default: float = 0.0) -> float:
    try:
        return float(value)
    except (TypeError, ValueError):
        return default


def vitals(state: dict[str, Any]) -> list[dict[str, Any]]:
    """把 state 里的读数变成「值 + 分级 + 一句话」。反向指标（孤独）按高值分级。"""
    out: list[dict[str, Any]] = []
    for spec in VITALS:
        value = _num(state.get(spec["key"]), 0.0)
        status, note = "ok", spec["high_note"]
        if spec.get("reverse"):
            for threshold, level, advice in spec["low"]:
                if value >= threshold:
                    status, note = level, advice
                    break
        else:
            for threshold, level, advice in spec["low"]:
                if value < threshold:
                    status, note = level, advice
                    break
        out.append(
            {
                "key": spec["key"],
                "label": spec["label"],
                "value": round(value, 1),
                "status": status,
                "note": note,
            }
        )
    return out


def rank_vitals(items: list[dict[str, Any]]) -> dict[str, Any]:
    """给面板一个「最该先管哪条」的结论，避免用户自己扫四根条。"""
    order = {"bad": 0, "warn": 1, "ok": 2}
    worst = sorted(items, key=lambda i: (order.get(i["status"], 3), i["value"]))[:1]
    counts = {"bad": 0, "warn": 0, "ok": 0}
    for item in items:
        counts[item["status"]] = counts.get(item["status"], 0) + 1
    if not worst:
        return {"status": "ok", "focus": "", "note": "没有读数", "counts": counts}
    head = worst[0]
    return {
        "status": head["status"],
        "focus": head["key"],
        "note": head["note"] if head["status"] != "ok" else "四项都正常。",
        "counts": counts,
    }


def overview(payload: dict[str, Any], now: float | None = None) -> dict[str, Any]:
    """控制台：一页总览。所有数字都来自 payload，不猜。"""
    now = time.time() if now is None else now
    schedule = payload.get("schedule") or []
    kinds: dict[str, int] = {}
    for item in schedule:
        kind = str(item.get("kind") or "未分类")
        kinds[kind] = kinds.get(kind, 0) + 1
    diary = payload.get("diary_latest") or {}
    text = str(diary.get("text") or "")
    caps = payload.get("capabilities") or {}
    providers = payload.get("providers") or {}
    state = payload.get("state") or {}
    return {
        "schedule": {
            "segments": len(schedule),
            "kinds": kinds,
            "now": next((i for i in schedule if i.get("status") == "now"), None),
        },
        "diary": {
            "date": str(diary.get("date") or ""),
            "chars": len(text),
            "preview": text[:60],
        },
        "journal": len(payload.get("journal") or []),
        "pokes": len(payload.get("pokes") or []),
        "providers": {
            "count": int(providers.get("count") or 0),
            "names": list(providers.get("names") or []),
            "errors": list(providers.get("errors") or []),
        },
        "runtime": {
            "uptime": int(caps.get("uptime") or 0),
            "version": str(caps.get("version") or ""),
            "build": str(caps.get("build") or ""),
            "llm": bool(caps.get("llm")),
            "image": bool(caps.get("image")),
        },
        "where": {
            "room": str(state.get("room_name") or ""),
            "activity": str(state.get("activity") or ""),
            "since": _num(state.get("since")),
            "elapsed": int(_num(state.get("elapsed"))),
            "clock": str(state.get("clock") or ""),
        },
        "checked_at": round(now, 3),
    }


def gallery(data_dir: Path | str, limit: int = 24) -> list[dict[str, Any]]:
    """画廊：photos/photo-*.jpg，按修改时间倒序。只读，不删不搬。"""
    photos = Path(data_dir) / "photos"
    if not photos.is_dir():
        return []
    items: list[dict[str, Any]] = []
    for path in photos.glob("photo-*.jpg"):
        try:
            stat = path.stat()
        except OSError:
            continue
        items.append(
            {
                "name": path.name,
                "bytes": int(stat.st_size),
                "mtime": round(stat.st_mtime, 3),
                "url": f"/house/image/photo/{path.name}",
            }
        )
    items.sort(key=lambda i: i["mtime"], reverse=True)
    return items[: max(0, int(limit))]


def build(
    state: dict[str, Any],
    payload: dict[str, Any],
    data_dir: Path | str,
    limit: int = 24,
    now: float | None = None,
) -> dict[str, Any]:
    """一次给页面三块视图。页面不应该再自己算阈值。"""
    items = vitals(state)
    photos = gallery(data_dir, limit)
    return {
        "ok": True,
        "vitals": items,
        "summary": rank_vitals(items),
        "overview": overview(payload, now=now),
        "gallery": {"count": len(photos), "items": photos},
    }
