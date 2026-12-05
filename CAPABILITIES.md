# 能力清单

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

<!-- AUTO:BEGIN -->
<!-- 这个区块由 tools/capabilities_report.py 生成，别手改 -->
插件版本：`1.4.0`　接口 36 个　设备功能 9 项

### 插件接口（`/api/v1/plugins/extensions/astrbot_plugin_tide_house`）

| 方法 | 路径 | 说明 |
|---|---|---|
| GET | `/house/state` | 潮汐小屋实时状态 |
| GET | `/house/insight` | 生命/画廊/控制台数据 |
| GET | `/house/life` | 生命与画廊页面 |
| GET | `/house/capabilities` | 设备能力与功能路由 |
| POST | `/house/device/hello` | 设备上报自己的能力 |
| GET | `/house/diagnose` | 自我诊断：文件/服务商/健康 |
| GET | `/house/memory` | 记忆星图（读 LivingMemory） |
| GET | `/house/schedule` | 读取日程 |
| POST | `/house/schedule` | 保存日程 |
| POST | `/house/schedule/generate` | 让花影落闲庭重写日程 |
| GET | `/house/asset` | 以 base64 读取图片（页面兜底） |
| POST | `/house/room/<room_id>/generate` | 生成房间背景 |
| POST | `/house/photo` | 拍一张现场照片 |
| GET | `/house/photo/status` | 拍照进度 |
| GET | `/house/image/room/<room_id>` | 房间背景 |
| GET | `/house/image/photo/<name>` | 现场照片 |
| POST | `/house/call/start` | 开始视频通话 |
| POST | `/house/call/turn` | 视频通话一轮 |
| POST | `/house/call/end` | 结束视频通话 |
| POST | `/house/settings` | 保存小屋设置 |
| GET | `/house/chat` | 聊天记录 |
| POST | `/house/chat/send` | 发一条聊天 |
| POST | `/house/chat/read` | 聊天已读 |
| POST | `/house/chat/upload` | 上传聊天图片/语音/视频 |
| GET | `/house/chat/file/<name>` | 聊天文件 |
| POST | `/house/chat/tts` | 文字转语音 |
| GET | `/house/chat/stickers` | 表情包列表 |
| POST | `/house/chat/sticker` | 上传表情包 |
| GET | `/house/chat/sticker/<name>` | 表情包图片 |
| GET | `/house/diary` | 日记本 |
| POST | `/house/diary/generate` | 生成今天的日记 |
| POST | `/house/pokes/read` | 戳一戳已读 |
| POST | `/house/pokes/test` | 测试戳一戳 |
| GET | `/house/emotions` | 情绪词库 |
| POST | `/house/selfie` | 让她自拍一张 |
| POST | `/house/call/screen` | 共享屏幕帧 |

### 设备能力路由（`/house/capabilities` 里的 key）

| 功能 |
|---|
| `chat` |
| `schedule` |
| `memory_recall` |
| `image_gen` |
| `tts` |
| `video_call` |
| `local_llm` |
| `voiceprint` |
| `desktop_pet` |

### 配置层接口（`panel/`）

| 路径 |
|---|
| `/api/accounts` |
| `/api/apply` |
| `/api/assets` |
| `/api/check` |
| `/api/current` |
| `/api/identity/save` |
| `/api/persona/optimize` |
| `/api/status` |

### 备份命令（`backup/tide_backup.py`）

| 子命令 |
|---|
| `make` |
| `verify` |
| `restore` |
| `list` |
<!-- AUTO:END -->

## 边界

- 视频通话需要安全上下文（HTTPS 或 `127.0.0.1`），HTTP 面板下浏览器不给摄像头/麦克风；
- 移动端设备 id 由系统指纹派生，换系统会被当成新设备；
- 备份包含 API Key，属于敏感文件，不要放进公开网盘或提交仓库。
