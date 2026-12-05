#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""潮汐小屋 · 灾后备份（M2）

把 Lysmor 的 tools/nirvana（打包 / 分片上传 / 换机恢复 / 自检）压成一套单文件、只用标准库的工具：

    python backup/tide_backup.py make    --data-root /opt/qqbot/astrbot-data --out /root/backups
    python backup/tide_backup.py make    --data-root ... --split-mb 20        # 分片，便于传网盘
    python backup/tide_backup.py verify  /root/backups/tidehouse-backup-xxx.tar.gz
    python backup/tide_backup.py restore /root/backups/tidehouse-backup-xxx.tar.gz --to /opt/qqbot/astrbot-data --force
    python backup/tide_backup.py list    /root/backups

备份的是「她的记忆」，不是代码：
  - plugin_data/<plugin>/  （state.json / settings.json / 照片 / 房间背景 / 日记）
  - config/<plugin>_config.json（插件配置，含 Key —— 所以备份包本身就是敏感文件）

安全默认值：
  - restore 默认先 verify，不通过就拒绝；
  - restore 目标非空时拒绝，除非 --force（--force 会先把目标目录另存一份）；
  - 解包时拒绝绝对路径与 `..`（防 tar 穿越）；
  - 分片按顺序拼回，缺一片就报错，不拼半成品。

许可：AGPL-3.0，思路来自 Lingximo/Lysmor 的 tools/nirvana，见 NOTICE.md。
"""

from __future__ import annotations

import argparse
import fnmatch
import hashlib
import io
import json
import os
import shutil
import sys
import tarfile
import tempfile
import time
from pathlib import Path
from typing import Any, Iterable

TOOL = "tide-backup/0.2"
DEFAULT_PLUGIN = "astrbot_plugin_tide_house"
EXCLUDE = ["__pycache__", "*.pyc", "*.tmp", "*.bak-*", ".DS_Store", "Thumbs.db"]
CHUNK = 1024 * 1024


# ---------------------------------------------------------------- 通用
def sha256_file(path: Path) -> str:
    digest = hashlib.sha256()
    with path.open("rb") as fh:
        for block in iter(lambda: fh.read(CHUNK), b""):
            digest.update(block)
    return digest.hexdigest()


def sha256_stream(stream: Any) -> str:
    digest = hashlib.sha256()
    for block in iter(lambda: stream.read(CHUNK), b""):
        digest.update(block)
    return digest.hexdigest()


def skipped(rel: str) -> bool:
    name = rel.rsplit("/", 1)[-1]
    return any(fnmatch.fnmatch(name, pat) for pat in EXCLUDE)


def collect(root: Path, plugin: str) -> list[tuple[str, Path]]:
    """收集要备份的文件，返回 (归档内相对路径, 绝对路径)。"""
    targets: list[tuple[Path, str]] = [
        (root / "plugin_data" / plugin, "plugin_data/" + plugin),
        (root / "config" / f"{plugin}_config.json", "config/" + f"{plugin}_config.json"),
    ]
    found: list[tuple[str, Path]] = []
    for base, prefix in targets:
        if base.is_file():
            found.append((prefix, base))
            continue
        if not base.is_dir():
            continue
        for path in sorted(base.rglob("*")):
            if not path.is_file():
                continue
            rel = path.relative_to(base).as_posix()
            arc = f"{prefix}/{rel}"
            if skipped(arc):
                continue
            found.append((arc, path))
    return found


def split_file(path: Path, out_dir: Path, part_mb: int) -> list[dict[str, Any]]:
    size = part_mb * 1024 * 1024
    parts: list[dict[str, Any]] = []
    with path.open("rb") as src:
        index = 0
        while True:
            chunk = src.read(size)
            if not chunk:
                break
            part = out_dir / f"{path.name}.part{index:03d}"
            part.write_bytes(chunk)
            parts.append({"name": part.name, "bytes": len(chunk), "sha256": sha256_file(part)})
            index += 1
    return parts


# ---------------------------------------------------------------- make
def make(data_root: Path, out_dir: Path, plugin: str, split_mb: int = 0, note: str = "") -> dict[str, Any]:
    data_root = data_root.resolve()
    if not data_root.is_dir():
        raise ValueError(f"数据根不存在：{data_root}")
    files = collect(data_root, plugin)
    if not files:
        raise ValueError(f"没找到可备份的数据（plugin_data/{plugin} 或 config/{plugin}_config.json）")

    out_dir.mkdir(parents=True, exist_ok=True)
    stamp = time.strftime("%Y%m%d-%H%M%S")
    archive = out_dir / f"tidehouse-backup-{stamp}.tar.gz"

    with tarfile.open(archive, "w:gz") as tar:
        for arc, path in files:
            info = tar.gettarinfo(str(path), arcname=arc)
            info.uid = info.gid = 0
            info.uname = info.gname = "root"
            info.mtime = int(path.stat().st_mtime)
            with path.open("rb") as fh:
                tar.addfile(info, fh)

    manifest: dict[str, Any] = {
        "tool": TOOL,
        "created": time.strftime("%Y-%m-%dT%H:%M:%S%z"),
        "note": note,
        "source": str(data_root),
        "plugin": plugin,
        "archive": archive.name,
        "bytes": archive.stat().st_size,
        "sha256": sha256_file(archive),
        "count": len(files),
        "files": [
            {"path": arc, "size": p.stat().st_size, "sha256": sha256_file(p)} for arc, p in files
        ],
        "parts": [],
    }

    if split_mb > 0:
        manifest["parts"] = split_file(archive, out_dir, split_mb)
        archive.unlink()  # 只留分片，避免整包和分片重复占盘

    manifest_path = out_dir / f"{archive.name}.manifest.json"
    manifest["manifest"] = manifest_path.name
    manifest_path.write_text(json.dumps(manifest, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
    manifest["manifest_path"] = str(manifest_path)
    manifest["archive_path"] = str(archive if split_mb <= 0 else out_dir / archive.name)
    return manifest


# ---------------------------------------------------------------- load / verify
def load_manifest(archive: Path) -> dict[str, Any]:
    path = Path(str(archive) + ".manifest.json")
    if not path.is_file():
        raise ValueError(f"找不到清单：{path}")
    data = json.loads(path.read_text(encoding="utf-8"))
    if not isinstance(data, dict) or "files" not in data:
        raise ValueError("清单格式不对")
    return data


def joined_stream(archive: Path, manifest: dict[str, Any]) -> tuple[Any, Any]:
    """返回 (可读流, 需要关闭的资源列表)。分片按 manifest 顺序拼。"""
    parts = manifest.get("parts") or []
    if not parts:
        if not archive.is_file():
            raise ValueError(f"找不到备份包：{archive}")
        return archive.open("rb"), [archive]
    base = archive.parent
    blobs: list[bytes] = []
    for part in parts:
        path = base / part["name"]
        if not path.is_file():
            raise ValueError(f"缺分片：{path}")
        data = path.read_bytes()
        if hashlib.sha256(data).hexdigest() != part["sha256"]:
            raise ValueError(f"分片校验失败：{part['name']}")
        blobs.append(data)
    return io.BytesIO(b"".join(blobs)), []


def verify(archive: Path) -> dict[str, Any]:
    archive = Path(archive)
    manifest = load_manifest(archive)
    problems: list[str] = []

    stream, _resources = joined_stream(archive, manifest)
    try:
        actual = sha256_stream(stream)
    finally:
        stream.close()
    if actual != manifest["sha256"]:
        problems.append(f"整包 sha256 不符：清单 {manifest['sha256'][:12]}… 实际 {actual[:12]}…")

    expected = {item["path"]: item for item in manifest["files"]}
    seen: set[str] = set()
    stream, _resources = joined_stream(archive, manifest)
    try:
        with tarfile.open(fileobj=stream, mode="r:gz") as tar:
            for member in tar:
                if not member.isfile():
                    continue
                name = member.name
                seen.add(name)
                exp = expected.get(name)
                if exp is None:
                    problems.append(f"多出文件：{name}")
                    continue
                fh = tar.extractfile(member)
                if fh is None:
                    problems.append(f"读不出来：{name}")
                    continue
                got = sha256_stream(fh)
                if got != exp["sha256"]:
                    problems.append(f"内容被改：{name}")
                if member.size != exp["size"]:
                    problems.append(f"大小不符：{name}")
    finally:
        stream.close()

    for name in sorted(set(expected) - seen):
        problems.append(f"缺文件：{name}")

    return {
        "ok": not problems,
        "archive": str(archive),
        "count": manifest["count"],
        "checked": len(seen),
        "problems": problems[:50],
        "problem_count": len(problems),
    }


# ---------------------------------------------------------------- restore
def safe_members(tar: tarfile.TarFile, dest: Path) -> list[tarfile.TarInfo]:
    dest = dest.resolve()
    keep: list[tarfile.TarInfo] = []
    for member in tar:
        name = member.name.replace("\\", "/")
        if name.startswith("/") or name.startswith("../") or "/../" in name:
            raise ValueError(f"拒绝不安全的包内路径：{member.name}")
        target = (dest / name).resolve()
        if dest not in target.parents and target != dest:
            raise ValueError(f"拒绝越界路径：{member.name}")
        keep.append(member)
    return keep


def restore(archive: Path, dest: Path, force: bool = False, skip_verify: bool = False) -> dict[str, Any]:
    archive = Path(archive)
    dest = Path(dest).resolve()
    if not skip_verify:
        report = verify(archive)
        if not report["ok"]:
            raise ValueError("备份包校验没通过，不恢复：" + "；".join(report["problems"][:3]))

    manifest = load_manifest(archive)
    dest.mkdir(parents=True, exist_ok=True)
    existing = [p for p in dest.iterdir()] if dest.exists() else []
    moved: str = ""
    if existing:
        if not force:
            raise ValueError(f"目标目录非空（{len(existing)} 项），确认后加 --force")
        aside = dest.with_name(dest.name + f".pre-restore-{time.strftime('%Y%m%d-%H%M%S')}")
        shutil.move(str(dest), str(aside))
        dest.mkdir(parents=True, exist_ok=True)
        moved = str(aside)

    written = 0
    stream, _resources = joined_stream(archive, manifest)
    try:
        with tarfile.open(fileobj=stream, mode="r:gz") as tar:
            members = safe_members(tar, dest)
            for member in members:
                if not member.isfile():
                    continue
                target = (dest / member.name.replace("\\", "/")).resolve()
                target.parent.mkdir(parents=True, exist_ok=True)
                src = tar.extractfile(member)
                if src is None:
                    raise ValueError(f"读不出来：{member.name}")
                with src, target.open("wb") as out:
                    shutil.copyfileobj(src, out)
                written += 1
    finally:
        stream.close()

    return {"ok": True, "restored": written, "to": str(dest), "aside": moved, "count": manifest["count"]}


# ---------------------------------------------------------------- CLI
def main(argv: Iterable[str] | None = None) -> int:
    parser = argparse.ArgumentParser(prog="tide_backup", description="潮汐小屋备份工具")
    sub = parser.add_subparsers(dest="cmd", required=True)

    p_make = sub.add_parser("make", help="打一份备份")
    p_make.add_argument("--data-root", required=True)
    p_make.add_argument("--out", required=True)
    p_make.add_argument("--plugin", default=DEFAULT_PLUGIN)
    p_make.add_argument("--split-mb", type=int, default=0)
    p_make.add_argument("--note", default="")

    p_verify = sub.add_parser("verify", help="校验一份备份")
    p_verify.add_argument("archive")

    p_restore = sub.add_parser("restore", help="恢复一份备份")
    p_restore.add_argument("archive")
    p_restore.add_argument("--to", required=True)
    p_restore.add_argument("--force", action="store_true")
    p_restore.add_argument("--skip-verify", action="store_true")

    p_list = sub.add_parser("list", help="列出目录里的备份")
    p_list.add_argument("dir")

    args = parser.parse_args(list(argv) if argv is not None else None)

    try:
        if args.cmd == "make":
            info = make(Path(args.data_root), Path(args.out), args.plugin, args.split_mb, args.note)
            print(json.dumps({k: info[k] for k in ("archive_path", "count", "bytes", "sha256")}, ensure_ascii=False, indent=2))
        elif args.cmd == "verify":
            report = verify(Path(args.archive))
            print(json.dumps(report, ensure_ascii=False, indent=2))
            return 0 if report["ok"] else 2
        elif args.cmd == "restore":
            print(json.dumps(restore(Path(args.archive), Path(args.to), args.force, args.skip_verify), ensure_ascii=False, indent=2))
        elif args.cmd == "list":
            root = Path(args.dir)
            for manifest in sorted(root.glob("*.manifest.json")):
                info = json.loads(manifest.read_text(encoding="utf-8"))
                print(f"{info['archive']:<44} {info['count']:>4} 文件  {info['bytes']/1024/1024:>6.1f} MB  {info['created']}")
    except (ValueError, OSError) as exc:
        print(f"错误：{exc}", file=sys.stderr)
        return 1
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
