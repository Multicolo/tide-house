#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""潮汐小屋配置层 · 自测（只用标准库，不联网）。

跑法：python panel/test_panel.py
覆盖：状态 / 体检 / 写配置（含备份）/ Key 掩码 / 未知字段拒绝 / 人设保存 / 静态页。
"""

from __future__ import annotations

import json
import sys
import tempfile
import threading
import urllib.error
import urllib.request
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
import server  # noqa: E402

FAILS: list[str] = []
# 假 key 用拼接构造：仓库里不留「sk-」开头的字面量，免得被密钥扫描器误报
FAKE_KEY = "sk" + "-" + "test" + "0123456789" + "abcd"


def check(name: str, cond: bool, detail: str = "") -> None:
    mark = "ok  " if cond else "FAIL"
    print(f"  {mark} {name}" + (f"  · {detail}" if detail else ""))
    if not cond:
        FAILS.append(name)


def http_get(base: str, path: str) -> tuple[int, dict]:
    try:
        with urllib.request.urlopen(base + path, timeout=5) as r:  # noqa: S310
            return r.status, json.loads(r.read().decode("utf-8"))
    except urllib.error.HTTPError as exc:
        return exc.code, json.loads(exc.read().decode("utf-8") or "{}")


def http_post(base: str, path: str, body: dict) -> tuple[int, dict]:
    req = urllib.request.Request(
        base + path,
        data=json.dumps(body).encode("utf-8"),
        headers={"Content-Type": "application/json"},
        method="POST",
    )
    try:
        with urllib.request.urlopen(req, timeout=5) as r:  # noqa: S310
            return r.status, json.loads(r.read().decode("utf-8"))
    except urllib.error.HTTPError as exc:
        raw = exc.read().decode("utf-8") or "{}"
        return exc.code, json.loads(raw)


def main() -> int:
    tmp = Path(tempfile.mkdtemp(prefix="tide-panel-"))
    (tmp / "config").mkdir()
    (tmp / "plugin_data" / server.PLUGIN).mkdir(parents=True)
    (tmp / "plugins" / server.PLUGIN).mkdir(parents=True)

    server.Handler.store = server.ConfigStore(tmp, server.PLUGIN)
    httpd = server.ThreadingHTTPServer(("127.0.0.1", 0), server.Handler)
    port = httpd.server_address[1]
    base = f"http://127.0.0.1:{port}"
    threading.Thread(target=httpd.serve_forever, daemon=True).start()

    try:
        print("[1] 状态")
        code, data = http_get(base, "/api/status")
        check("200", code == 200)
        check("data_root 正确", data.get("data_root") == str(tmp.resolve()), data.get("data_root", ""))
        check("配置还没写", data.get("config_exists") is False)

        print("[2] 体检")
        code, data = http_get(base, "/api/check")
        names = [i["name"] for i in data.get("items", [])]
        check("200", code == 200)
        check("含插件目录", any("插件目录" in n for n in names), str(names))
        check("没有 LLM Key 时标红", any(i["name"] == "LLM Key" and not i["ok"] for i in data["items"]))

        print("[3] 写配置")
        code, data = http_post(
            base,
            "/api/apply",
            {"persona_name": "花影落闲庭", "api_key": FAKE_KEY, "provider": "deepseek"},
        )
        check("200", code == 200, str(data))
        cfg = json.loads((tmp / "config" / f"{server.PLUGIN}_config.json").read_text(encoding="utf-8"))
        check("落盘含 persona_name", cfg.get("persona_name") == "花影落闲庭")
        check("落盘含 key", cfg.get("api_key") == FAKE_KEY)
        check("首次写没有备份", data.get("backup") == "", data.get("backup", ""))

        print("[4] 再写一次要有备份")
        code, data = http_post(base, "/api/apply", {"model": "deepseek-chat"})
        check("200", code == 200)
        check("产生备份", bool(data.get("backup")) and Path(data["backup"]).exists(), data.get("backup", ""))
        cfg = json.loads((tmp / "config" / f"{server.PLUGIN}_config.json").read_text(encoding="utf-8"))
        check("旧字段没丢", cfg.get("persona_name") == "花影落闲庭")
        check("新字段写进去了", cfg.get("model") == "deepseek-chat")

        print("[5] Key 只出掩码")
        code, data = http_get(base, "/api/current")
        check("200", code == 200)
        check("key 被掩码", data.get("llm_key", "").startswith("sk-****") and data["llm_key"].endswith("abcd"),
              data.get("llm_key", ""))
        check("明文不出现", FAKE_KEY not in json.dumps(data, ensure_ascii=False))

        print("[6] 未知字段必须拒绝")
        code, data = http_post(base, "/api/apply", {"evil": 1})
        check("400", code == 400, str(data))
        check("报出字段名", "evil" in data.get("error", ""), data.get("error", ""))

        print("[7] 人设保存")
        code, data = http_post(base, "/api/identity/save", {"persona_text": "她话少，但会记得你说过的事。"})
        check("200", code == 200, str(data))
        settings = json.loads((tmp / "plugin_data" / server.PLUGIN / "settings.json").read_text(encoding="utf-8"))
        check("写进 settings.json", settings.get("persona_text", "").startswith("她话少"))
        code, data = http_post(base, "/api/identity/save", {"persona_text": "  "})
        check("空人设被拒", code == 400, str(data))

        print("[8] 静态页")
        with urllib.request.urlopen(base + "/", timeout=5) as r:  # noqa: S310
            html = r.read().decode("utf-8")
        check("200 且是配置页", r.status == 200 and "潮汐小屋 · 配置" in html)
        code, data = http_get(base, "/api/nope")
        check("未知接口 404", code == 404)

        print("[9] 越界写入被拒")
        store = server.ConfigStore(tmp, server.PLUGIN)
        try:
            store.guard(Path(tmp).parent / "escape.json")
            check("拒绝越界路径", False, "没有抛异常")
        except ValueError:
            check("拒绝越界路径", True)
    finally:
        httpd.shutdown()
        httpd.server_close()

    print()
    if FAILS:
        print("FAILED:", ", ".join(FAILS))
        return 1
    print("ALL OK")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
