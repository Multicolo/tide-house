#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""潮汐小屋 · 部署（带自动回滚）

一条命令完成：打包 → 上传 → 备份旧目录 → 解包 → 迁数据 → 重启 → 验收；
验收不过就**自动滚回旧目录并重启**，然后把失败原因打出来。

    python tools/deploy.py --host 39.106.37.44 --user root --key "E:\\path\\key.pem" \\
        --base https://39.106.37.44:8443 --insecure

为什么要拆成 Python 而不是纯 PowerShell：回滚是一段有状态的分支逻辑，
用 Python 才能把「哪一步失败、要不要回滚」写成可自测的代码（见 tools/test_deploy.py）。
ssh / scp 通过注入的 runner 调用，测试时换成假的，不碰网络。
"""

from __future__ import annotations

import argparse
import json
import subprocess
import sys
import time
from pathlib import Path
from typing import Any, Callable

ROOT = Path(__file__).resolve().parent.parent
PLUGIN = "astrbot_plugin_tide_house"
DEFAULT_ROOT = "/opt/qqbot/astrbot-data"

Runner = Callable[[list[str]], "tuple[int, str]"]


def shell_runner(args: list[str]) -> tuple[int, str]:
    try:
        proc = subprocess.run(args, capture_output=True, text=True, timeout=600)  # noqa: S603
        return proc.returncode, (proc.stdout or "") + (proc.stderr or "")
    except (OSError, subprocess.SubprocessError) as exc:
        return 1, str(exc)


class Deployer:
    def __init__(
        self,
        host: str,
        user: str = "root",
        key: str = "",
        port: int = 22,
        remote_root: str = DEFAULT_ROOT,
        plugin: str = PLUGIN,
        base_url: str = "",
        cookie: str = "",
        insecure: bool = False,
        runner: Runner | None = None,
        verify: Callable[[], dict[str, Any]] | None = None,
    ) -> None:
        self.host = host
        self.user = user
        self.key = key
        self.port = port
        self.remote_root = remote_root.rstrip("/")
        self.plugin = plugin
        self.base_url = base_url
        self.cookie = cookie
        self.insecure = insecure
        self.run = runner or shell_runner
        self._verify = verify
        self.steps: list[dict[str, Any]] = []
        self.stamp = time.strftime("%Y%m%d-%H%M%S")
        self.backup_dir = f"{self.remote_root}/plugins/{self.plugin}.bak-{self.stamp}"
        self.target = f"{self.remote_root}/plugins/{self.plugin}"
        self.remote_tar = f"{self.remote_root}/tmp/tidehouse.tar.gz"

    # ---------------------------------------------------------------- 基础动作
    def _step(self, name: str, ok: bool, detail: str = "") -> bool:
        self.steps.append({"step": name, "ok": ok, "detail": detail.strip()[:400]})
        return ok

    def ssh(self, command: str, timeout: int = 600) -> tuple[int, str]:
        args = ["ssh.exe" if sys.platform.startswith("win") else "ssh",
                "-o", "BatchMode=yes", "-o", "StrictHostKeyChecking=accept-new",
                "-o", f"ConnectTimeout=15", "-p", str(self.port)]
        if self.key:
            args[1:1] = ["-i", self.key]
        args += [f"{self.user}@{self.host}", command]
        return self.run(args)

    def scp(self, local: Path, remote: str) -> tuple[int, str]:
        args = ["scp.exe" if sys.platform.startswith("win") else "scp",
                "-o", "BatchMode=yes", "-o", "StrictHostKeyChecking=accept-new",
                "-P", str(self.port)]
        if self.key:
            args[1:1] = ["-i", self.key]
        args += [str(local), f"{self.user}@{self.host}:{remote}"]
        return self.run(args)

    # ---------------------------------------------------------------- 阶段
    def pack(self) -> Path | None:
        pkg = Path(ROOT) / "dist" / f"tidehouse-{self.stamp}.tar.gz"
        pkg.parent.mkdir(parents=True, exist_ok=True)
        code, out = self.run([
            "tar.exe" if sys.platform.startswith("win") else "tar",
            "-czf", str(pkg), "--exclude=__pycache__", "--exclude=*.pyc",
            "--exclude=*/views/house/api/*", "-C", str(ROOT), self.plugin,
        ])
        if code != 0 or not pkg.is_file():
            self._step("打包", False, out or "没有产物")
            return None
        self._step("打包", True, f"{pkg.stat().st_size / 1024 / 1024:.1f} MB")
        return pkg

    def upload(self, pkg: Path) -> bool:
        code, out = self.ssh(f"mkdir -p {self.remote_root}/tmp")
        if code != 0:
            return self._step("准备远端目录", False, out)
        code, out = self.scp(pkg, self.remote_tar)
        return self._step("上传", code == 0, out)

    def backup(self) -> bool:
        code, out = self.ssh(
            f"if [ -d {self.target} ]; then mv {self.target} {self.backup_dir} && echo BACKUP_OK; "
            f"else echo NO_OLD_PLUGIN; fi"
        )
        return self._step("备份旧目录", code == 0, out)

    def unpack(self) -> bool:
        code, out = self.ssh(
            f"set -e; rm -rf {self.target}.tmp; mkdir -p {self.target}.tmp; "
            f"tar -xzf {self.remote_tar} -C {self.target}.tmp; "
            f"rm -rf {self.target}; mv {self.target}.tmp {self.target}; "
            f"find {self.target} -name __pycache__ -type d -exec rm -rf {{}} + 2>/dev/null || true; "
            f"chown -R root:root {self.target}; echo UNPACK_OK"
        )
        return self._step("解包", code == 0 and "UNPACK_OK" in out, out)

    def migrate(self) -> bool:
        script = Path(ROOT) / "tools" / "migrate.py"
        remote = "/tmp/tide-migrate.py"
        code, out = self.scp(script, remote)
        if code != 0:
            return self._step("上传迁移脚本", False, out)
        code, out = self.ssh(f"python3 {remote} --data-root {self.remote_root}")
        return self._step("数据迁移", code == 0, out)

    def restart(self, label: str = "重启容器") -> bool:
        code, out = self.ssh("docker restart astrbot")
        if code != 0:
            return self._step(label, False, out)
        time.sleep(10)
        code, out = self.ssh("docker logs astrbot --tail 200 2>&1 | grep -E 'tide_house|潮汐小屋' | tail -5")
        return self._step(label, True, out)

    def verify(self) -> dict[str, Any]:
        if self._verify is not None:
            report = self._verify()
        else:
            sys.path.insert(0, str(ROOT / "tools"))
            import acceptance  # noqa: PLC0415

            report = acceptance.run(self.base_url, self.cookie, insecure=self.insecure)
        self._step("验收", bool(report.get("ok")), f"失败 {report.get('failed')} 项")
        return report

    def rollback(self) -> bool:
        code, out = self.ssh(
            f"if [ -d {self.backup_dir} ]; then rm -rf {self.target} && mv {self.backup_dir} {self.target} "
            f"&& echo ROLLBACK_OK; else echo NO_BACKUP; fi"
        )
        ok = self._step("回滚旧目录", code == 0 and "ROLLBACK_OK" in out, out)
        if ok:
            self.restart("回滚后重启")
        return ok

    # ---------------------------------------------------------------- 主流程
    def run_all(self, skip_verify: bool = False) -> dict[str, Any]:
        pkg = self.pack()
        if pkg is None:
            return self.report(False, "打包失败，线上没有任何改动")
        if not self.upload(pkg):
            return self.report(False, "上传失败，线上没有任何改动")
        if not self.backup():
            return self.report(False, "备份失败，为免丢数据没有继续")
        if not self.unpack():
            self.rollback()
            return self.report(False, "解包失败，已回滚")
        self.migrate()  # 迁移失败不算致命：新目录没有旧数据也能跑
        if not self.restart():
            self.rollback()
            return self.report(False, "容器重启失败，已回滚")
        if skip_verify:
            return self.report(True, "已部署，按要求跳过验收")
        report = self.verify()
        if not report.get("ok"):
            self.rollback()
            return self.report(False, "验收不通过，已回滚", acceptance=report)
        return self.report(True, "部署并验收通过", acceptance=report)

    def report(self, ok: bool, message: str, acceptance: dict[str, Any] | None = None) -> dict[str, Any]:
        return {
            "ok": ok,
            "message": message,
            "steps": self.steps,
            "backup_dir": self.backup_dir,
            "acceptance": acceptance,
        }


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description="潮汐小屋部署（带自动回滚）")
    parser.add_argument("--host", required=True)
    parser.add_argument("--user", default="root")
    parser.add_argument("--key", default="")
    parser.add_argument("--port", type=int, default=22)
    parser.add_argument("--remote-root", default=DEFAULT_ROOT)
    parser.add_argument("--base", default="", help="验收用的面板地址")
    parser.add_argument("--cookie", default="")
    parser.add_argument("--insecure", action="store_true")
    parser.add_argument("--skip-verify", action="store_true")
    parser.add_argument("--json", action="store_true")
    args = parser.parse_args(argv)

    deployer = Deployer(
        host=args.host, user=args.user, key=args.key, port=args.port,
        remote_root=args.remote_root, base_url=args.base, cookie=args.cookie, insecure=args.insecure,
    )
    report = deployer.run_all(skip_verify=args.skip_verify)
    if args.json:
        print(json.dumps(report, ensure_ascii=False, indent=2))
    else:
        print(("部署成功：" if report["ok"] else "部署失败：") + report["message"])
        for step in report["steps"]:
            print(f"  {'ok  ' if step['ok'] else 'FAIL'} {step['step']:<10} {step['detail'][:140]}")
        acc = report.get("acceptance") or {}
        if acc and not acc.get("ok"):
            for item in acc.get("items", []):
                if not item["ok"]:
                    print(f"  × {item['name']} → {item['why']}")
    return 0 if report["ok"] else 1


if __name__ == "__main__":
    raise SystemExit(main())
