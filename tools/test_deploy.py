#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""部署脚本 · 自测（假 runner，不碰网络、不碰服务器）

跑法：python tools/test_deploy.py
覆盖：成功路径 / 验收不过要回滚 / 解包失败要回滚 / 打包失败不碰线上 /
      备份失败不继续 / 回滚命令顺序对不对。
"""

from __future__ import annotations

import sys
import tempfile
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
import deploy  # noqa: E402

FAILS: list[str] = []


def check(name: str, cond: bool, detail: str = "") -> None:
    print(f"  {'ok  ' if cond else 'FAIL'} {name}" + (f"  · {detail}" if detail else ""))
    if not cond:
        FAILS.append(name)


class FakeRunner:
    """按命令内容编造返回值；fail 里写场景名来注入故障。"""

    def __init__(self, fail: set[str] | None = None) -> None:
        self.cmds: list[list[str]] = []
        self.fail = fail or set()

    def joined(self) -> str:
        return " ;; ".join(" ".join(c) for c in self.cmds)

    def __call__(self, args: list[str]) -> tuple[int, str]:
        self.cmds.append(args)
        line = " ".join(args)

        if args[0] in {"tar", "tar.exe"} and "-czf" in args:
            if "pack" in self.fail:
                return 1, "tar: boom"
            pkg = Path(args[args.index("-czf") + 1])
            pkg.parent.mkdir(parents=True, exist_ok=True)
            pkg.write_bytes(b"x" * 128)
            return 0, ""

        if "tar -xzf" in line:
            if "unpack" in self.fail:
                return 1, "tar: unexpected EOF"
            return 0, "UNPACK_OK"

        if "ROLLBACK_OK" in line:
            return 0, "ROLLBACK_OK"

        if "mv" in line and ".bak-" in line and "if [ -d" in line:
            if "backup" in self.fail:
                return 1, "mv: permission denied"
            return 0, "BACKUP_OK"

        if "docker restart" in line:
            if "restart" in self.fail:
                return 1, "docker: no such container"
            return 0, "astrbot"

        if "docker logs" in line:
            return 0, "tide_house: 潮汐小屋已开门"

        if args[0].endswith("scp") or args[0].endswith("scp.exe"):
            if "upload" in self.fail:
                return 1, "scp: connection lost"
            return 0, ""

        if "mkdir -p" in line:
            return 0, ""

        return 0, ""


def make(fail=None, verify_report=None, override_pack=True):
    runner = FakeRunner(fail)
    d = deploy.Deployer(
        host="example.test", key="/tmp/k.pem", base_url="http://x",
        runner=runner,
        verify=(lambda: verify_report) if verify_report is not None else None,
    )
    # 打包落到临时目录，别污染仓库
    if override_pack:
        tmp = Path(tempfile.mkdtemp(prefix="tide-deploy-"))
        d.pack = lambda: _pack(d, runner, tmp)  # type: ignore[assignment]
    return d, runner


def _pack(d, runner, tmp):
    pkg = tmp / "tidehouse.tar.gz"
    pkg.write_bytes(b"x" * 128)
    d._step("打包", True, "0.1 MB")
    return pkg


def main() -> int:
    print("[1] 成功路径：部署 + 验收通过，不回滚")
    ok_verify = {"ok": True, "failed": 0, "items": []}
    d, runner = make(verify_report=ok_verify)
    rep = d.run_all()
    check("整体成功", rep["ok"] is True, rep["message"])
    joined = runner.joined()
    check("没有回滚命令", "ROLLBACK_OK" not in joined and ".bak-" not in joined.replace(d.backup_dir, ""),
          joined[-160:])
    check("顺序：备份在解包前", joined.index("mv") < joined.index("tar -xzf"), "backup->unpack")
    check("重启过", "docker restart" in joined)
    check("验收记进步骤", any(s["step"] == "验收" for s in rep["steps"]))

    print("[2] 验收不过：必须回滚")
    bad_verify = {"ok": False, "failed": 2,
                  "items": [{"name": "实时状态", "ok": False, "why": "插件没加载"}]}
    d, runner = make(verify_report=bad_verify)
    rep = d.run_all()
    check("整体失败", rep["ok"] is False)
    check("说明写了回滚", "回滚" in rep["message"], rep["message"])
    joined = runner.joined()
    check("真的执行了回滚", "ROLLBACK_OK" in joined or d.backup_dir in joined)
    check("回滚后重启", joined.count("docker restart") >= 2, str(joined.count("docker restart")))
    check("带上验收细节", (rep.get("acceptance") or {}).get("failed") == 2)

    print("[3] 解包失败：回滚")
    d, runner = make(fail={"unpack"}, verify_report=ok_verify)
    rep = d.run_all()
    check("整体失败", rep["ok"] is False, rep["message"])
    check("提到回滚", "回滚" in rep["message"])
    check("没跑验收", not any(s["step"] == "验收" for s in rep["steps"]))

    print("[4] 打包失败：线上零改动")
    d, runner = make(fail={"pack"}, override_pack=False)
    rep = d.run_all()
    check("整体失败", rep["ok"] is False)
    remote = [c for c in runner.cmds if c[0].endswith("ssh") or c[0].endswith("scp") or c[0].endswith("ssh.exe") or c[0].endswith("scp.exe")]
    check("一条远程命令都没发", remote == [], str(len(remote)))
    check("说明写清没动线上", "没有任何改动" in rep["message"], rep["message"])

    print("[5] 上传失败：不备份不解包")
    d, runner = make(fail={"upload"})
    rep = d.run_all()
    check("整体失败", rep["ok"] is False)
    joined = runner.joined()
    check("没有备份/解包", "tar -xzf" not in joined and ".bak-" not in joined)

    print("[6] 备份失败：不继续")
    d, runner = make(fail={"backup"})
    rep = d.run_all()
    check("整体失败", rep["ok"] is False)
    check("没有解包", "tar -xzf" not in runner.joined())
    check("说明写了保全数据", "没有继续" in rep["message"], rep["message"])

    print("[7] 重启失败：回滚")
    d, runner = make(fail={"restart"})
    rep = d.run_all()
    check("整体失败", rep["ok"] is False)
    check("说明写了回滚", "回滚" in rep["message"], rep["message"])

    print()
    if FAILS:
        print("FAILED:", ", ".join(FAILS))
        return 1
    print("ALL OK")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
