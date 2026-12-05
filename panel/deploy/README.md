# 装到服务器上（复制粘贴版）

目标：把配置层挂到面板的 `/tide-config/` 下，带令牌，跑成 systemd 服务。
下面每一步都可以直接粘；只有 `<...>` 要替换。

## 0. 前提

- 服务器上 `python3` 可用（Ubuntu 自带的就行，本服务只用标准库）；
- 代码在 `/opt/tide-house`（`git clone` 或 `scp` 都行），下面命令都假定这个路径；
- AstrBot 数据根在 `/opt/qqbot/astrbot-data`（不同就改 service 里的 `--data-root`）。

## 1. 生成令牌并存到环境文件

```bash
python3 -c "import secrets;print('TIDE_CONFIG_TOKEN='+secrets.token_urlsafe(24))" | sudo tee /etc/tide-config.env
sudo chmod 600 /etc/tide-config.env
cat /etc/tide-config.env                      # 记下这串，打开页面要用
```

## 2. 装 systemd 服务

```bash
sudo cp panel/deploy/tide-config.service /etc/systemd/system/tide-config.service
sudo systemctl daemon-reload
sudo systemctl enable --now tide-config
systemctl status tide-config --no-pager | head -12
curl -s http://127.0.0.1:8901/api/status              # 应该 401（没带令牌）
curl -s -H "X-Tide-Token: <刚才那串>" http://127.0.0.1:8901/api/status
```

## 3. 挂到面板

把 `panel/deploy/nginx-tide-config.conf` 的内容放进面板那个 `server` 块里，然后：

```bash
sudo nginx -t && sudo systemctl reload nginx
```

## 4. 打开页面

```
https://<面板地址>/tide-config/?token=<刚才那串>
```

令牌会被存进浏览器的 sessionStorage，之后刷新不用再带。关掉标签页就失效（sessionStorage 语义）。

## 出问题先看这三条

| 现象 | 多半是 | 怎么确认 |
|---|---|---|
| 浏览器 404 | 面板的 `proxy_pass` 结尾少了 `/` | `curl -sI https://<面板>/tide-config/` |
| 浏览器 401 | 没带令牌，或令牌与 `/etc/tide-config.env` 不一致 | `curl -s -H "X-Tide-Token: <串>" http://127.0.0.1:8901/api/status` |
| 页面能开但按钮全红 | 服务起来了但读不到数据根 | `journalctl -u tide-config -n 30`，看 `--data-root` 对不对 |

## 边界

- 令牌是**进程级**的：所有使用者共用一个。它防的是「公网裸奔」，不是多用户隔离；要多用户，用面板自己的账号体系。
- 本服务只绑 `127.0.0.1`，不要改成 `0.0.0.0` 直接暴露。
- 它只写 `plugin_data/<plugin>/` 与 `config/`，且写前备份；不会删文件。
