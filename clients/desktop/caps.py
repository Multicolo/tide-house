# -*- coding: utf-8 -*-
"""潮汐小屋桌面客户端 · 能力自检与上报。

设备层契约（见 astrbot_plugin_tide_house/docs/设备能力契约.md）要求客户端**别猜自己有什么**：
启动时探一遍本机，把真实能力报给服务器；服务器据此决定某个功能由设备跑还是退回云端。

这里的探测都是「便宜且不阻塞」的：本地端口连一下、PATH 里找一下可执行文件。
任何一项探测失败都只影响那一项，不影响启动。
"""

from __future__ import annotations

import json
import shutil
import socket
import urllib.request
import uuid

ALLOWED = {
    "llm_local",
    "vector",
    "vision_local",
    "ffmpeg",
    "camera",
    "mic",
    "overlay",
    "gpu",
    "screen",
}
PLATFORMS = {"windows", "android", "web"}


def probe_port(host: str, port: int, timeout: float = 0.5) -> bool:
    try:
        with socket.create_connection((host, port), timeout=timeout):
            return True
    except OSError:
        return False


def probe_ollama(host: str = "127.0.0.1", port: int = 11434, timeout: float = 0.5) -> bool:
    """本地有没有 Ollama 在听端口——有就说明能跑本地模型。"""
    return probe_port(host, port, timeout)


def probe_ffmpeg() -> bool:
    return bool(shutil.which("ffmpeg"))


def probe_gpu() -> bool:
    return bool(shutil.which("nvidia-smi"))


def detect(platform: str = "windows") -> list[str]:
    """探一遍本机能力。桌面端固定有摄像头/麦克风/桌面叠加（浏览器能力），其余靠探测。"""
    caps: list[str] = []
    if platform == "windows":
        caps += ["camera", "mic", "overlay", "screen"]
    elif platform == "android":
        caps += ["camera", "mic"]
    if probe_ollama():
        caps.append("llm_local")
    if probe_ffmpeg():
        caps.append("ffmpeg")
    if probe_gpu():
        caps.append("gpu")
    return sorted(set(caps))


def device_id() -> str:
    """稳定的设备 id：同一台机器每次启动都相同，换机器才变。"""
    return "pc-" + uuid.getnode().to_bytes(6, "big").hex()[-8:]


def payload(dev_id: str, platform: str, caps: list[str], label: str = "") -> dict:
    """拼上报体，并按服务端同一套规则先自检一遍（写完再发，别让服务器替我们兜底）。"""
    key = (dev_id or "").strip()
    if not key or len(key) > 64:
        raise ValueError("设备 id 必填，最多 64 字")
    if platform not in PLATFORMS:
        raise ValueError(f"platform 必须是 {', '.join(sorted(PLATFORMS))} 之一")
    unknown = sorted({c for c in caps if c not in ALLOWED})
    if unknown:
        raise ValueError(f"未知能力：{', '.join(unknown)}")
    return {
        "id": key,
        "platform": platform,
        "label": (label or "")[:40],
        "caps": sorted(set(caps)),
    }


def hello(url: str, body: dict, cookie: str = "", timeout: float = 5.0, ssl_ctx=None) -> dict:
    """POST 到 /house/device/hello；失败抛异常，由调用方决定要不要吞。"""
    data = json.dumps(body, ensure_ascii=False).encode("utf-8")
    headers = {"Content-Type": "application/json"}
    if cookie:
        headers["Cookie"] = cookie
    req = urllib.request.Request(url, data=data, headers=headers, method="POST")
    with urllib.request.urlopen(req, timeout=timeout, context=ssl_ctx) as resp:  # noqa: S310
        return json.loads(resp.read().decode("utf-8") or "{}")
