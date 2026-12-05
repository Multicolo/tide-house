#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""改名迁移 · 自测（本地真跑，不碰服务器）

跑法：python tools/test_migrate.py
覆盖：复制数据目录与配置 / 幂等（第二次跳过）/ --dry-run 不写盘 / 旧目录不存在 /
      不覆盖已存在的新目录 / 旧插件目录不动 / 数据根不存在要报错。
"""

from __future__ import annotations

import json
import sys
import tempfile
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
import migrate  # noqa: E402

FAILS: list[str] = []


def check(name: str, cond: bool, detail: str = "") -> None:
    print(f"  {'ok  ' if cond else 'FAIL'} {name}" + (f"  · {detail}" if detail else ""))
    if not cond:
        FAILS.append(name)


def make_tree(base: Path, with_old=True, with_new=False) -> Path:
    root = base / "astrbot-data"
    old_data = root / "plugin_data" / migrate.OLD
    old_data.mkdir(parents=True)
    if with_old:
        (old_data / "state.json").write_text('{"mood": 88}', encoding="utf-8")
        (old_data / "photos").mkdir()
        (old_data / "photos" / "photo-1.jpg").write_bytes(b"jpg")
    (root / "config").mkdir(parents=True, exist_ok=True)
    if with_old:
        (root / "config" / f"{migrate.OLD}_config.json").write_text('{"api_key": "k"}', encoding="utf-8")
    (root / "plugins" / migrate.OLD).mkdir(parents=True, exist_ok=True)
    if with_new:
        new_data = root / "plugin_data" / migrate.NEW
        new_data.mkdir(parents=True)
        (new_data / "state.json").write_text('{"mood": 1}', encoding="utf-8")
    return root


def actions(report) -> list[tuple[str, str]]:
    return [(s["action"], s["what"]) for s in report["steps"]]


def main() -> int:
    print("[1] 正常迁移")
    root = make_tree(Path(tempfile.mkdtemp(prefix="tide-mig-")))
    rep = migrate.run(root)
    new_data = root / "plugin_data" / migrate.NEW
    check("复制了 2 项", rep["copied"] == 2, str(rep["copied"]))
    check("state.json 到位", (new_data / "state.json").is_file())
    check("内容一致", json.loads((new_data / "state.json").read_text(encoding="utf-8"))["mood"] == 88)
    check("照片也复制了", (new_data / "photos" / "photo-1.jpg").is_file())
    check("配置复制了", (root / "config" / f"{migrate.NEW}_config.json").is_file())
    check("旧目录还在（只复制不删）", (root / "plugin_data" / migrate.OLD).is_dir())
    check("旧插件目录只提示不动", any(a == "note" for a, _ in actions(rep)), str(actions(rep)))

    print("[2] 幂等：再跑一次什么都不复制")
    rep2 = migrate.run(root)
    check("复制 0 项", rep2["copied"] == 0, str(rep2["copied"]))
    check("全部 skip", all(a in {"skip", "note"} for a, _ in actions(rep2)), str(actions(rep2)))
    check("没有覆盖新数据", json.loads((new_data / "state.json").read_text(encoding="utf-8"))["mood"] == 88)

    print("[3] --dry-run 不写盘")
    root3 = make_tree(Path(tempfile.mkdtemp(prefix="tide-mig-")))
    rep3 = migrate.run(root3, dry=True)
    check("标了 dry_run", rep3["dry_run"] is True)
    check("没复制", rep3["copied"] == 0)
    check("目录没被建出来", not (root3 / "plugin_data" / migrate.NEW).exists())
    check("步骤标了 dry_run", all(s.get("dry_run") for s in rep3["steps"] if s["action"] == "copy"))

    print("[4] 目标已存在时不覆盖")
    root4 = make_tree(Path(tempfile.mkdtemp(prefix="tide-mig-")), with_new=True)
    rep4 = migrate.run(root4)
    kept = json.loads((root4 / "plugin_data" / migrate.NEW / "state.json").read_text(encoding="utf-8"))
    check("新数据没被旧数据盖掉", kept["mood"] == 1, str(kept))
    check("数据目录判 skip", any(a == "skip" and w == "数据目录" for a, w in actions(rep4)), str(actions(rep4)))

    print("[5] 旧目录不存在（首次安装）")
    root5 = Path(tempfile.mkdtemp(prefix="tide-mig-")) / "astrbot-data"
    (root5 / "config").mkdir(parents=True)
    rep5 = migrate.run(root5)
    check("复制 0 项", rep5["copied"] == 0)
    check("说明是首次安装可忽略", any("首次安装" in str(s.get("why", "")) for s in rep5["steps"]), str(rep5["steps"])[:120])

    print("[6] 数据根不存在要报错")
    try:
        migrate.run(Path(tempfile.mkdtemp(prefix="tide-mig-")) / "nope")
        check("抛 ValueError", False)
    except ValueError as exc:
        check("抛 ValueError", "不存在" in str(exc), str(exc))

    print()
    if FAILS:
        print("FAILED:", ", ".join(FAILS))
        return 1
    print("ALL OK")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
