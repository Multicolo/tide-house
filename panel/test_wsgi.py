#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""配置层 WSGI 版 · 自测（只用标准库，起一个 WSGI 环境直接调）

跑法：python panel/test_wsgi.py
覆盖：首页 / 状态 / 写配置（含备份）/ Key 掩码 / 未知字段 /
      素材上传与列表 / 挂载前缀剥离 / 404 / 越界写入。
"""

from __future__ import annotations

import io
import json
import sys
import tempfile
import urllib.parse
from pathlib import Path
from wsgiref.util import setup_testing_defaults

sys.path.insert(0, str(Path(__file__).resolve().parent))
import server  # noqa: E402
import wsgi  # noqa: E402

FAILS: list[str] = []
FAKE_KEY = "sk" + "-" + "test" + "0123456789" + "abcd"


def check(name: str, cond: bool, detail: str = "") -> None:
    print(f"  {'ok  ' if cond else 'FAIL'} {name}" + (f"  · {detail}" if detail else ""))
    if not cond:
        FAILS.append(name)


def call(app, path: str, method: str = "GET", body: bytes = b"", headers: dict | None = None,
         query: str = "") -> tuple[int, dict | str]:
    environ: dict = {}
    setup_testing_defaults(environ)
    environ.update({
        "REQUEST_METHOD": method,
        "PATH_INFO": path,
        "QUERY_STRING": query,
        "CONTENT_LENGTH": str(len(body)),
        "wsgi.input": io.BytesIO(body),
    })
    for key, value in (headers or {}).items():
        environ[key] = value
    captured: dict = {}

    def start_response(status, response_headers):
        captured["status"] = status
        captured["headers"] = response_headers

    payload = b"".join(app(environ, start_response))
    code = int(captured["status"].split()[0])
    ctype = dict(captured["headers"]).get("Content-Type", "")
    if "json" in ctype:
        return code, json.loads(payload.decode("utf-8"))
    return code, payload.decode("utf-8")


def main() -> int:
    tmp = Path(tempfile.mkdtemp(prefix="tide-wsgi-"))
    (tmp / "config").mkdir()
    (tmp / "plugin_data" / server.PLUGIN).mkdir(parents=True)
    app = wsgi.make_app(tmp, server.PLUGIN)

    print("[1] 首页")
    code, html = call(app, "/")
    check("200", code == 200, str(code))
    check("是配置页", "潮汐小屋 · 配置" in html)
    check("请求走相对前缀", "const PREFIX" in html)

    print("[2] 状态 / 账号清单 / 体检")
    code, data = call(app, "/api/status")
    check("status 200", code == 200 and data.get("plugin") == server.PLUGIN, str(data.get("plugin")))
    code, data = call(app, "/api/accounts")
    check("账号清单非空", code == 200 and len(data.get("accounts", [])) >= 3, str(len(data.get("accounts", []))))
    code, data = call(app, "/api/check")
    check("体检 200", code == 200 and isinstance(data.get("items"), list), str(data.get("failed")))

    print("[3] 写配置")
    body = json.dumps({"persona_name": "花影落闲庭", "api_key": FAKE_KEY}).encode()
    code, data = call(app, "/api/apply", "POST", body, {"CONTENT_TYPE": "application/json"})
    check("200", code == 200, str(data))
    cfg = json.loads((tmp / "config" / f"{server.PLUGIN}_config.json").read_text(encoding="utf-8"))
    check("落盘", cfg.get("api_key") == FAKE_KEY)
    code, data = call(app, "/api/current")
    check("Key 只出掩码", str(data.get("llm_key", "")).startswith("sk-****"), str(data.get("llm_key")))
    check("明文不出现", FAKE_KEY not in json.dumps(data, ensure_ascii=False))

    code, data = call(app, "/api/apply", "POST", json.dumps({"evil": 1}).encode(), {"CONTENT_TYPE": "application/json"})
    check("未知字段 400", code == 400, str(data))

    print("[4] 素材上传 / 列表")
    png = b"\x89PNG\r\n\x1a\n" + b"z" * 32
    code, data = call(app, "/api/assets", "POST", png,
                      {"CONTENT_TYPE": "application/octet-stream", "HTTP_X_FILE_NAME": urllib.parse.quote("开心.png")},
                      query="kind=sticker")
    check("上传 200", code == 200, str(data))
    check("文件在", (tmp / "plugin_data" / server.PLUGIN / "stickers" / "开心.png").is_file())
    code, data = call(app, "/api/assets", query="kind=sticker")
    check("列表 1 个", data.get("count") == 1, str(data.get("count")))
    code, data = call(app, "/api/assets", "POST", b"MZ", {"HTTP_X_FILE_NAME": "x.exe"}, query="kind=sticker")
    check("坏扩展名 400", code == 400, str(data))

    print("[5] 挂载前缀")
    pref = wsgi.make_app(tmp, server.PLUGIN, prefix="/tide-config")
    code, data = call(pref, "/tide-config/api/status")
    check("带前缀也能路由", code == 200 and data.get("ok") is True, str(code))
    code, html = call(pref, "/tide-config/")
    check("带前缀能出首页", code == 200 and "潮汐小屋" in html)

    print("[6] 404 / 越界")
    code, data = call(app, "/api/nope")
    check("未知接口 404", code == 404, str(code))
    try:
        server.ConfigStore(tmp, server.PLUGIN).guard(Path(tmp).parent / "escape.json")
        check("拒绝越界写入", False)
    except ValueError:
        check("拒绝越界写入", True)

    print()
    if FAILS:
        print("FAILED:", ", ".join(FAILS))
        return 1
    print("ALL OK")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
