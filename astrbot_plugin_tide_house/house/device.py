# -*- coding: utf-8 -*-
"""潮汐小屋 · 设备能力契约（M4）

服务器只有 2 vCPU / 1.6GB，重活必须落在设备上（见决策 D2）。这个模块定三件事：

1. **能力清单**：设备启动时上报它有什么（本地模型 / 向量 / 视觉 / 摄像头 / 麦克风 / ffmpeg / 桌面叠加 / GPU / 屏幕）；
2. **路由**：某个功能该由哪台设备算，还是退回云端，还是干脆不可用；
3. **降级**：设备不在线时，需要摄像头的功能**标灰**，而不是悄悄换一种体验（决策 D3 里的那条）。

只做判定，不做调度：真正的"谁去算"由客户端执行，这里只给结论，页面据此禁用按钮并写明原因。

纯 Python，不依赖 AstrBot（见 tools/test_device.py）。
"""

from __future__ import annotations

import json
import time
from pathlib import Path
from typing import Any

# 设备可以声明的能力
CAPS: dict[str, str] = {
    "llm_local": "本地大模型（Ollama / llama.cpp）",
    "vector": "本地向量检索",
    "vision_local": "本地视觉模型",
    "ffmpeg": "本地转码",
    "camera": "摄像头",
    "mic": "麦克风",
    "overlay": "桌面透明窗口 / OBS 叠加",
    "gpu": "GPU 加速",
    "screen": "屏幕读取",
}

PLATFORMS = {"windows": 0, "android": 1, "web": 2}
DEFAULT_PLATFORM_RANK = 9

# 功能 → 需要什么能力、没设备时能不能退回云端
FEATURES: dict[str, dict[str, Any]] = {
    "chat": {"label": "聊天", "need": set(), "fallback": "cloud", "why": "云端 LLM 一直在。"},
    "schedule": {"label": "写日程", "need": set(), "fallback": "cloud", "why": "云端 LLM 一直在。"},
    "memory_recall": {"label": "记忆召回", "need": set(), "fallback": "cloud", "why": "走 LivingMemory。"},
    "image_gen": {"label": "现场照片", "need": set(), "fallback": "cloud", "why": "千问生图。"},
    "tts": {"label": "语音朗读", "need": set(), "fallback": "cloud", "why": "服务器音色服务。"},
    "video_call": {
        "label": "视频通话",
        "need": {"camera", "mic"},
        "fallback": None,
        "why": "要摄像头和麦克风；服务器没有，浏览器只在 HTTPS/localhost 下才给。",
    },
    "local_llm": {
        "label": "本地模型推理",
        "need": {"llm_local"},
        "fallback": "cloud",
        "why": "设备有本地模型时用它；没有就退回云端。",
    },
    "voiceprint": {
        "label": "声纹识别",
        "need": {"mic"},
        "fallback": None,
        "why": "要麦克风；服务器没有。",
    },
    "desktop_pet": {
        "label": "桌宠叠加",
        "need": {"overlay"},
        "fallback": None,
        "why": "只有桌面端能做透明窗口 / OBS 叠加。",
    },
}


def _norm_caps(raw: Any) -> list[str]:
    if isinstance(raw, str):
        raw = [raw]
    if not isinstance(raw, (list, tuple, set)):
        return []
    out: list[str] = []
    for item in raw:
        key = str(item or "").strip().lower()
        if key in CAPS and key not in out:
            out.append(key)
    return sorted(out)


def normalize_device(payload: dict[str, Any], now: float | None = None) -> dict[str, Any]:
    """校验并规范化一台设备的上报；非法字段直接报错，不静默吞。"""
    now = time.time() if now is None else now
    if not isinstance(payload, dict):
        raise ValueError("设备信息必须是对象")
    device_id = str(payload.get("id") or "").strip()
    if not device_id or len(device_id) > 64:
        raise ValueError("设备 id 必填，最多 64 字")
    platform = str(payload.get("platform") or "").strip().lower()
    if platform not in PLATFORMS:
        raise ValueError(f"platform 必须是 {', '.join(PLATFORMS)} 之一")
    caps = _norm_caps(payload.get("caps"))
    unknown = [c for c in (payload.get("caps") or []) if str(c).strip().lower() not in CAPS]
    if unknown:
        raise ValueError(f"未知能力：{', '.join(str(u) for u in unknown)}")
    label = str(payload.get("label") or "").strip()[:40]
    return {
        "id": device_id,
        "platform": platform,
        "caps": caps,
        "label": label or device_id,
        "last_seen": float(payload.get("last_seen") or now),
    }


class DeviceRegistry:
    """设备登记表，落一个 JSON。设备每次心跳都刷新 last_seen。"""

    def __init__(self, path: Path | str, online_ms: int = 90_000) -> None:
        self.path = Path(path)
        self.online_ms = online_ms
        self.devices: dict[str, dict[str, Any]] = {}
        self.load()

    def load(self) -> None:
        try:
            raw = json.loads(self.path.read_text(encoding="utf-8"))
        except (OSError, ValueError):
            self.devices = {}
            return
        items = raw.get("devices") if isinstance(raw, dict) else None
        self.devices = {}
        if isinstance(items, list):
            for item in items:
                try:
                    device = normalize_device(item, now=float(item.get("last_seen") or 0) or None)
                except (ValueError, AttributeError):
                    continue
                self.devices[device["id"]] = device

    def save(self) -> None:
        self.path.parent.mkdir(parents=True, exist_ok=True)
        data = {"devices": list(self.devices.values())}
        tmp = self.path.with_suffix(".tmp")
        tmp.write_text(json.dumps(data, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
        tmp.replace(self.path)

    def touch(self, payload: dict[str, Any], now: float | None = None) -> dict[str, Any]:
        now = time.time() if now is None else now
        device = normalize_device(payload, now=now)
        device["last_seen"] = float(now)
        self.devices[device["id"]] = device
        self.save()
        return device

    def prune(self, now: float | None = None) -> list[str]:
        now = time.time() if now is None else now
        limit = now - self.online_ms / 1000.0
        gone = [k for k, v in self.devices.items() if float(v.get("last_seen") or 0) < limit]
        for key in gone:
            self.devices.pop(key, None)
        if gone:
            self.save()
        return gone

    def online(self, now: float | None = None) -> list[dict[str, Any]]:
        now = time.time() if now is None else now
        limit = now - self.online_ms / 1000.0
        items = [d for d in self.devices.values() if float(d.get("last_seen") or 0) >= limit]
        items.sort(key=lambda d: (PLATFORMS.get(d["platform"], DEFAULT_PLATFORM_RANK), d["id"]))
        return items

    def resolve(self, now: float | None = None) -> dict[str, Any]:
        return resolve(self.online(now), now=now)


def resolve(devices: list[dict[str, Any]], now: float | None = None) -> dict[str, Any]:
    """给每个功能一个结论：device / cloud / unavailable。"""
    now = time.time() if now is None else now
    ranked = sorted(devices, key=lambda d: (PLATFORMS.get(d.get("platform", ""), DEFAULT_PLATFORM_RANK), d.get("id", "")))
    out: dict[str, dict[str, Any]] = {}
    for key, spec in FEATURES.items():
        need = set(spec["need"])
        # 不需要设备能力的功能（聊天/日程/记忆/生图/TTS）一律留在服务器或云端；
        # 只有「明确需要某种设备能力」的功能才会被派到设备上，否则空集合会命中所有设备。
        capable = [d for d in ranked if need and need <= set(d.get("caps") or [])]
        if capable:
            pick = capable[0]
            out[key] = {
                "label": spec["label"],
                "route": "device",
                "device": pick["id"],
                "platform": pick["platform"],
                "note": f"由 {pick.get('label') or pick['id']} 来跑。",
            }
        elif spec["fallback"] == "cloud":
            out[key] = {"label": spec["label"], "route": "cloud", "device": "", "platform": "", "note": spec["why"]}
        else:
            out[key] = {
                "label": spec["label"],
                "route": "unavailable",
                "device": "",
                "platform": "",
                "note": "需要设备在线：" + spec["why"],
            }
    online_count = len(ranked)
    busy = sum(1 for v in out.values() if v["route"] == "device")
    return {
        "ok": True,
        "online": online_count,
        "devices": ranked,
        "features": out,
        "mode": "hybrid" if online_count else "server_only",
        "on_device": busy,
        "checked_at": round(now, 3),
    }
