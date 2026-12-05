#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""潮汐小屋 · 发布前自检（公开仓库的门）

公开之前跑一次：`python tools/preflight_release.py`。它只做**能机械判定**的事：

  1. 密钥泄漏：GitHub token、sk- 开头的 key、AWS key、私钥块、.env/.pem/.key 文件
  2. 旧名残留：大肥鱼 / 海边小屋 / fish_house / FishHouse / fishhouse / 軽い猫
  3. 必备文件：LICENSE、NOTICE.md、README.md、metadata.yaml（含 repo）
  4. 版本一致：metadata.yaml 的 version 与 main.py 的 PLUGIN_VERSION
  5. 体积：任何单文件超过 5MB（仓库会变重，且多半是误提交的产物）
  6. 自测清单：七套测试文件都在

不判「代码好不好」——那要靠人。任何 error 级问题都会让脚本退出码非 0，方便挂在 CI 或发布前一步。
"""

from __future__ import annotations

import json
import re
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
SELF = Path(__file__).resolve()
SKIP_DIRS = {".git", "__pycache__", "node_modules", "dist", "build", "_backup", "_shots", ".venv"}
TEXT_EXT = {
    ".py", ".md", ".json", ".yaml", ".yml", ".sh", ".cmd", ".bat", ".ps1",
    ".html", ".js", ".css", ".java", ".xml", ".spec", ".txt", ".toml", ".service",
}
BIG = 5 * 1024 * 1024

SECRETS = [
    ("GitHub token", re.compile(r"gh[pousr]_[A-Za-z0-9]{20,}")),
    ("API key (sk-)", re.compile(r"\bsk-[A-Za-z0-9]{16,}")),
    ("AWS key", re.compile(r"\bAKIA[0-9A-Z]{16}\b")),
    ("私钥块", re.compile(r"-----BEGIN [A-Z ]*PRIVATE KEY-----")),
    ("明文口令赋值", re.compile(r"(?i)\b(password|passwd|secret)\s*=\s*[\"'][^\"'\s]{6,}[\"']")),
]
OLD_NAMES = ["大肥鱼", "海边小屋", "fish_house", "FishHouse", "fishhouse", "軽い猫"]

REQUIRED = ["LICENSE", "NOTICE.md", "README.md", "astrbot_plugin_tide_house/metadata.yaml"]
# 允许出现的例外：文件 → {检查码: 理由}。加之前先问自己「这真的必须留吗」。
ALLOW: dict[str, dict[str, str]] = {}
TESTS = [
    "panel/test_panel.py",
    "panel/test_assets.py",
    "panel/test_wsgi.py",
    "panel/test_auth.py",
    "backup/test_backup.py",
    "tools/test_insight.py",
    "tools/test_device.py",
    "tools/test_selfhood.py",
    "clients/desktop/test_caps.py",
    "tools/test_acceptance.py",
    "tools/test_deploy.py",
    "tools/test_doc_commands.py",
    "tools/test_diagnose.py",
    "tools/test_migrate.py",
    "tools/test_check_deploy.py",
    "tools/test_memorymap.py",
]


def walk():
    for path in ROOT.rglob("*"):
        if any(part in SKIP_DIRS for part in path.parts):
            continue
        if path.is_file():
            yield path


def main() -> int:
    errors: list[dict] = []
    warns: list[dict] = []
    checked = 0

    def add(level: str, code: str, where: str, detail: str) -> None:
        (errors if level == "error" else warns).append({"code": code, "where": where, "detail": detail})

    for path in walk():
        rel = path.relative_to(ROOT).as_posix()
        size = path.stat().st_size
        if size > BIG:
            add("error", "big-file", rel, f"{size / 1024 / 1024:.1f} MB > 5 MB")
        suffix = path.suffix.lower()
        if path.name in {".env"} or suffix in {".pem", ".key", ".ppk"}:
            add("error", "secret-file", rel, "密钥类文件不该进仓库")
            continue
        if suffix not in TEXT_EXT or rel == SELF.relative_to(ROOT).as_posix():
            continue
        checked += 1
        try:
            text = path.read_text(encoding="utf-8", errors="ignore")
        except OSError as exc:
            add("warn", "unreadable", rel, str(exc))
            continue
        for name, pattern in SECRETS:
            for match in pattern.finditer(text):
                if "secret" in ALLOW.get(rel, {}):
                    continue
                snippet = match.group(0)
                add("error", "secret", rel, f"{name}: {snippet[:6]}…{snippet[-2:]}")
        for old in OLD_NAMES:
            if old in text and "old-name" not in ALLOW.get(rel, {}):
                line = next((i + 1 for i, ln in enumerate(text.splitlines()) if old in ln), 0)
                add("error", "old-name", rel, f"{old} 仍在（第 {line} 行）")

    for rel in REQUIRED:
        if not (ROOT / rel).is_file():
            add("error", "missing", rel, "必备文件不存在")

    meta = ROOT / "astrbot_plugin_tide_house/metadata.yaml"
    if meta.is_file():
        text = meta.read_text(encoding="utf-8")
        version = re.search(r"^version:\s*(\S+)", text, re.M)
        repo = re.search(r"^repo:\s*\"?([^\"\n]*)\"?", text, re.M)
        main_py = (ROOT / "astrbot_plugin_tide_house/main.py").read_text(encoding="utf-8")
        code_version = re.search(r'PLUGIN_VERSION\s*=\s*"([^"]+)"', main_py)
        if version and code_version:
            a, b = version.group(1).lstrip("v"), code_version.group(1)
            if a != b:
                add("error", "version-sync", "metadata.yaml", f"metadata {a} != main.py {b}")
        if not repo or not repo.group(1).strip():
            add("error", "repo-empty", str(meta.relative_to(ROOT)), "metadata.yaml 的 repo 是空的")
        if "author" in text and "花影落闲庭" not in text:
            add("warn", "author", str(meta.relative_to(ROOT)), "author 不是花影落闲庭")

    for rel in TESTS:
        if not (ROOT / rel).is_file():
            add("error", "missing-test", rel, "自测文件不在")

    # 文档里的链接与路径引用必须真实存在：接手的人照着点，不能点到 404
    docs = [ROOT / "README.md", ROOT / "RELEASE-CHECKLIST.md", ROOT / "NOTICE.md"]
    docs += sorted((ROOT / "docs").glob("*.md")) if (ROOT / "docs").is_dir() else []
    link = re.compile(r"\]\(([^)\s]+)\)")
    pathref = re.compile(r"`((?:tools|panel|backup|clients|astrbot_plugin_tide_house|docs)/[\w./\u4e00-\u9fff-]+\.(?:py|sh|ps1|md|html|json|yaml|yml|java|spec|service|conf|txt))`")
    for doc in docs:
        if not doc.is_file():
            continue
        rel = doc.relative_to(ROOT).as_posix()
        text = doc.read_text(encoding="utf-8", errors="ignore")
        link_targets = [m.group(1) for m in link.finditer(text)]
        path_targets = [m.group(1) for m in pathref.finditer(text)]
        for target, base_dir in [(t, doc.parent) for t in link_targets] + [(t, ROOT) for t in path_targets]:
            clean = target.split("#", 1)[0].strip()
            if not clean or "://" in clean or clean.startswith(("mailto:", "<", "#")):
                continue
            if any(ch in clean for ch in "<>*?") or " " in clean:
                continue
            path = (base_dir / clean).resolve()
            if not path.exists():
                add("error", "doc-link", rel, f"指向不存在的路径：{clean}")

    try:
        import check_deploy  # noqa: PLC0415

        ok_deploy, deploy_problems = check_deploy.check()
        if not ok_deploy:
            add("error", "deploy-assets", "panel/deploy/", "; ".join(deploy_problems[:3]))
    except Exception as exc:  # noqa: BLE001
        add("warn", "deploy-assets", "tools/check_deploy.py", str(exc))

    # 能力清单必须与源码同步：手写文档会烂，生成的东西不会
    try:
        import capabilities_report as cap  # noqa: PLC0415

        ok_caps, msg_caps = cap.check()
        if not ok_caps:
            add("error", "capabilities-sync", "CAPABILITIES.md", msg_caps)
    except Exception as exc:  # noqa: BLE001
        add("warn", "capabilities-sync", "tools/capabilities_report.py", str(exc))

    if (ROOT / ".git").is_dir():
        add("warn", "git", ".git", "记得确认远端是 Multicolo/tide-house 且按需转公开")

    print(json.dumps({"ok": not errors, "scanned": checked, "errors": errors, "warnings": warns},
                     ensure_ascii=False, indent=2))
    return 0 if not errors else 1


if __name__ == "__main__":
    raise SystemExit(main())
