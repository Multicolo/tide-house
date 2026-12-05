# 潮汐小屋（Tide House）

一个 AstrBot 插件：让她住进一间靠海的房子，按自己的日程生活，随时能在网页上看她。

- 整屋俯视平面 + 点房间进第一人称探房，Live2D 站着/坐着；
- 每天由 LLM 写 10–16 段日程，允许空档和改主意；
- 问她在干嘛时用千问生成一张与当前状态一致的现场照片；
- 网页里能打视频通话，动作/表情/视线由她自己挑；
- Windows exe 与 Android apk 两个客户端，登录后把面板页面装进独立窗口，
  并在本机起 `127.0.0.1` 代理，让浏览器把页面当安全上下文，摄像头和麦克风才可用；
- 附带：配置层（体检/写配置/素材导入）、灾后备份、生命/画廊/控制台页、设备能力契约。

项目已整体改名：包名 `astrbot_plugin_tide_house`、显示名「潮汐小屋」、客户端 `TideHouse`；旧标识已从代码与文档中移除。

---

## 三条主线

### ① 装插件

```bash
# 把插件目录放进 AstrBot 的 data/plugins/，然后重启
docker restart astrbot
docker logs astrbot --tail 200 | grep tide_house     # 应看到「潮汐小屋已开门」
```

面板 → 插件 → 「潮汐小屋」→ 打开页面（`/api/v1/plugins/astrbot_plugin_tide_house/views/house`）。
另有一页只读的「生命 / 画廊 / 控制台」，地址见 [使用说明](astrbot_plugin_tide_house/docs/使用说明.md)。

### ② 从旧版迁移

插件改名后数据目录与面板路径都变了。服务器侧一条脚本（幂等、只复制不删）：

```bash
python tools/migrate.py --data-root <服务器数据根> --dry-run   # 先演练，不写盘
python tools/migrate.py --data-root <服务器数据根>             # 再执行（幂等）
```

客户端本地目录同样要从旧 `%APPDATA%` 子目录迁到 `%APPDATA%\TideHouse`（登录 token 在里面）。

### ③ 部署 + 验收（一条命令，失败自动回滚）

```bash
python tools/deploy.py --host <host> --user root --key "<你的 pem>" \
    --base https://<host>:8443 --insecure
```

它会：打包 → 上传 → 备份旧目录 → 解包 → 迁数据 → 重启 → 验收；
验收不过、解包失败或容器起不来，都会**自动滚回旧目录并重启**，然后告诉你坏在哪一步。

单独验收（只发 GET，不改任何东西）：

```bash
python tools/acceptance.py --base https://<host>:8443 --insecure
```

发布前自检：`python tools/preflight_release.py`（退出码 0 才算过）。完整清单见 [发布前清单](RELEASE-CHECKLIST.md)。

---

## 目录

| 路径 | 说明 |
|---|---|
| `astrbot_plugin_tide_house/` | AstrBot 插件本体（`main.py` + `house/` + `views/house/`） |
| `astrbot_plugin_tide_house/docs/` | 使用说明、交付说明、设备能力契约 |
| `panel/` | 配置层：账号清单 / 体检 / 一键写配置 / 身份词优化 / 素材导入 |
| `backup/` | 灾后备份：打包 / 分片 / 校验 / 恢复 |
| `clients/desktop/` | Windows 客户端（Edge `--app` + 本地代理，PyInstaller onedir） |
| `clients/android/` | Android 客户端（WebView + 本地代理，手工 aapt2/javac/d8 构建） |
| `clients/shared/` | 两端共用的登录页源（`build_login.py` 生成两份） |
| `tools/` | 部署、验收、发布自检、各模块自测 |
| `docs/` | 故障排查等运维文档 |

## 常见故障

| 现象 | 多半是 | 怎么确认 |
|---|---|---|
| 插件页 404 | 插件没加载 / 路由前缀不对 | `acceptance.py` 第一项；`docker logs \| grep tide_house` |
| 页面在但没她 | Live2D 模型 404，回退手绘 | 开发者工具看 `live2d/tide/tide.model3.json` 是否 200 |
| 视频通话没有摄像头/麦克风 | 面板是 HTTP，浏览器不给权限 | 换 HTTPS 或用 `127.0.0.1`（客户端已内置代理就是为了这个） |
| 语音不出声 | 音色服务没配 / 音色 id 被改 | `settings.json` 的 `audio_providers_json` 里 `voice` 必须是服务端的音色 id（`dafeiyu` 是外部语音服务的固定标识，不是本项目名） |
| 配置层页面按钮全灰 | 反代前缀没透传 / WSGI 挂载前缀不匹配 | 看请求是否打到 `/tide-config/api/...` |
| 「一键写配置」报未知配置项 | 字段不在白名单 | 白名单在 `panel/server.py` 的 `apply()` 里，加字段要同时改代码 |
| 验收里「响应不含旧标识」红 | 部署的还是旧版本 | 这就是它存在的意义：旧版本会带着旧名字返回 |
| 设备能力全是 `unavailable` | 客户端没上报 / 掉线超 90 秒 | `GET /house/capabilities` 看 `online` 是否为 0 |

更多排查看 [故障排查](docs/故障排查.md)。

## 已知限制

- 服务器按 2 vCPU / 1.6GB 设计：**不跑本地模型、不跑生图、不转码**，这些在设备或云端。
- 视频通话要摄像头/麦克风：HTTP 面板下浏览器不给权限，必须 HTTPS 或 `127.0.0.1`。
- 移动端设备 id 由系统指纹派生，换系统会变，服务器会当成新设备。
- 记忆星图未做：依赖 LivingMemory 的可读接口，接口形态未确认。
- 配置层**没有内置鉴权**，默认只绑 `127.0.0.1`，挂公网必须前面套认证。

## 许可

以 **AGPL-3.0** 发布（见 [LICENSE](LICENSE)）。参考并改写了 [Lingximo/Lysmor](https://github.com/Lingximo/Lysmor) 的部分设计与后续模块，上游同为 AGPL-3.0，署名见 [NOTICE](NOTICE.md)。
角色素材（Live2D 模型、贴图、表情）由使用者自备，不在本仓库声明授权。
