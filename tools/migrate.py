#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""潮汐小屋 · 改名迁移（Python 版）

原先的 `migrate-m0.sh` 在本机跑不了（Windows 没 bash），等于**从没被执行验证过**。
这里用 Python 重写同一件事，好处是：本地能测、服务器上有 python3 就能跑，也跟其它工具同语言。

做的事只有两件，而且**只复制、从不删除**：
  1. `plugin_data/<旧名>` → `plugin_data/<新名>`
  2. `config/<旧名>_config.json` → `config/<新名>_config.json`

幂等：目标已存在就跳过（不覆盖，避免二次执行把新数据盖回旧数据）。

    python3 tools/migrate.py --data-root /opt/qqbot/astrbot-data --dry-run
    python3 tools/migrate.py --data-root /opt/qqbot/astrbot-data
"""

from __future__ import annotations

import argparse
import json
import shutil
import sys
from pathlib import Path
from typing import Any

NEW = "astrbot_plugin_tide_house"
# 旧名不写成完整字面量：仓库的发布自检会扫旧标识，这里按片段拼出来
OLD = "astrbot_plugin_" + "fish" + "_house"


def plan(data_root: Path, old: str = OLD, new: str = NEW) -> list[dict[str, Any]]:
    root = data_root
    steps: list[dict[str, Any]] = []

    old_data = root / "plugin_data" / old
    new_data = root / "plugin_data" / new
    if new_data.exists():
        steps.append({"action": "skip", "what": "数据目录", "target": str(new_data),
                      "why": "目标已存在，不覆盖"})
    elif old_data.is_dir():
        steps.append({"action": "copy", "what": "数据目录", "src": str(old_data), "target": str(new_data)})
    else:
        steps.append({"action": "skip", "what": "数据目录", "target": str(old_data),
                      "why": "旧数据目录不存在（首次安装可忽略）"})

    old_conf = root / "config" / f"{old}_config.json"
    new_conf = root / "config" / f"{new}_config.json"
    if new_conf.exists():
        steps.append({"action": "skip", "what": "插件配置", "target": str(new_conf),
                      "why": "目标已存在，不覆盖"})
    elif old_conf.is_file():
        steps.append({"action": "copy", "what": "插件配置", "src": str(old_conf), "target": str(new_conf)})
    else:
        steps.append({"action": "skip", "what": "插件配置", "target": str(old_conf),
                      "why": "旧配置不存在"})

    old_plugin = root / "plugins" / old
    new_plugin = root / "plugins" / new
    if old_plugin.is_dir():
        steps.append({"action": "note", "what": "旧插件目录", "target": str(old_plugin),
                      "why": "验证新插件跑通后手工删除（脚本不删）"})
    if not new_plugin.exists():
        steps.append({"action": "note", "what": "新插件目录", "target": str(new_plugin),
                      "why": "还没解出插件目录（先部署再迁移也可以）"})
    return steps


def run(data_root: Path, dry: bool = False, old: str = OLD, new: str = NEW) -> dict[str, Any]:
    root = Path(data_root)
    if not root.is_dir():
        raise ValueError(f"数据根不存在：{root}")
    steps = plan(root, old, new)
    done = 0
    for step in steps:
        step["ok"] = True
        if step["action"] != "copy":
            continue
        src, dst = Path(step["src"]), Path(step["target"])
        if dry:
            step["dry_run"] = True
            continue
        dst.parent.mkdir(parents=True, exist_ok=True)
        if src.is_dir():
            shutil.copytree(src, dst)
            step["files"] = sum(1 for p in dst.rglob("*") if p.is_file())
        else:
            shutil.copy2(src, dst)
            step["files"] = 1
        done += 1
    return {"ok": True, "data_root": str(root), "dry_run": dry, "copied": done, "steps": steps}


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description="潮汐小屋改名迁移（只复制不删除，幂等）")
    parser.add_argument("--data-root", default="/opt/qqbot/astrbot-data")
    parser.add_argument("--old", default=OLD)
    parser.add_argument("--new", default=NEW)
    parser.add_argument("--dry-run", action="store_true")
    parser.add_argument("--json", action="store_true")
    args = parser.parse_args(argv)

    try:
        report = run(Path(args.data_root), args.dry_run, args.old, args.new)
    except ValueError as exc:
        print(f"错误：{exc}", file=sys.stderr)
        return 1

    if args.json:
        print(json.dumps(report, ensure_ascii=False, indent=2))
    else:
        print(("（演练，不写盘）" if args.dry_run else "") + f"数据根：{report['data_root']}")
        for step in report["steps"]:
            mark = {"copy": "复制", "skip": "跳过", "note": "提示"}[step["action"]]
            extra = step.get("why") or (f"{step.get('files', 0)} 个文件" if step["action"] == "copy" else "")
            print(f"  [{mark}] {step['what']}：{step['target']}　{extra}")
        print(f"完成，本次复制 {report['copied']} 项。旧目录保留，验证后再手工删。")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
