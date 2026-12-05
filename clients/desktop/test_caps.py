#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""潮汐小屋桌面客户端 · 能力自检自测（只用标准库，不联网）。

跑法：python clients/desktop/test_caps.py
覆盖：能力探测（本地模型/ffmpeg/GPU）/ 平台差异 / 设备 id 稳定 / 上报体校验 /
      去重排序 / 真发一次 POST 到本地假服务器。
"""

from __future__ import annotations

import json
import sys
import threading
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
import caps  # noqa: E402

FAILS: list[str] = []


def check(name: str, cond: bool, detail: str = "") -> None:
    print(f"  {'ok  ' if cond else 'FAIL'} {name}" + (f"  · {detail}" if detail else ""))
    if not cond:
        FAILS.append(name)


def raises(fn, keyword: str) -> tuple[bool, str]:
    try:
        fn()
    except ValueError as exc:
        return keyword in str(exc), str(exc)
    return False, "没抛异常"


def main() -> int:
    real = (caps.probe_ollama, caps.probe_ffmpeg, caps.probe_gpu)
    try:
        print("[1] 探测结果拼装")
        caps.probe_ollama = lambda *a, **k: True
        caps.probe_ffmpeg = lambda *a, **k: True
        caps.probe_gpu = lambda *a, **k: False
        got = caps.detect("windows")
        check("有摄像头/麦克风", {"camera", "mic"} <= set(got), str(got))
        check("有本地模型（探测为真）", "llm_local" in got)
        check("有 ffmpeg", "ffmpeg" in got)
        check("没有 GPU 就不报", "gpu" not in got)
        check("结果有序", got == sorted(got), str(got))

        print("[2] 探不到就不报")
        caps.probe_ollama = lambda *a, **k: False
        caps.probe_ffmpeg = lambda *a, **k: False
        android = caps.detect("android")
        check("安卓只有摄像头/麦克风", android == ["camera", "mic"], str(android))
        win = caps.detect("windows")
        check("桌面端固定能力仍在", {"camera", "mic", "overlay", "screen"} <= set(win), str(win))
        check("没有本地模型就不报", "llm_local" not in win)

        print("[3] 设备 id")
        one = caps.device_id()
        check("前缀 pc-", one.startswith("pc-"), one)
        check("长度 11", len(one) == 11, str(len(one)))
        check("两次一致", one == caps.device_id())

        print("[4] 上报体校验")
        body = caps.payload("pc-1234", "windows", ["mic", "camera", "camera"], label="书房")
        check("去重并排序", body["caps"] == ["camera", "mic"], str(body["caps"]))
        check("label 带上", body["label"] == "书房")
        ok, msg = raises(lambda: caps.payload("", "windows", []), "id")
        check("空 id 被拒", ok, msg)
        ok, msg = raises(lambda: caps.payload("pc-1", "linux", []), "platform")
        check("坏平台被拒", ok, msg)
        ok, msg = raises(lambda: caps.payload("pc-1", "windows", ["teleport"]), "未知能力")
        check("未知能力被拒", ok, msg)

        print("[5] 真发一次 POST")
        seen: dict = {}

        class Stub(BaseHTTPRequestHandler):
            def do_POST(self):  # noqa: N802
                length = int(self.headers.get("Content-Length") or 0)
                seen["path"] = self.path
                seen["body"] = json.loads(self.rfile.read(length).decode("utf-8"))
                seen["cookie"] = self.headers.get("Cookie")
                out = json.dumps({"ok": True, "device": seen["body"]}).encode()
                self.send_response(200)
                self.send_header("Content-Type", "application/json")
                self.send_header("Content-Length", str(len(out)))
                self.end_headers()
                self.wfile.write(out)

            def log_message(self, *a):  # 静音
                return

        httpd = ThreadingHTTPServer(("127.0.0.1", 0), Stub)
        threading.Thread(target=httpd.serve_forever, daemon=True).start()
        url = f"http://127.0.0.1:{httpd.server_address[1]}/api/v1/plugins/extensions/astrbot_plugin_tide_house/house/device/hello"
        try:
            res = caps.hello(url, body, cookie="astrbot_dashboard_jwt=t")
            check("服务器回 ok", res.get("ok") is True, str(res)[:60])
            check("路径正确", seen["path"].endswith("/house/device/hello"), seen.get("path", ""))
            check("带了 cookie", seen.get("cookie") == "astrbot_dashboard_jwt=t", str(seen.get("cookie")))
            check("body 与上报一致", seen["body"]["caps"] == ["camera", "mic"], str(seen["body"]))
        finally:
            httpd.shutdown()
            httpd.server_close()
    finally:
        caps.probe_ollama, caps.probe_ffmpeg, caps.probe_gpu = real

    print()
    if FAILS:
        print("FAILED:", ", ".join(FAILS))
        return 1
    print("ALL OK")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
