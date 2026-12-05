# Live2D 模型放这里

仓库**不带**角色模型（`.moc3`、贴图、表情、物理文件都不进 git），原因有两个：

1. 模型是使用者的素材，授权情况各不相同，仓库不该替别人再分发；
2. 二进制文件会把仓库撑大，且改动无法 review。

## 放什么

在 `views/house/live2d/` 下建一个目录（默认叫 `tide/`，与 `live2d.js` 里的 `MODEL_URL` 对应），放：

```
views/house/live2d/tide/
├─ tide.model3.json     # 模型入口，里面的 Moc/Textures 要指向同目录文件
├── tide.moc3           # 骨架
├── texture_00.webp     # 贴图（可多张）
├── physics3.json       # 物理（可选）
└── exp/*.exp3.json     # 表情（可选，但视频通话的动作/表情会用到）
```

`model3.json` 里 `Moc` 写 `tide.moc3`，`Textures` 写 `texture_00.webp`（相对本文件，不要带上级路径）。

## 没有模型会怎样

页面不会报错，会**回退成手绘小人**并照常显示她的状态、日程、照片——功能在，只是没有 Live2D 立绘。
`GET /house/diagnose` 会把 `model-missing` 标成 error，方便你确认是「没放模型」而不是「坏了」。

## 换模型

改两个地方就够了：

1. 把新模型放进 `views/house/live2d/<名字>/`；
2. 改 `views/house/live2d.js` 里的 `MODEL_URL` 指向 `live2d/<名字>/xxx.model3.json`。

表情名要和 `house/prompts.py` 的 `MOTION_LABELS`、`live2d.js` 的 `GESTURES` 对得上，否则她「有动作没表情」。
