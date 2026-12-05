# 潮汐小屋 · 配置层（M1）

把 Lysmor 的「一键配置方案」里能在服务器上成立的部分搬过来：

| Lysmor 向导里的块 | 这里做不做 | 原因 |
|---|---|---|
| 📝 账号清单 | ✅ 做了 | 只读展示，告诉你缺哪把钥匙、去哪注册 |
| 🔧 自动装机（Python/Ollama/ffmpeg/模型） | ❌ 不做 | 那是 Windows 本机装的；服务器是 Ubuntu 容器，装 Ollama 会直接撑爆 1.6GB |
| ⚡ 一键自动配置 | ✅ 做了 | 合并写入 AstrBot 插件配置，写前备份 |
| 🧬 身份词 / 优化成提示词 | ✅ 做了 | 调你的 DeepSeek Key 扩写，结果落 `settings.json` |
| 🎨 素材导入 | ✅ 做了 | 表情包 / 房间背景 / Live2D；白名单扩展名 + 体积上限 + 文件名校验 |
| 🔊📷 声纹与脸 | ❌ 不做 | 要麦克风和摄像头，服务器没有；那是客户端该干的事 |

## 跑起来

```bash
python3 panel/server.py --port 8901 --data-root /opt/qqbot/astrbot-data
# 打开 http://127.0.0.1:8901/
```

单文件、只用标准库，不需要 pip 装任何东西。

## 挂到面板上

三种形态，选一种；业务代码只有一份（`ConfigStore` / `AssetStore` / `checks`），不会出现「独立版能写、挂载版不能写」。

### A. 独立进程 + 反代（最省事，面板是任意语言都能用）

```bash
python3 panel/server.py --port 8901 --data-root /opt/qqbot/astrbot-data
```

```nginx
location /tide-config/ {
    proxy_pass http://127.0.0.1:8901/;
    proxy_set_header Host $host;
    proxy_set_header X-Real-IP $remote_addr;
}
```

### B. 进程内挂载（面板是 FastAPI/Starlette 时用这个）

```python
from starlette.middleware.wsgi import WSGIMiddleware
from panel.wsgi import make_app

app.mount("/tide-config", WSGIMiddleware(make_app("/opt/qqbot/astrbot-data", prefix="/tide-config")))
```

挂上去之后认证由面板那一层负责——本模块**不做登录，也不该做**。

### C. 前端直连（不推荐）

页面已改成相对路径，能挂在任意子路径下；但把 `/tide-config/` 直接暴露到公网且不套认证，等于把改写配置的权限给了所有人。

⚠️ 无论哪种形态：这个服务**没有内置鉴权**。默认只绑 `127.0.0.1`；要挂公网，前面必须有认证。

## 鉴权

默认**不鉴权**（只绑 `127.0.0.1`）。要挂到公网时二选一：

**A. 用前置面板的认证**（推荐）：nginx 只放行已登录的请求，或把 `WSGIMiddleware` 挂进有登录态的应用。

**B. 用内置令牌**（独立进程时最省事）：

```bash
python3 panel/server.py --port 8901 --data-root /opt/qqbot/astrbot-data --token <一串随机字符>
# 或 TIDE_CONFIG_TOKEN=<...> python3 panel/server.py ...
```

开了令牌后 `/api/*` 必须带以下任一：`X-Tide-Token: <token>`、`Authorization: Bearer <token>`、`?token=<token>`。

页面本身不拦（否则没法弹输入框）：打开 `http://host:8901/?token=<token>` 会把令牌存进 sessionStorage，
之后请求自动带上；令牌错了会弹一次输入框。WSGI 挂载同理：`make_app(root, prefix="/tide-config", token="<...>")`。

⚠️ 令牌是**进程级**的，防的是「公网裸奔」，不是多用户隔离。要隔离用户，用前置面板的账号体系。

## 常驻（systemd）

完整安装步骤见 [`deploy/README.md`](deploy/README.md)（生成令牌 → 装服务 → 挂 nginx → 打开页面）。
最小版本：

```bash
sudo cp panel/deploy/tide-config.service /etc/systemd/system/
sudo systemctl daemon-reload && sudo systemctl enable --now tide-config
journalctl -u tide-config -n 20
```

## 接口

| 方法 | 路径 | 说明 |
|---|---|---|
| GET | `/api/status` | 数据根、配置文件是否存在、插件名 |
| GET | `/api/current` | 当前配置，**Key 一律掩码** |
| GET | `/api/accounts` | 账号清单（必需/可选、去哪注册、干什么用） |
| GET | `/api/check` | 体检：Python/目录可写/插件目录/LLM Key/端点可达/磁盘 |
| POST | `/api/apply` | 合并写配置，写前备份 `*.bak-<时间戳>` |
| POST | `/api/persona/optimize` | 身份词 → 人设提示词（需要 Key） |
| POST | `/api/identity/save` | 保存人设到 `settings.json` |
| GET | `/api/assets?kind=&sub=` | 列出某类素材 |
| POST | `/api/assets?kind=&sub=` | 上传素材（裸二进制体 + `X-File-Name` 头），同名先备份 |

## 自测

```bash
python3 panel/test_panel.py     # 不联网，全部走本地临时目录
```

## 边界

- 只写 `<data-root>/config/` 和 `<data-root>/plugin_data/<plugin>/`，越界直接抛错；
- 未知配置项拒绝（400），不静默丢弃；
- Key 只进不出，日志不打印请求体。
