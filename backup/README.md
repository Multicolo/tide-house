# 潮汐小屋 · 灾后备份（M2）

Lysmor 的 `tools/nirvana` 是「整包备份 + 分片上传 + 换机恢复 + 自检」。服务器上能落地的部分压成这里的一个单文件工具，
只用标准库，不依赖任何云盘 SDK（上传由你自己的 rclone / scp / 网盘客户端做，工具只负责产出和校验）。

## 备份的是什么

| 内容 | 路径 |
|---|---|
| 她的状态、日记、照片、房间背景 | `plugin_data/astrbot_plugin_tide_house/` |
| 插件配置（**含 API Key**） | `config/astrbot_plugin_tide_house_config.json` |

代码不在备份里——代码在 git，随时能取回；备份只保「她的记忆」。

> ⚠️ 备份包里的配置带着 Key，等于一份密钥备份。别丢进公开网盘，别提交进仓库。

## 用法

```bash
# 打一份
python3 backup/tide_backup.py make --data-root /opt/qqbot/astrbot-data --out /root/backups

# 大包切成 20MB 一片（便于传网盘）
python3 backup/tide_backup.py make --data-root /opt/qqbot/astrbot-data --out /root/backups --split-mb 20

# 校验（退出码 0=通过，2=不通过）
python3 backup/tide_backup.py verify /root/backups/tidehouse-backup-20261205-141735.tar.gz

# 换机恢复（默认先校验；目标非空要 --force，会先把旧目录另存）
python3 backup/tide_backup.py restore /root/backups/tidehouse-backup-20261205-141735.tar.gz \
  --to /opt/qqbot/astrbot-data --force

# 看有哪些备份
python3 backup/tide_backup.py list /root/backups
```

## 每天自动备份

```cron
# 每天 04:10 打一份，保留最近 14 份
10 4 * * * cd /opt/tide-house && /usr/bin/python3 backup/tide_backup.py make --data-root /opt/qqbot/astrbot-data --out /root/backups >> /var/log/tide-backup.log 2>&1
20 4 * * * find /root/backups -name 'tidehouse-backup-*.tar.gz' -mtime +14 -delete
```

## 设计上的几个默认值（都是有意的）

- **restore 默认先 verify**：脏包不恢复，避免把改坏的备份盖到线上；
- **非空目标拒绝**：`--force` 才动，且先把旧目录另存成 `*.pre-restore-<时间戳>`；
- **拒绝 tar 穿越**：包内出现绝对路径或 `..` 直接报错；
- **分片必须齐**：缺一片就报错，绝不拼半成品；
- **清单独立**：`*.manifest.json` 记每个文件的 sha256，可单独传，也可只用来核对。

## 自测

```bash
python3 backup/test_backup.py
```

覆盖：打包、校验、改内容能抓、缺文件能抓、分片拼回、缺分片报错、恢复到空目录、非空拒绝、`--force` 另存、拒绝穿越。
