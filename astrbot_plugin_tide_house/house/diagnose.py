# -*- coding: utf-8 -*-
"""潮汐小屋 · 自我诊断（M4 收尾）

给「她怎么不动了」这类问题准备的一页读数：版本、数据目录、关键文件是否在、照片与房间背景数量、
服务商、在线设备、最近的事件与错误。**只读，不改任何东西。**

有这个就不用来回问：把 `/house/diagnose` 的 JSON 贴出来，问题基本能定位到「哪个文件缺了 / 哪个服务没配」。

纯函数，不依赖 AstrBot（见 tools/test_diagnose.py）。
"""

from __future__ import annotations

import json
import time
from pathlib import Path
from typing import Any

MODEL_FILES = ["tide.model3.json", "tide.moc3"]
MAX_PHOTOS = 60


def _size(path: Path) -> int:
    try:
        return path.stat().st_size
    except OSError:
        return 0


def _count(folder: Path, pattern: str) -> int:
    try:
        return sum(1 for _ in folder.glob(pattern))
    except OSError:
        return 0


def _load_json(path: Path) -> tuple[dict[str, Any], str]:
    """返回 (数据, 错误说明)。错误说明非空表示「文件在但读不动」。"""
    if not path.is_file():
        return {}, "missing"
    try:
        data = json.loads(path.read_text(encoding="utf-8"))
        return (data if isinstance(data, dict) else {}), ""
    except (OSError, ValueError) as exc:
        return {}, f"unreadable: {exc}"


def diagnose(
    data_dir: Path | str,
    plugin_dir: Path | str,
    payload: dict[str, Any] | None = None,
    now: float | None = None,
) -> dict[str, Any]:
    now = time.time() if now is None else now
    data = Path(data_dir)
    plugin = Path(plugin_dir)
    payload = payload or {}
    problems: list[dict[str, str]] = []

    def bad(code: str, level: str, detail: str) -> None:
        problems.append({"code": code, "level": level, "detail": detail})

    state, state_err = _load_json(data / "state.json")
    settings, settings_err = _load_json(data / "settings.json")

    photos = data / "photos"
    rooms = data / "rooms"
    model = plugin / "views" / "house" / "live2d" / "tide"

    files = {
        "state.json": {"exists": state_err != "missing", "bytes": _size(data / "state.json"), "error": state_err},
        "settings.json": {"exists": settings_err != "missing", "bytes": _size(data / "settings.json"),
                          "error": settings_err},
    }
    for name in MODEL_FILES:
        files[name] = {"exists": (model / name).is_file(), "bytes": _size(model / name), "error": ""}

    if state_err == "missing":
        bad("state-missing", "warn", "还没有 state.json：插件可能还没启动过，或数据目录不对")
    elif state_err:
        bad("state-unreadable", "error", f"state.json 读不动：{state_err}")
    if settings_err and settings_err != "missing":
        bad("settings-unreadable", "error", f"settings.json 读不动：{settings_err}")
    for name in MODEL_FILES:
        if not files[name]["exists"]:
            bad("model-missing", "error", f"Live2D 缺文件：views/house/live2d/tide/{name}")

    photo_count = _count(photos, "photo-*.jpg")
    room_count = _count(rooms, "*.jpg")
    if photo_count > MAX_PHOTOS:
        bad("photos-overflow", "warn", f"照片 {photo_count} 张，超过自动清理阈值 {MAX_PHOTOS}")

    caps = payload.get("capabilities") or {}
    providers = payload.get("providers") or {}
    if caps and not caps.get("llm"):
        bad("no-llm", "error", "没有可用的 LLM 服务商：日程、聊天、台词都不会说话")
    if caps and not caps.get("image"):
        bad("no-image", "warn", "没有生图服务商：现场照片与房间背景不可用（可以只跑文字）")

    journal = payload.get("journal") or []
    state_public = payload.get("state") or {}

    return {
        "ok": True,
        "at": round(now, 3),
        "version": {
            "plugin": str(caps.get("version") or ""),
            "build": str(caps.get("build") or ""),
            "uptime": int(caps.get("uptime") or 0),
        },
        "paths": {
            "data_dir": str(data),
            "plugin_dir": str(plugin),
            "state": str(data / "state.json"),
            "photos": str(photos),
            "rooms": str(rooms),
            "live2d": str(model),
        },
        "files": files,
        "counts": {"photos": photo_count, "rooms": room_count},
        "runtime": {
            "room": str(state_public.get("room_name") or state.get("room") or ""),
            "activity": str(state_public.get("activity") or state.get("activity") or ""),
            "mood": state_public.get("mood", state.get("mood")),
            "energy": state_public.get("energy", state.get("energy")),
            "providers": int(providers.get("count") or 0),
            "provider_names": list(providers.get("names") or []),
            "provider_errors": list(providers.get("errors") or []),
        },
        "journal": journal[:5],
        "problems": problems,
        "healthy": not any(p["level"] == "error" for p in problems),
    }
