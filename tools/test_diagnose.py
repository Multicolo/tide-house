#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""自我诊断 · 自测（只用标准库）

跑法：python tools/test_diagnose.py
覆盖：正常 / 缺 state.json / 缺模型文件 / state.json 读不动 / 没有 LLM 服务商 /
      照片超阈值 / 空目录不崩。
"""

from __future__ import annotations

import json
import sys
import tempfile
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))

from astrbot_plugin_tide_house.house import diagnose as dg  # noqa: E402

FAILS: list[str] = []


def check(name: str, cond: bool, detail: str = "") -> None:
    print(f"  {'ok  ' if cond else 'FAIL'} {name}" + (f"  · {detail}" if detail else ""))
    if not cond:
        FAILS.append(name)


def make_tree(base: Path, with_state=True, with_model=True, photos=0, broken_state=False,
              providers=2) -> tuple[Path, Path, dict]:
    data = base / "plugin_data" / "p"
    plugin = base / "plugins" / "p"
    (data / "photos").mkdir(parents=True, exist_ok=True)
    (data / "rooms").mkdir(parents=True, exist_ok=True)
    (plugin / "views" / "house" / "live2d" / "tide").mkdir(parents=True, exist_ok=True)
    if with_state:
        body = "not json at all" if broken_state else json.dumps({"room": "living", "mood": 61}, ensure_ascii=False)
        (data / "state.json").write_text(body, encoding="utf-8")
    (data / "settings.json").write_text("{}", encoding="utf-8")
    if with_model:
        for name in dg.MODEL_FILES:
            (plugin / "views" / "house" / "live2d" / "tide" / name).write_bytes(b"x" * 32)
    for i in range(photos):
        (data / "photos" / f"photo-{i:03d}.jpg").write_bytes(b"jpg")
    payload = {
        "capabilities": {"version": "1.4.0", "build": "b1", "uptime": 120, "llm": providers > 0,
                         "image": providers > 0},
        "providers": {"count": providers, "names": ["千问"][:providers], "errors": []},
        "state": {"room_name": "客厅", "activity": "发呆", "mood": 61, "energy": 40},
        "journal": [{"at": 1.0, "text": "开门"}],
    }
    return data, plugin, payload


def codes(report) -> list[str]:
    return [p["code"] for p in report["problems"]]


def main() -> int:
    print("[1] 正常")
    base = Path(tempfile.mkdtemp(prefix="tide-diag-"))
    data, plugin, payload = make_tree(base, photos=3)
    rep = dg.diagnose(data, plugin, payload, now=100.0)
    check("ok", rep["ok"] is True)
    check("健康", rep["healthy"] is True, str(codes(rep)))
    check("版本带上", rep["version"]["plugin"] == "1.4.0", str(rep["version"]))
    check("照片数", rep["counts"]["photos"] == 3, str(rep["counts"]))
    check("模型文件在", rep["files"]["tide.moc3"]["exists"] is True)
    check("最近的 journal 带上", len(rep["journal"]) == 1)
    check("她在哪", rep["runtime"]["room"] == "客厅")

    print("[2] 缺 state.json（首次启动）")
    base2 = Path(tempfile.mkdtemp(prefix="tide-diag-"))
    data2, plugin2, payload2 = make_tree(base2, with_state=False)
    rep = dg.diagnose(data2, plugin2, payload2, now=100.0)
    check("不是致命错误", rep["healthy"] is True, str(codes(rep)))
    check("给出 warn", "state-missing" in codes(rep), str(codes(rep)))

    print("[3] 缺模型文件")
    base3 = Path(tempfile.mkdtemp(prefix="tide-diag-"))
    data3, plugin3, payload3 = make_tree(base3, with_model=False)
    rep = dg.diagnose(data3, plugin3, payload3, now=100.0)
    check("不健康", rep["healthy"] is False)
    check("点名 model-missing", "model-missing" in codes(rep), str(codes(rep)))

    print("[4] state.json 读不动")
    base4 = Path(tempfile.mkdtemp(prefix="tide-diag-"))
    data4, plugin4, payload4 = make_tree(base4, broken_state=True)
    rep = dg.diagnose(data4, plugin4, payload4, now=100.0)
    check("不健康", rep["healthy"] is False)
    check("点名 state-unreadable", "state-unreadable" in codes(rep), str(codes(rep)))

    print("[5] 没有 LLM 服务商")
    base5 = Path(tempfile.mkdtemp(prefix="tide-diag-"))
    data5, plugin5, payload5 = make_tree(base5, providers=0)
    rep = dg.diagnose(data5, plugin5, payload5, now=100.0)
    check("no-llm 是错误级", "no-llm" in codes(rep) and rep["healthy"] is False, str(codes(rep)))
    check("同时报生图缺失", "no-image" in codes(rep))

    print("[6] 照片超阈值")
    base6 = Path(tempfile.mkdtemp(prefix="tide-diag-"))
    data6, plugin6, payload6 = make_tree(base6, photos=dg.MAX_PHOTOS + 5)
    rep = dg.diagnose(data6, plugin6, payload6, now=100.0)
    check("warn 而不是 error", "photos-overflow" in codes(rep) and rep["healthy"] is True, str(codes(rep)))

    print("[7] 空目录不崩")
    empty = Path(tempfile.mkdtemp(prefix="tide-diag-"))
    rep = dg.diagnose(empty / "nope", empty / "nope2", {}, now=100.0)
    check("返回报告", rep["ok"] is True)
    check("照片 0", rep["counts"]["photos"] == 0)

    print()
    if FAILS:
        print("FAILED:", ", ".join(FAILS))
        return 1
    print("ALL OK")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
