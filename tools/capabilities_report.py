#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""能力清单：从代码里抽，不靠手写

文档里写「支持 X」最容易烂：代码删了文档没删。这个工具直接读源码里的路由表、功能表、CLI 子命令，
生成 `CAPABILITIES.md` 的自动区块；`--check` 比对现有文件，不一致就退出码 1：

    python tools/capabilities_report.py           # 重新生成
    python tools/capabilities_report.py --check   # 只比对（CI/发布前用）

只读源码，不 import 插件（插件依赖 AstrBot，本地没有）。
"""

from __future__ import annotations

import argparse
import re
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
DOC = ROOT / "CAPABILITIES.md"
PLUGIN = ROOT / "astrbot_plugin_tide_house"

ROUTE = re.compile(r'\("(/[^"]+)",\s*self\.(\w+),\s*\[([^\]]+)\],\s*"([^"]*)"\)')
FEATURE = re.compile(r'^\s{4}"([a-z_]+)":\s*\{', re.M)
BACKUP_SUB = re.compile(r'sub\.add_parser\("([a-z]+)"')
PANEL_ROUTE = re.compile(r'(?:route == |path == )"(/api/[a-z/]+)"')
VERSION = re.compile(r'PLUGIN_VERSION\s*=\s*"([^"]+)"')


def parse_routes() -> list[dict[str, str]]:
    text = (PLUGIN / "main.py").read_text(encoding="utf-8")
    out = []
    for path, handler, methods, desc in ROUTE.findall(text):
        out.append({
            "path": path,
            "handler": handler,
            "methods": " ".join(m.strip().strip('"').strip("'") for m in methods.split(",")),
            "desc": desc,
        })
    return out


def parse_features() -> list[str]:
    text = (PLUGIN / "house" / "device.py").read_text(encoding="utf-8")
    block = text.split("FEATURES", 1)[-1]
    return FEATURE.findall(block)


def parse_backup() -> list[str]:
    text = (ROOT / "backup" / "tide_backup.py").read_text(encoding="utf-8")
    return BACKUP_SUB.findall(text)


def parse_panel() -> list[str]:
    text = (ROOT / "panel" / "server.py").read_text(encoding="utf-8")
    return sorted(set(PANEL_ROUTE.findall(text)))


def version() -> str:
    text = (PLUGIN / "main.py").read_text(encoding="utf-8")
    match = VERSION.search(text)
    return match.group(1) if match else "?"


def render() -> str:
    routes = parse_routes()
    features = parse_features()
    backup = parse_backup()
    panel = parse_panel()

    lines = ["<!-- 这个区块由 tools/capabilities_report.py 生成，别手改 -->"]
    lines.append(f"插件版本：`{version()}`　接口 {len(routes)} 个　设备功能 {len(features)} 项\n")

    lines.append("### 插件接口（`/api/v1/plugins/extensions/astrbot_plugin_tide_house`）\n")
    lines.append("| 方法 | 路径 | 说明 |")
    lines.append("|---|---|---|")
    for item in routes:
        lines.append(f"| {item['methods']} | `{item['path']}` | {item['desc']} |")

    lines.append("\n### 设备能力路由（`/house/capabilities` 里的 key）\n")
    lines.append("| 功能 |")
    lines.append("|---|")
    for name in features:
        lines.append(f"| `{name}` |")

    lines.append("\n### 配置层接口（`panel/`）\n")
    lines.append("| 路径 |")
    lines.append("|---|")
    for path in panel:
        lines.append(f"| `{path}` |")

    lines.append("\n### 备份命令（`backup/tide_backup.py`）\n")
    lines.append("| 子命令 |")
    lines.append("|---|")
    for name in backup:
        lines.append(f"| `{name}` |")
    return "\n".join(lines) + "\n"


BEGIN = "<!-- AUTO:BEGIN -->"
END = "<!-- AUTO:END -->"
TEMPLATE_HEAD = """# 能力清单

这份文件说明**当前版本能做什么、不能做什么**。下半部分的接口表由
`tools/capabilities_report.py` 从源码里抽出来并校验，手写部分只负责「明确不做的」和边界。

## 能做

- 整屋俯视 + 点房间进第一人称（Live2D 站/坐）；按日程生活，允许空档与改主意；
- 现场照片（千问）、视频通话（动作/表情/视线由 LLM 挑）、QQ 里发照片与状态；
- 生命 / 画廊 / 控制台只读页；自我诊断 `GET /house/diagnose`；
- 配置层：账号清单 / 体检 / 一键写配置 / 身份词优化 / 素材导入（表情包、房间背景、Live2D）；
- 灾后备份：打包 / 分片 / 校验 / 恢复，恢复前强制校验；
- 设备能力契约：桌面端每 30 秒心跳上报能力，安卓登录后上报；服务器据此决定功能归谁；
- 部署与验收：一条命令部署，失败自动回滚；7 项 GET 验收；发布门 `preflight_release.py`。

## 不做（以及为什么）

| 不做 | 原因 |
|---|---|
| 在服务器上跑本地大模型 / 生图 / 转码 | 服务器 2 vCPU / 1.6GB，跑不动；这些归设备或云端 |
| 声纹 / 人脸登记 | 要麦克风和摄像头，服务器没有；属于客户端 |
| 记忆星图 | 记忆用 LivingMemory，需要它的可读接口；接口形态未确认 |
| 3D 等距大平层 | 第一人称探房已覆盖「进房间看她」，优先级低于其它里程碑 |
| 配置层内置登录 | 认证交给前置面板；本服务默认只绑 `127.0.0.1` |
| 素材删除 | 只写不删，避免一键误删素材；删除留给人工 |

## 自动区块

"""
TEMPLATE_TAIL = """
## 边界

- 视频通话需要安全上下文（HTTPS 或 `127.0.0.1`），HTTP 面板下浏览器不给摄像头/麦克风；
- 移动端设备 id 由系统指纹派生，换系统会被当成新设备；
- 备份包含 API Key，属于敏感文件，不要放进公开网盘或提交仓库。
"""


def write() -> None:
    DOC.write_text(TEMPLATE_HEAD + BEGIN + "\n" + render() + END + "\n" + TEMPLATE_TAIL, encoding="utf-8")


def check() -> tuple[bool, str]:
    if not DOC.is_file():
        return False, "CAPABILITIES.md 不存在，先跑 python tools/capabilities_report.py"
    text = DOC.read_text(encoding="utf-8")
    if BEGIN not in text or END not in text:
        return False, "CAPABILITIES.md 缺自动区块标记（<!-- AUTO:BEGIN --> / <!-- AUTO:END -->）"
    current = text.split(BEGIN, 1)[1].split(END, 1)[0].strip()
    fresh = render().strip()
    if current != fresh:
        return False, "自动区块与代码不一致：跑 python tools/capabilities_report.py 重新生成"
    return True, "一致"


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description="生成/校验能力清单")
    parser.add_argument("--check", action="store_true", help="只比对，不写文件")
    args = parser.parse_args(argv)

    if args.check:
        ok, message = check()
        print(("ok   " if ok else "FAIL ") + message)
        return 0 if ok else 1
    write()
    print(f"已生成 {DOC.relative_to(ROOT)}：接口 {len(parse_routes())} 个，设备功能 {len(parse_features())} 项")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
