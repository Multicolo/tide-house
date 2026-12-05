#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""潮汐小屋 · 界面层数据自测（M3，只用标准库）。

跑法：python tools/test_insight.py
覆盖：四项读数的分级与边界 / 反向指标（孤独）/ 最该先管哪条 / 控制台计数 /
      画廊排序与截断 / 空目录 / 汇总结构。
"""

from __future__ import annotations

import os
import sys
import tempfile
import time
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))

from astrbot_plugin_tide_house.house import insight  # noqa: E402

FAILS: list[str] = []


def check(name: str, cond: bool, detail: str = "") -> None:
    print(f"  {'ok  ' if cond else 'FAIL'} {name}" + (f"  · {detail}" if detail else ""))
    if not cond:
        FAILS.append(name)


def by_key(items):
    return {i["key"]: i for i in items}


def main() -> int:
    print("[1] 四项读数分级")
    items = insight.vitals({"mood": 80, "energy": 50, "satiety": 20, "loneliness": 70})
    got = by_key(items)
    check("四条都在", len(items) == 4, str([i["key"] for i in items]))
    check("情绪 ok", got["mood"]["status"] == "ok")
    check("体力 ok（50 > 45）", got["energy"]["status"] == "ok", str(got["energy"]))
    check("饱腹 bad（20 < 25）", got["satiety"]["status"] == "bad", str(got["satiety"]))
    check("孤独是反向：70 只到 warn", got["loneliness"]["status"] == "warn", str(got["loneliness"]))

    print("[2] 边界")
    edge = by_key(insight.vitals({"mood": 0, "energy": 100, "satiety": 0, "loneliness": 0}))
    check("mood=0 是 bad", edge["mood"]["status"] == "bad")
    check("energy=100 是 ok", edge["energy"]["status"] == "ok")
    check("loneliness=0 是 ok", edge["loneliness"]["status"] == "ok")
    check("缺字段按 0 处理", by_key(insight.vitals({}))["mood"]["value"] == 0.0)
    check("坏值不炸", by_key(insight.vitals({"mood": "x"}))["mood"]["value"] == 0.0)

    print("[3] 最该先管哪条")
    summary = insight.rank_vitals(items)
    check("焦点是饱腹", summary["focus"] == "satiety", summary["focus"])
    check("计数对", summary["counts"]["bad"] == 1 and summary["counts"]["warn"] == 1 and summary["counts"]["ok"] == 2,
          str(summary["counts"]))
    allok = insight.rank_vitals(insight.vitals({"mood": 90, "energy": 90, "satiety": 90, "loneliness": 10}))
    check("全正常时给一句稳的", allok["status"] == "ok", allok["note"])

    print("[4] 控制台计数")
    payload = {
        "state": {"room_name": "厨房", "activity": "煎蛋", "since": 1.0, "elapsed": 600, "clock": "08:10"},
        "schedule": [
            {"kind": "drive", "status": "past"},
            {"kind": "drive", "status": "now"},
            {"kind": "rest", "status": "future"},
        ],
        "diary_latest": {"date": "2026-12-05", "text": "今天煮了汤。"},
        "journal": [{"text": "a"}, {"text": "b"}],
        "pokes": [{"text": "p"}],
        "providers": {"count": 2, "names": ["千问", "MiMo"], "errors": []},
        "capabilities": {"uptime": 3600, "version": "1.3.0", "build": "x", "llm": True, "image": True},
    }
    ov = insight.overview(payload, now=1000.0)
    check("日程段数", ov["schedule"]["segments"] == 3)
    check("kind 计数", ov["schedule"]["kinds"] == {"drive": 2, "rest": 1}, str(ov["schedule"]["kinds"]))
    check("找到现在这段", (ov["schedule"]["now"] or {}).get("status") == "now")
    check("日记字数", ov["diary"]["chars"] == len("今天煮了汤。"), str(ov["diary"]["chars"]))
    check("服务商数", ov["providers"]["count"] == 2)
    check("运行时长", ov["runtime"]["uptime"] == 3600)
    check("她在哪", ov["where"]["room"] == "厨房")

    print("[5] 画廊")
    tmp = Path(tempfile.mkdtemp(prefix="tide-gallery-"))
    photos = tmp / "photos"
    photos.mkdir()
    now = time.time()
    for i, name in enumerate(["photo-old.jpg", "photo-mid.jpg", "photo-new.jpg"]):
        p = photos / name
        p.write_bytes(b"x" * (10 + i))
        os.utime(p, (now - 300 + i * 100, now - 300 + i * 100))
    items = insight.gallery(tmp, limit=10)
    check("三张都在", len(items) == 3, str(len(items)))
    check("倒序（新在前）", items[0]["name"] == "photo-new.jpg", items[0]["name"])
    check("url 形状", items[0]["url"] == "/house/image/photo/photo-new.jpg", items[0]["url"])
    check("limit 生效", len(insight.gallery(tmp, limit=2)) == 2)
    check("空目录返回空", insight.gallery(tmp / "nope") == [])

    print("[6] 汇总")
    built = insight.build({"mood": 10, "energy": 10, "satiety": 10, "loneliness": 90}, payload, tmp, now=1000.0)
    check("三个键都在", set(built) >= {"vitals", "summary", "overview", "gallery"}, str(sorted(built)))
    check("gallery.count 一致", built["gallery"]["count"] == len(built["gallery"]["items"]))
    check("summary 指向挨饿/孤独中更差的一条", built["summary"]["status"] == "bad", built["summary"]["focus"])

    print()
    if FAILS:
        print("FAILED:", ", ".join(FAILS))
        return 1
    print("ALL OK")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
