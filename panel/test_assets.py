#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""潮汐小屋配置层 · 素材导入自测（只用标准库，不联网）。

跑法：python panel/test_assets.py
覆盖：上传表情包/房间背景/Live2D（含子目录）/ 列表 / 同名覆盖会备份 /
      扩展名白名单 / 体积上限 / 目录穿越 / 未知类型 / 空请求。
"""

from __future__ import annotations

import json
import sys
import tempfile
import threading
import urllib.error
import urllib.parse
import urllib.request
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
import server  # noqa: E402

FAILS: list[str] = []


def check(name: str, cond: bool, detail: str = "") -> None:
    print(f"  {'ok  ' if cond else 'FAIL'} {name}" + (f"  · {detail}" if detail else ""))
    if not cond:
        FAILS.append(name)


def call(base: str, path: str, method: str = "GET", body: bytes | None = None,
         headers: dict[str, str] | None = None) -> tuple[int, dict]:
    req = urllib.request.Request(base + path, data=body, method=method, headers=headers or {})
    try:
        with urllib.request.urlopen(req, timeout=8) as r:  # noqa: S310
            return r.status, json.loads(r.read().decode("utf-8"))
    except urllib.error.HTTPError as exc:
        return exc.code, json.loads(exc.read().decode("utf-8") or "{}")


def upload(base: str, kind: str, name: str, data: bytes, sub: str = "") -> tuple[int, dict]:
    query = urllib.parse.urlencode({"kind": kind, "sub": sub})
    return call(base, "/api/assets?" + query, "POST", body=data,
                headers={"X-File-Name": urllib.parse.quote(name)})


def main() -> int:
    tmp = Path(tempfile.mkdtemp(prefix="tide-assets-"))
    (tmp / "config").mkdir()
    (tmp / "plugin_data" / server.PLUGIN).mkdir(parents=True)
    (tmp / "plugins" / server.PLUGIN / "views" / "house").mkdir(parents=True)

    server.Handler.store = server.ConfigStore(tmp, server.PLUGIN)
    server.Handler.assets = server.AssetStore(tmp, server.PLUGIN)
    httpd = server.ThreadingHTTPServer(("127.0.0.1", 0), server.Handler)
    base = f"http://127.0.0.1:{httpd.server_address[1]}"
    threading.Thread(target=httpd.serve_forever, daemon=True).start()

    png = b"\x89PNG\r\n\x1a\n" + b"x" * 64
    try:
        print("[1] 初始列表是空的")
        code, data = call(base, "/api/assets?kind=sticker")
        check("200", code == 200, str(data))
        check("0 个", data.get("count") == 0, str(data.get("count")))

        print("[2] 上传表情包")
        code, data = upload(base, "sticker", "开心.png", png)
        check("200", code == 200, str(data))
        target = tmp / "plugin_data" / server.PLUGIN / "stickers" / "开心.png"
        check("落盘", target.is_file(), str(target))
        check("字节数对", data.get("bytes") == len(png), str(data.get("bytes")))
        code, data = call(base, "/api/assets?kind=sticker")
        check("列表里有 1 个", data.get("count") == 1, str(data))

        print("[3] 同名覆盖要备份")
        code, data = upload(base, "sticker", "开心.png", png + b"v2")
        check("200", code == 200)
        check("有备份", bool(data.get("backup")) and Path(data["backup"]).is_file(), data.get("backup", ""))
        check("内容被替换", target.read_bytes().endswith(b"v2"))

        print("[4] 扩展名白名单")
        code, data = upload(base, "sticker", "木马.exe", b"MZ")
        check("400", code == 400, str(data))
        check("报出可用扩展名", "png" in data.get("error", ""), data.get("error", ""))

        print("[5] 体积上限")
        code, data = upload(base, "sticker", "巨大.png", b"x" * (4 * 1024 * 1024 + 1))
        check("400", code == 400, str(data))
        check("报出上限", "4MB" in data.get("error", ""), data.get("error", ""))

        print("[6] 目录穿越")
        code, data = upload(base, "sticker", "../逃出去.png", png)
        check("400", code == 400, str(data))
        escaped = tmp / "plugin_data" / server.PLUGIN / "逃出去.png"
        check("没有落到上级目录", not escaped.exists())
        code, data = upload(base, "sticker", "a/b.png", png)
        check("文件名里带斜杠被拒", code == 400, str(data))

        print("[7] 未知类型 / 空请求")
        code, data = upload(base, "wallet", "a.png", png)
        check("400", code == 400, str(data))
        check("列出可选类型", "sticker" in data.get("error", ""), data.get("error", ""))
        code, data = call(base, "/api/assets?kind=sticker", "POST", body=b"")
        check("空请求 400", code == 400, str(data))

        print("[8] Live2D 要子目录")
        code, data = upload(base, "live2d", "model3.json", b"{}")
        check("缺子目录 400", code == 400, str(data))
        code, data = upload(base, "live2d", "model3.json", b'{"Version":3}', sub="tide")
        check("带子目录 200", code == 200, str(data))
        want = tmp / "plugins" / server.PLUGIN / "views" / "house" / "live2d" / "tide" / "model3.json"
        check("落到插件目录", want.is_file(), str(want))
        code, data = upload(base, "live2d", "x.moc3", b"\x00\x01", sub="../evil")
        check("子目录穿越被拒", code == 400, str(data))

        print("[9] 房间背景")
        code, data = upload(base, "background", "kitchen.jpg", b"\xff\xd8\xff" + b"j" * 32)
        check("200", code == 200, str(data))
        code, data = call(base, "/api/assets?kind=background")
        check("列表 1 个", data.get("count") == 1, str(data))
        check("目录指向 rooms", "rooms" in data.get("folder", ""), data.get("folder", ""))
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
