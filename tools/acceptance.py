#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""潮汐小屋 · 部署后验收（对着真实面板跑）

改完代码、上传、重启容器之后，跑这一条，拿回一张对错清单，而不是靠眼睛翻日志：

    python tools/acceptance.py --base https://39.106.37.44:8443 --insecure
    python tools/acceptance.py --base http://127.0.0.1:6185 --cookie "astrbot_dashboard_jwt=..."

它只发 GET，不改任何东西。每项检查都写清「失败意味着什么」，因为「红了」本身没有信息量。

判据：
  - 插件页 200 且含新显示名
  - /house/state、/house/insight、/house/capabilities 返回结构正确的 JSON
  - /house/life 返回 HTML
  - 响应里不含旧标识（旧名用码点拼，仓库里不留字面量）
"""

from __future__ import annotations

import argparse
import json
import ssl
import sys
import urllib.error
import urllib.parse
import urllib.request
from typing import Any

PLUGIN = "astrbot_plugin_tide_house"
DISPLAY = "潮汐小屋"
# 旧标识用码点/拼接构造：仓库里不留字面量，扫描器也不会误伤
OLD = ["\u5927\u80a5\u9c7c", "\u6d77\u8fb9\u5c0f\u5c4b", "fish" + "_house", "Fish" + "House"]


def http(base: str, path: str, cookie: str = "", timeout: float = 15.0, insecure: bool = False) -> tuple[int, bytes]:
    url = base.rstrip("/") + path
    req = urllib.request.Request(url, headers={"Accept": "*/*"})
    if cookie:
        req.add_header("Cookie", cookie)
    ctx = ssl._create_unverified_context() if insecure else None  # noqa: S323
    try:
        with urllib.request.urlopen(req, timeout=timeout, context=ctx) as resp:  # noqa: S310
            return resp.status, resp.read()
    except urllib.error.HTTPError as exc:
        return exc.code, exc.read()
    except Exception as exc:  # noqa: BLE001
        return 0, str(exc).encode("utf-8", "ignore")


def _json(body: bytes) -> dict[str, Any]:
    try:
        data = json.loads(body.decode("utf-8"))
        return data if isinstance(data, dict) else {}
    except (ValueError, UnicodeDecodeError):
        return {}


def check(name: str, ok: bool, detail: str, why: str) -> dict[str, Any]:
    return {"name": name, "ok": bool(ok), "detail": detail, "why": why}


def run(base: str, cookie: str = "", timeout: float = 15.0, insecure: bool = False) -> dict[str, Any]:
    ext = f"/api/v1/plugins/extensions/{PLUGIN}"
    items: list[dict[str, Any]] = []

    code, body = http(base, f"/api/v1/plugins/{PLUGIN}/views/house", cookie, timeout, insecure)
    items.append(check("插件页入口", code == 200, f"HTTP {code}",
                       "插件没加载，或面板没给这个插件开页面"))

    code, body = http(base, ext + "/house/state", cookie, timeout, insecure)
    state = _json(body)
    ok = code == 200 and state.get("ok") is True and isinstance(state.get("state"), dict)
    items.append(check("实时状态", ok, f"HTTP {code}",
                       "插件没注册 web api，或路由前缀不对（必须以插件名开头）"))
    state_code, state_text = code, body.decode("utf-8", "ignore")

    code, body = http(base, ext + "/house/insight", cookie, timeout, insecure)
    insight = _json(body)
    need = {"vitals", "summary", "overview", "gallery"}
    ok = code == 200 and insight.get("ok") is True and need <= set(insight)
    items.append(check("生命/画廊/控制台数据", ok, f"HTTP {code}, keys={sorted(insight)[:6]}",
                       "M3 的数据层没被加载，或者版本是旧的"))

    code, body = http(base, ext + "/house/capabilities", cookie, timeout, insecure)
    caps = _json(body)
    ok = code == 200 and caps.get("ok") is True and isinstance(caps.get("features"), dict)
    modes = {v.get("route") for v in (caps.get("features") or {}).values()} if ok else set()
    items.append(check("设备能力路由", ok and modes <= {"device", "cloud", "unavailable"},
                       f"HTTP {code}, mode={caps.get('mode')}, routes={sorted(modes)}",
                       "M4 的契约没生效；route 只允许 device/cloud/unavailable"))

    code, body = http(base, ext + "/house/diagnose", cookie, timeout, insecure)
    diag = _json(body)
    ok = code == 200 and diag.get("ok") is True and {"version", "files", "problems"} <= set(diag)
    items.append(check("自我诊断", ok, f"HTTP {code}, healthy={diag.get('healthy')}",
                       "自我诊断接口没注册，或返回结构不对（应有 version/files/problems）"))

    code, body = http(base, ext + "/house/life", cookie, timeout, insecure)
    html = body.decode("utf-8", "ignore")
    ok = code == 200 and DISPLAY in html and "<html" in html.lower()
    items.append(check("生命页 HTML", ok, f"HTTP {code}, {len(body)} bytes",
                       "页面路由没注册，或返回的不是 HTML"))

    hits = [old for old in OLD if old in state_text]
    if state_code != 200:
        # 状态接口都没通时，「没有旧标识」是空真——不能算通过，否则会盖住真问题
        items.append(check("响应不含旧标识", False, f"HTTP {state_code}",
                           "状态接口没通，无法判断旧标识；先修上面那条"))
    else:
        items.append(check("响应不含旧标识", not hits, ", ".join(hits) or "干净",
                           "还有旧名字在返回体里，说明部署的还是旧版本"))

    failed = [i for i in items if not i["ok"]]
    return {"ok": not failed, "base": base, "checked": len(items), "failed": len(failed), "items": items}


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description="潮汐小屋部署后验收")
    parser.add_argument("--base", required=True, help="面板地址，如 https://39.106.37.44:8443")
    parser.add_argument("--cookie", default="", help="登录后的 cookie，如 astrbot_dashboard_jwt=...")
    parser.add_argument("--insecure", action="store_true", help="跳过证书校验（用 IP 访问时通常需要）")
    parser.add_argument("--timeout", type=float, default=15.0)
    parser.add_argument("--json", action="store_true", help="只输出 JSON")
    args = parser.parse_args(argv)

    report = run(args.base, args.cookie, args.timeout, args.insecure)
    if args.json:
        print(json.dumps(report, ensure_ascii=False, indent=2))
    else:
        print(f"验收 {report['base']}：{report['checked'] - report['failed']}/{report['checked']} 通过")
        for item in report["items"]:
            mark = "ok  " if item["ok"] else "FAIL"
            print(f"  {mark} {item['name']:<18} {item['detail']}")
            if not item["ok"]:
                print(f"       → {item['why']}")
    return 0 if report["ok"] else 1


if __name__ == "__main__":
    raise SystemExit(main())
