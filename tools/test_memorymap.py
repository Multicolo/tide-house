#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""记忆星图 · 自测（只用标准库，起一个假记忆接口）

跑法：python tools/test_memorymap.py
覆盖：没配地址→不可用+原因 / 读到列表→聚类 / 各种字段名都能认 /
      空库要说清「通了但没数据」/ HTTP 500、连不上、非 JSON 都要明说 /
      裸数组与包在 items/memories/data 里都能读 / 坏条目跳过而不是整体失败。
"""

from __future__ import annotations

import json
import sys
import threading
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))

from astrbot_plugin_tide_house.house import memorymap as mm  # noqa: E402

FAILS: list[str] = []


def check(name: str, cond: bool, detail: str = "") -> None:
    print(f"  {'ok  ' if cond else 'FAIL'} {name}" + (f"  · {detail}" if detail else ""))
    if not cond:
        FAILS.append(name)


def stub(payload: object, code: int = 200, raw_text: str | None = None):
    class Handler(BaseHTTPRequestHandler):
        def do_GET(self):  # noqa: N802
            body = (raw_text if raw_text is not None else json.dumps(payload, ensure_ascii=False)).encode("utf-8")
            self.send_response(code)
            self.send_header("Content-Type", "application/json; charset=utf-8")
            self.send_header("Content-Length", str(len(body)))
            self.end_headers()
            self.wfile.write(body)

        def log_message(self, *a):
            return

    httpd = ThreadingHTTPServer(("127.0.0.1", 0), Handler)
    threading.Thread(target=httpd.serve_forever, daemon=True).start()
    return httpd, f"http://127.0.0.1:{httpd.server_address[1]}"


def main() -> int:
    print("[1] 没配地址")
    rep = mm.build("")
    check("available=False", rep["available"] is False)
    check("说明写清要配什么", "memory_api_base" in rep["reason"], rep["reason"])
    check("ok 仍为 True（不是报错）", rep["ok"] is True)

    print("[2] 正常读到记忆")
    payload = [
        {"text": "她第一次学会煎蛋", "topic": "厨房", "importance": 0.9},
        {"text": "阳台上的贝壳是捡回来的", "topic": "阳台", "importance": 0.4},
        {"text": "她又忘了关灯", "topic": "厨房", "importance": 0.2},
    ]
    httpd, base = stub(payload)
    try:
        rep = mm.build(base)
        check("available=True", rep["available"] is True, str(rep.get("reason", "")))
        check("总条数 3", rep["total"] == 3, str(rep["total"]))
        topics = {c["topic"]: c["count"] for c in rep["clusters"]}
        check("厨房 2 条", topics.get("厨房") == 2, str(topics))
        check("阳台 1 条", topics.get("阳台") == 1)
        kitchen = next(c for c in rep["clusters"] if c["topic"] == "厨房")
        check("簇内按重要度排", kitchen["items"][0]["text"].startswith("她第一次"), kitchen["top"])
        check("有顶层摘要", kitchen["top"].startswith("她第一次"))
    finally:
        httpd.shutdown()
        httpd.server_close()

    print("[3] 字段名兼容")
    variants = {
        "memories": [{"summary": "用 summary 也行", "tag": "测试"}],
        "data": [{"content": "用 content 也行", "cluster": "测试"}],
    }
    httpd, base = stub(variants)
    try:
        rep = mm.build(base)
        check("包在 memories 里能读", rep["available"] is True and rep["total"] == 1, str(rep))
    finally:
        httpd.shutdown()
        httpd.server_close()
    httpd, base = stub({"items": [{"text": "裸字段", "category": "分类"}]})
    try:
        rep = mm.build(base)
        check("包在 items 里能读", rep["total"] == 1 and rep["clusters"][0]["topic"] == "分类", str(rep["clusters"][:1]))
    finally:
        httpd.shutdown()
        httpd.server_close()

    print("[4] 空库要说清楚")
    httpd, base = stub([])
    try:
        rep = mm.build(base)
        check("available=True（接口是通的）", rep["available"] is True)
        check("total=0", rep["total"] == 0)
        check("note 说明可能是空库或字段对不上", "空库" in rep.get("note", ""), rep.get("note", ""))
    finally:
        httpd.shutdown()
        httpd.server_close()

    print("[5] 失败必须明说，不能装作没数据")
    httpd, base = stub({"error": "boom"}, code=500)
    try:
        rep = mm.build(base)
        check("500 → 不可用", rep["available"] is False)
        check("点名 HTTP 500", "500" in rep["reason"], rep["reason"])
    finally:
        httpd.shutdown()
        httpd.server_close()

    rep = mm.build("http://127.0.0.1:1")
    check("连不上 → 不可用", rep["available"] is False)
    check("说明是连不上", "连不上" in rep["reason"], rep["reason"])

    httpd, base = stub(None, raw_text="not json at all")
    try:
        rep = mm.build(base)
        check("非 JSON → 不可用", rep["available"] is False)
        check("说明不是 JSON", "JSON" in rep["reason"], rep["reason"])
    finally:
        httpd.shutdown()
        httpd.server_close()

    print("[6] 坏条目跳过，不整体失败")
    mixed = [{"text": "好的"}, {"nope": 1}, "字符串", {"text": ""}]
    items = mm.normalize(mixed)
    check("只留下有效 1 条", len(items) == 1, str(items))
    check("没名字的归到未分类", mm.normalize([{"text": "x"}])[0]["topic"] == mm.UNCLASSIFIED)

    print()
    if FAILS:
        print("FAILED:", ", ".join(FAILS))
        return 1
    print("ALL OK")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
