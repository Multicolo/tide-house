#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""配置层鉴权 · 自测（stdio HTTP + WSGI 两套实现都测）

跑法：python panel/test_auth.py
覆盖：不设令牌时行为不变 / 设令牌后无令牌 401 / Bearer 头可过 / X-Tide-Token 可过 /
      query 参数可过 / 错令牌 401 / 页面本身不拦（好让前端弹输入框）/ WSGI 版同样规则。
"""

from __future__ import annotations

import io
import json
import sys
import tempfile
import threading
import urllib.error
import urllib.request
from pathlib import Path
from wsgiref.util import setup_testing_defaults

sys.path.insert(0, str(Path(__file__).resolve().parent))
import server  # noqa: E402
import wsgi  # noqa: E402

FAILS: list[str] = []
TOKEN = "tide-abc-123"


def check(name: str, cond: bool, detail: str = "") -> None:
    print(f"  {'ok  ' if cond else 'FAIL'} {name}" + (f"  · {detail}" if detail else ""))
    if not cond:
        FAILS.append(name)


def call(base: str, path: str, headers: dict | None = None) -> tuple[int, dict]:
    req = urllib.request.Request(base + path, headers=headers or {})
    try:
        with urllib.request.urlopen(req, timeout=6) as r:  # noqa: S310
            return r.status, json.loads(r.read().decode("utf-8") or "{}")
    except urllib.error.HTTPError as exc:
        raw = exc.read().decode("utf-8") or "{}"
        try:
            return exc.code, json.loads(raw)
        except ValueError:
            return exc.code, {"raw": raw[:40]}


def wsgi_call(app, path: str, headers: dict | None = None, query: str = ""):
    environ: dict = {}
    setup_testing_defaults(environ)
    environ.update({"REQUEST_METHOD": "GET", "PATH_INFO": path, "QUERY_STRING": query,
                    "CONTENT_LENGTH": "0", "wsgi.input": io.BytesIO(b"")})
    environ.update(headers or {})
    captured: dict = {}

    def start(resp_status, resp_headers):
        captured["status"] = resp_status
        captured["headers"] = resp_headers

    body = b"".join(app(environ, start))
    code = int(captured["status"].split()[0])
    text = body.decode("utf-8") or ""
    try:
        return code, json.loads(text)
    except ValueError:
        return code, {"raw": text[:200]}


def main() -> int:
    tmp = Path(tempfile.mkdtemp(prefix="tide-auth-"))
    (tmp / "config").mkdir()
    (tmp / "plugin_data" / server.PLUGIN).mkdir(parents=True)

    print("[1] 不设令牌：行为不变")
    server.Handler.token = ""
    server.Handler.store = server.ConfigStore(tmp, server.PLUGIN)
    server.Handler.assets = server.AssetStore(tmp, server.PLUGIN)
    httpd = server.ThreadingHTTPServer(("127.0.0.1", 0), server.Handler)
    base = f"http://127.0.0.1:{httpd.server_address[1]}"
    threading.Thread(target=httpd.serve_forever, daemon=True).start()
    try:
        code, data = call(base, "/api/status")
        check("无令牌也能读", code == 200 and data.get("ok") is True, str(code))
    finally:
        httpd.shutdown()
        httpd.server_close()

    print("[2] 设了令牌：三种带法都能过")
    server.Handler.token = TOKEN
    server.Handler.store = server.ConfigStore(tmp, server.PLUGIN)
    server.Handler.assets = server.AssetStore(tmp, server.PLUGIN)
    httpd = server.ThreadingHTTPServer(("127.0.0.1", 0), server.Handler)
    base = f"http://127.0.0.1:{httpd.server_address[1]}"
    threading.Thread(target=httpd.serve_forever, daemon=True).start()
    try:
        code, data = call(base, "/api/status")
        check("不带令牌 401", code == 401, str(code))
        check("401 有中文原因", "令牌" in data.get("error", ""), data.get("error", ""))
        code, data = call(base, "/api/status", {"Authorization": f"Bearer {TOKEN}"})
        check("Bearer 头可过", code == 200, str(code))
        code, data = call(base, "/api/status", {"X-Tide-Token": TOKEN})
        check("X-Tide-Token 可过", code == 200, str(code))
        code, data = call(base, f"/api/status?token={TOKEN}")
        check("query 参数可过", code == 200, str(code))
        code, data = call(base, "/api/status", {"X-Tide-Token": "wrong"})
        check("错令牌 401", code == 401, str(code))

        req = urllib.request.Request(base + "/")
        with urllib.request.urlopen(req, timeout=6) as r:  # noqa: S310
            html = r.read().decode("utf-8")
        check("页面本身不拦（前端要能弹输入框）", r.status == 200 and "潮汐小屋 · 配置" in html, str(r.status))
        check("页面里有令牌处理", "X-Tide-Token" in html)
    finally:
        httpd.shutdown()
        httpd.server_close()

    print("[3] WSGI 版同样规则")
    app = wsgi.make_app(tmp, server.PLUGIN, token=TOKEN)
    code, data = wsgi_call(app, "/api/status")
    check("不带令牌 401", code == 401, str(code))
    code, data = wsgi_call(app, "/api/status", {"HTTP_X_TIDE_TOKEN": TOKEN})
    check("头带令牌 200", code == 200, str(code))
    code, data = wsgi_call(app, "/api/status", query=f"token={TOKEN}")
    check("query 带令牌 200", code == 200, str(code))
    code, data = wsgi_call(app, "/api/status", {"HTTP_AUTHORIZATION": f"Bearer {TOKEN}"})
    check("Bearer 200", code == 200, str(code))
    no_token_app = wsgi.make_app(tmp, server.PLUGIN)
    code, data = wsgi_call(no_token_app, "/api/status")
    check("不设令牌时放行", code == 200, str(code))
    code, page = wsgi_call(app, "/")
    check("WSGI 页面不拦", code == 200 and "潮汐小屋" in str(page.get("raw", "")), str(code))

    print()
    if FAILS:
        print("FAILED:", ", ".join(FAILS))
        return 1
    print("ALL OK")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
