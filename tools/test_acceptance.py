#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""部署验收脚本 · 自测（只用标准库，起一个假面板）

跑法：python tools/test_acceptance.py
覆盖：健康面板全过 / 旧版本面板被抓出（缺接口 + 返回旧标识）/ 全 404 不崩且全红。
"""

from __future__ import annotations

import json
import sys
import threading
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
import acceptance  # noqa: E402

FAILS: list[str] = []
OLD_NAME = "\u5927\u80a5\u9c7c"  # 防止本文件被自身扫描器判成旧名


def check(name: str, cond: bool, detail: str = "") -> None:
    print(f"  {'ok  ' if cond else 'FAIL'} {name}" + (f"  · {detail}" if detail else ""))
    if not cond:
        FAILS.append(name)


def make_server(mode: str):
    ext = f"/api/v1/plugins/extensions/{acceptance.PLUGIN}"

    class Stub(BaseHTTPRequestHandler):
        def log_message(self, *a):
            return

        def _json(self, data, code=200):
            body = json.dumps(data, ensure_ascii=False).encode("utf-8")
            self.send_response(code)
            self.send_header("Content-Type", "application/json; charset=utf-8")
            self.send_header("Content-Length", str(len(body)))
            self.end_headers()
            self.wfile.write(body)

        def _html(self, text, code=200):
            body = text.encode("utf-8")
            self.send_response(code)
            self.send_header("Content-Type", "text/html; charset=utf-8")
            self.send_header("Content-Length", str(len(body)))
            self.end_headers()
            self.wfile.write(body)

        def do_GET(self):  # noqa: N802
            path = self.path
            if mode == "dead":
                self._json({"ok": False, "error": "not found"}, 404)
                return
            if mode == "old":
                if path.endswith("/views/house"):
                    self._json({"ok": True, "content_path": "/x/1"})
                elif path == ext + "/house/state":
                    self._json({"ok": True, "state": {"room": "living", "note": OLD_NAME}})
                else:
                    self._json({"ok": False, "error": "no such route"}, 404)
                return
            # healthy
            if path.endswith("/views/house"):
                self._json({"ok": True, "content_path": "/x/1"})
            elif path == ext + "/house/state":
                self._json({"ok": True, "state": {"room": "living"}})
            elif path == ext + "/house/insight":
                self._json({"ok": True, "vitals": [], "summary": {}, "overview": {}, "gallery": {}})
            elif path == ext + "/house/capabilities":
                self._json({"ok": True, "mode": "server_only",
                            "features": {"chat": {"route": "cloud"}}})
            elif path == ext + "/house/diagnose":
                self._json({"ok": True, "version": {"plugin": "1.4.0"}, "files": {}, "problems": [], "healthy": True})
            elif path == ext + "/house/life":
                self._html(f"<!doctype html><html><title>{acceptance.DISPLAY}</title></html>")
            else:
                self._json({"ok": False, "error": "not found"}, 404)

    httpd = ThreadingHTTPServer(("127.0.0.1", 0), Stub)
    threading.Thread(target=httpd.serve_forever, daemon=True).start()
    return httpd, f"http://127.0.0.1:{httpd.server_address[1]}"


def main() -> int:
    print("[1] 健康面板：全过")
    httpd, base = make_server("healthy")
    try:
        rep = acceptance.run(base, timeout=5)
        check("ok", rep["ok"] is True, f"failed={rep['failed']}")
        check("检查 7 项", rep["checked"] == 7, str(rep["checked"]))
        names = [i["name"] for i in rep["items"]]
        check("覆盖四个接口", {"插件页入口", "实时状态", "生命/画廊/控制台数据", "设备能力路由"} <= set(names), str(names))
    finally:
        httpd.shutdown()
        httpd.server_close()

    print("[2] 旧版本面板：缺接口 + 旧标识")
    httpd, base = make_server("old")
    try:
        rep = acceptance.run(base, timeout=5)
        check("整体不通过", rep["ok"] is False)
        bad = {i["name"] for i in rep["items"] if not i["ok"]}
        check("抓到生命数据缺失", "生命/画廊/控制台数据" in bad, str(sorted(bad)))
        check("抓到设备契约缺失", "设备能力路由" in bad)
        check("抓到旧标识", "响应不含旧标识" in bad, str(sorted(bad)))
        check("每条失败都有原因", all(i["why"] for i in rep["items"] if not i["ok"]))
    finally:
        httpd.shutdown()
        httpd.server_close()

    print("[3] 全 404：不崩，全红")
    httpd, base = make_server("dead")
    try:
        rep = acceptance.run(base, timeout=5)
        check("整体不通过", rep["ok"] is False)
        check("七项全失败", rep["failed"] == 7, str(rep["failed"]))
    finally:
        httpd.shutdown()
        httpd.server_close()

    print("[4] 连不上：不抛异常")
    rep = acceptance.run("http://127.0.0.1:1", timeout=2)
    check("返回报告而不是崩", isinstance(rep, dict) and rep["ok"] is False, str(rep.get("failed")))

    print()
    if FAILS:
        print("FAILED:", ", ".join(FAILS))
        return 1
    print("ALL OK")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
