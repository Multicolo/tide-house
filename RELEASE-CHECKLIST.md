# 发布前清单

公开仓库、发版、交付给别人之前，照着走一遍。能机械判定的已经做成脚本，别靠肉眼。

## 1. 机械检查（必跑）

```bash
python tools/preflight_release.py      # 退出码 0 才算过
python panel/test_panel.py             # 配置层
python panel/test_assets.py            # 素材导入
python backup/test_backup.py           # 备份
python tools/test_insight.py           # 生命/画廊/控制台
python tools/test_device.py            # 设备能力契约
python tools/test_selfhood.py          # 日程与身体状态
python clients/desktop/test_caps.py    # 客户端能力探测
python tools/test_acceptance.py        # 验收脚本自身
python tools/test_doc_commands.py      # 文档命令提取器
python tools/test_diagnose.py          # 自我诊断
python tools/doc_commands.py           # 文档里的安全命令真的能跑
python tools/check_deploy.py           # systemd / nginx / 部署文档一致性
python tools/rehearsal.py              # 本地全链路演练（迁移→服务→接口→备份→恢复→前缀挂载，18 项）
```

## 1.5 部署 + 验收（一条命令，失败自动回滚）

```bash
python tools/deploy.py --host 39.106.37.44 --user root --key "<你的 pem>" \
    --base https://39.106.37.44:8443 --insecure
```

它会：打包 → 上传 → 备份旧目录 → 解包 → 迁数据 → 重启 → 验收；
**验收不过、解包失败或容器起不来，都会自动滚回旧目录并重启**，然后告诉你坏在哪一步。
`--skip-verify` 只部署不验收（不推荐），`--json` 出机器读数。

也可以单独跑验收：

```bash
python tools/acceptance.py --base https://39.106.37.44:8443 --insecure
```

七项：插件页入口、`/house/state`、`/house/insight`、`/house/capabilities`、`/house/diagnose`、`/house/life`、响应不含旧标识。
只发 GET，不改任何东西；每项失败都会打印「失败意味着什么」。**退出码 0 才算部署成功。**

`preflight_release.py` 会挡这几类：

| 检查码 | 挡什么 |
|---|---|
| `secret` | GitHub token、`sk-` key、AWS key、私钥块、明文口令赋值 |
| `secret-file` | `.env` / `.pem` / `.key` / `.ppk` 进了仓库 |
| `old-name` | 旧标识残留（迁移脚本是唯一例外，见脚本里的 `ALLOW`） |
| `missing` | LICENSE / NOTICE / README / metadata.yaml 缺一个 |
| `version-sync` | `metadata.yaml` 的版本与 `main.py` 的 `PLUGIN_VERSION` 不一致 |
| `repo-empty` | `metadata.yaml` 的 `repo` 字段是空的 |
| `big-file` | 单文件超过 5MB |
| `missing-test` | 七套自测少了一套 |

## 2. 人要做、脚本做不了的事

- [ ] **吊销用过的 GitHub token**（会话里出现过的那些），换新；仓库里不留 token。
- [ ] 确认远端是 `Multicolo/tide-house`，需要时把仓库从私有转公开。
- [ ] 确认 `NOTICE.md` 里的上游署名还在（Lysmor 是 AGPL-3.0，这是许可要求，不是客气）。
- [ ] 确认 Live2D 模型的授权：模型与贴图是自备素材，公开仓库不带他人模型。
- [ ] 服务器侧先跑 `tools/migrate.py` 迁数据，再 `python tools/deploy.py` 部署，日志里能看到 `潮汐小屋已开门`。
- [ ] 部署后手工点一遍：插件页、生命/画廊页、视频通话、`/house/capabilities`。
- [ ] 客户端**改了 caps 就要重新打包**：桌面 `python -m PyInstaller ... 潮汐小屋.spec`；安卓 `build_apk.ps1`。
      只改仓库不重打包，线上客户端还是旧的能力清单。

## 3. 已知限制（发布说明里要写清）

- 服务器 2 vCPU / 1.6GB，**不跑本地模型、不跑生图、不转码**；这些都在设备或云端。
- 视频通话要摄像头/麦克风：HTTP 面板下浏览器不给权限，必须 HTTPS 或 `127.0.0.1`。
- 移动端设备 id 由系统指纹派生，换系统会变；服务器会把它当成新设备。
- 记忆星图未做：依赖 LivingMemory 的可读接口，接口形态未确认。
