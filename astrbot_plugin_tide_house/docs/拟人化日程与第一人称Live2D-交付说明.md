# 第六轮交付说明 · 拟人化日程 + 第一人称 Live2D

> 任务书：`E:\deepseek work\NEXT-拟人化日程与第一人称Live2D.md`（下称「任务书」）。
> 参考：`陪伴角色-自我与自主性-适配方案-分享版(2).md`（下称「自我方案」）。
> 版本 **v1.3.0** · build `2026-11-17-v7` · 线上 `39.106.37.44`（ssh 别名 `tidehouse`）。
> 拍板点全部按任务书第 6 节默认执行，没有中途等确认；与 §3.3 不一致的地方记在下面「取舍」。

## 0. 一句话

日程从「填满一天的清单」改成「她自己的日子」（身体/日常/自己的事/歇着分开记，允许空档和改主意，
有自己的小事和想知道的问题）；第一人称里站/坐的「她」换成同一个 Live2D 模型，
躺/泡澡保留手绘被子团，通话和第一人称共用一个实例，模型挂了自动退回手绘小人。

---

## 1. 任务 A：日程拟人化

### 1.1 数据模型（向后兼容）

每段新增 `kind` 与可选 `why`：

```json
{"start":"09:35","end":"10:40","room":"living","pose":"sit",
 "activity":"把昨天捡的贝壳按颜色分进玻璃罐，分到一半又改了主意",
 "kind":"agency","why":"想弄明白贝壳到底能分几类"}
```

- `kind ∈ {drive, routine, agency, rest}`，面板标签：身体 / 日常 / 自己的事 / 歇会儿。
- 顶层新增 `project`（12–24 字，1–2 周可完成、可失败、为她自己）与 `question`（10–20 字），**都可空**。
- `HouseState` 新增 `project` / `question`：`to_dict`、`from_dict`、`public_state` 都带上；
  老 `state.json` 缺字段读成空串（不编故事）。
- `set_schedule(..., project=None, question=None)`：`None`=保留（面板手改），`""`=清空（她今天没有这件事）。

### 1.2 新文件 `house/selfhood.py`

| 函数 | 作用 |
|---|---|
| `KINDS / KIND_LABELS` | 四种类型与中文标签 |
| `infer_kind(item)` | 旧数据 / LLM 漏写时按姿势+关键词推断：睡躺泡蜷发呆 → rest；吃煮洗刷冰箱 → drive；想弄明白/试试/研究/分/画/织… → agency；其余 routine |
| `trip_limit(energy)` | 出门上限：≥50 两段、35–50 一段、<35 不出门 |
| `tune_for_body(items, energy, satiety, mood, loneliness, day)` | 确定性（`random.Random(day)`）：砍超额出门→在家 rest + 换主意文案；没有 rest 就把 13:00 后最长的一段在家活动标 rest（不改文案）；agency 超过 2 段降级 routine |
| `schedule_stats(items)` | 段数 / 出门数 / 各 kind 计数，只给日志用 |

### 1.3 提示词 `house/prompts.py: schedule_prompt()`

重写成「她今天怎么过」，保留原角色、房间/pose 词表、JSON 约束；新增：

- 10–16 段、允许 5–15 分钟空档、至少 1 段 rest、agency 0–2 段；
- 出门最多 2 段、可以不出一整天；
- 允许改主意：「换好鞋又觉得麻烦，回来了」；
- 文案 10–26 字、她的视角、有身体感、不要通知腔/咨询腔；
- 体力/饱腹/心情/寂寞作为**只读**输入，明确写了「不要写数值、不要为了数值表演」；
- `project` / `question` 可空，宁缺毋滥。

`ai.make_schedule()` 把 `energy/satiety/mood/loneliness/clock` 传进去，把 `project/question`
（空串也传）写进 `set_schedule`，日志改成 `（16 段，rest=5 agency=2 出门=0）`。

### 1.4 空档修复

`find_active()` 不再用 `items[-1]` 兜底：

```
覆盖 minute → 用它；否则「开始时间 ≤ minute 的最后一段」；再没有才用第一段（凌晨）
```

`_humanize()` 只挪起点 ±6 分钟，**不再填满空档**（`prev_end + 2` 那行删了），相邻段不重叠即可。

### 1.5 兜底日程 `rooms.default_schedule()`

19 段旅游行程 → **16 段**她自己的日子：睡到自然醒、赖床刷手机、煎蛋糊了也吃掉、
上午把贝壳分罐（agency，分了两次）、阳台看海什么都不想（rest）、午后打盹、
换好鞋又不想出门（refusal）、看绘本、泡澡、睡。带 kind；`default_project()` =
「把捡回来的贝壳按颜色分进三个玻璃罐」、`default_question()` =「为什么汤总是不够鲜」。

### 1.6 后端接口

- `/house/schedule`（手动保存）：`normalize_schedule(default_kind="routine")`——手改的行没有类型就记「日常」，
  存着的那几行保留原 kind；**不动** project/question。
- `/house/schedule/generate`、`/house/schedule`（GET）、`/house/state` 都返回 project/question。

### 1.7 UI

- 日程行：`时间 | 活动 | 类型标签 | 房间`，标签是克制的小药丸（身体蓝、自己的事暖黄、歇会儿灰蓝）；
  鼠标停在那行显示「活动 · why」。
- 左上时间卡底部新增「给自己的小事 / 今天想弄明白」两行，**只在非空时显示**，都空就整块隐藏。
- 日程弹窗不新增控件（任务书要求），草稿保留原 kind。

### 1.8 线上真实跑的一次（证据）

把当天 `schedule_source` 改成 `default` 后重启，新提示词 21:17:10 成功：

```
tide_house: 2026-11-17 的日程写好了（16 段，rest=5 agency=2 出门=0）
```

`state.json` 里（原文照抄几条）：

- `project`: 把捡来的贝壳洗干净分好色，贴成床头一幅小画
- `question`: 水族馆夜场到底值不值得摸黑跑一趟
- `theme`: 宅家日才不是偷懒 ／ `note`: 哼，谁说宅一天就是偷懒，我这叫会过日子。
- 08:51 `bedroom/lie` [drive] 被子裹成鱼卷，尾巴尖搭在床沿，闹钟响三遍才按掉
- 11:48 `balcony/sit` [agency] 端着热可可去阳台坐着，晒到尾巴尖都暖了（why 今天的太阳不晒一晒太亏）
- 14:11 `living/sit` [agency] 补围裙上掉了线的小鲸鱼刺绣，手指被扎了两下
- 15:30 `entry/stand` [routine] 换好鞋站在玄关，想了想又把鞋踢回原位（why 商店街明天也还在）
- 空档 09:45→09:48、15:55→16:01、19:45→19:51 等（1–6 分钟），日志 0 个 Traceback。

第一次尝试（21:14:40）失败过一次：`写日程失败：没有可用的对话模型`——插件比对话模型先加载，
120 秒后自动重试成功。这是既有重试逻辑，没有改。

---

## 2. 任务 B：第一人称「她」改用 Live2D

### 2.1 结构

- `index.html`：`#godView` 里 `#fpCanvas` 之后加 `<div class="fp-fish-host" id="fpFishHost" hidden>`。
- `style.css`：`.fp-fish-host` 绝对定位、`z-index:4`（在画布之上、点/门 chip 之下）、`pointer-events:none`、`overflow:hidden`（裁掉出画的部分），canvas 全尺寸 + `transform-origin:50% 100%`。
- `live2d.js`：新增 `place({x, y, height, clipBottom, opacity, filter})`、`pause()`、`resume()`；
  `attach()` 换 host 时清掉摆放。**没改** `attach/layout/通话` 的原有行为。
- `fp3d.js`：`draw()` 末尾算 `herFrame()` 并调 `onFrame(info)`；新增 `setHerMode(on)`；
  `drawHer()` 在「站/坐 + Live2D 模式」时直接返回（躺/泡澡照旧画被子团）；Live2D 站立时补一小团接触阴影。
- `app.js`：`Fish` 增加 `mountFp / detachFp / failFp / placeFp / hideFpHost` 与 `where='fp'` 状态；
  进第一人称才懒加载模型（4096 纹理约 64MB）。
- `studio.js`：`HouseFP.onChange('enter'|'exit')` 挂/摘模型，`HouseFP.onFrame` 每帧喂 `Fish.placeFp`。

### 2.2 换算（关键）

模型在画布里是「撑满 host 高度、脚底贴画布底部中心」（`heightRatio:1 / bottom:0 / crop:true`），
所以每帧只要一个 CSS 变换：

```
k  = 模型屏幕高 / host 高
dx = x - host宽/2
dy = y - host高 + clipBottom * host高 * k
transform: translate(dx,dy) scale(k)   （transform-origin: 50% 100%）
```

- 站：`modelHeight = pxPerMeter * 1.5`，`y` = 脚底投影点。
- 坐：同一个比例，`clipBottom = 0.46`（腰以下渐隐，mask 渐变 6%，不是硬切），`y` = 坐垫投影点，
  所以不会「站穿沙发」。
- 躺/睡/泡澡：不发 `visible`，保留手绘被子团。
- 光照：按 `HousePhase` 给 canvas 加 `filter`（dawn 暖一点、dusk 偏橙、night 压到 0.64、deep 0.5），
  只作用在她身上，不整屏滤镜。

### 2.3 生命周期

- 只有一个模型实例；`Fish.host ∈ {'', 'fp', 'call'}`。
- 进第一人称 → `mountFp`（`HouseFP.setHerMode(true)` 触发静态层重烘，避免旧图里的小人叠在模型下面）；
  回全屋 / 切俯视独占 → `onChange('exit')` → `detachFp()` + `setHerMode(false)`。
- 打开通话：模型搬去 `#callFishHost`（`crop:false` 恢复通话构图），第一人称 host 收起；
  挂断：`HouseFP.active` 时搬回第一人称，否则保持通话布局。
- 她不在本间 / 被挡 / 躺姿 → `place(null)` + `pause()`（不空转）；重新可见 → `resume()`。
  收起整屋面板也会 `pause()`。
- 模型 404 / 没 WebGL → `console.warn` + `failFp()` → `setHerMode(false)`，退回手绘小人，`__ERRORS__` 0。

---

## 3. 验收对照

### 任务 A（§3.6）

| 项 | 结果 |
|---|---|
| 插件目录 grep 不再有「每天至少去海边/阳台/夜市」 | ✅ 只剩地点清单里的「夜市」这个名字 |
| 样例 LLM JSON（含 kind/project/question/空档/改主意）跑解析 | ✅ `tools/test_selfhood.py` 全过：11 段、kind 全合法、project/question 入库、空档停在前一段 |
| 体力 30/饱腹 55：出门 ≤1 且有 rest | ✅ 出门 0、有 rest（拍板点 #3 是 <35 不出门） |
| 体力 80：最多 2 段出门 | ✅ 2 段 |
| `default_schedule()` ≥1 rest、1 agency、kind 全合法、24:00、过 normalize | ✅ 16 段 / rest 5 / agency 2 / 24:00 |
| 面板截图：日程行有标签、时间卡有 project/question、旧 state 不报错 | ✅ `_shots/A1_panel.png`、`A1_timecard.png`、`A1_schedule.png`、`A2_online_day.png`、`A5_empty_self.png`、`A4_mobile_schedule.png` |
| 线上真跑一次，state.json 有 kind/project/question | ✅ 见 1.8；失败回落兜底、日志无 Traceback |

### 任务 B（§4.5）

| 项 | 结果 |
|---|---|
| 站/坐在 SPOTS 上、脚踩地、大小随距离变 | ✅ `B1_living_stand`、`B3_living_p2`、`B2_kitchen`（站）；`B3_bedroom_p2`（坐，腰以下渐隐） |
| bedroom/living/kitchen 各一张；换点跟着换位置；门洞正常 | ✅ `B3_bedroom_p2`、`B3_living_p2`/`B1`、`B2_kitchen`；10 次重复进入位置完全一致（`uniq=1`）；门洞 `doorTo('kitchen')` 后她不在那间→不显示、`doorTo('living')` 回来→位置正确，全程 1 个 canvas |
| `away` / `hidden` 不显示、条上文案不变 | ✅ `B5_away`、`B5_hidden`（`frame.visible=false`，host 收起） |
| 躺/睡/泡澡保持原效果，不出现「站着睡觉」 | ✅ `B9_bath`、`B9_sleep`（`pose=lie` 时不下发 visible） |
| 通话：正常挂载/说话/表情/结束回第一人称，无双模型 | ✅ `B4_call_over_fp`（通话时 DOM 里只有 1 个 `.live2d-canvas`，在 `#callFishHost`）、`B4_after_hangup`（回到 fp host，仍是 1 个） |
| 模型 404：回退手绘、页面不报错 | ✅ 临时改名 `tide.model3.json` 后：`herMode=figure`、`__ERRORS__=[]`、`B7_404_fallback`（截图），随后已还原 |
| 手机 390×820 不溢出、chip 可点 | ✅ `B6_mobile_fp`（420×860 外壳里的 390×820 iframe）、`A4_mobile_panel` |
| 通话时 FP ticker 停；切走 detach；刷新十次位置一致 | ✅ 通话时 `HouseFP.setVisible(false)`→stop；`houseGod.reset()` 后 `Fish.host=''`、0 个 canvas；10 次位置唯一值 1 |

---

## 4. 取舍 / 限制（写清楚，不装没问题）

1. **出门上限**：任务书 §3.3 写「energy<35 最多保留 1 段出门」，拍板点 #3 写「<35 不出门」。
   按拍板点实现（0 段），同时满足 §3.6 的「≤1」。
2. **`infer_kind` 词表**：只认明确词（睡得/睡着/发呆/泡澡/泡脚/蜷…），刻意不收「泡」「眯」单字——
   线上真日程里「泡沫」「眯着眼刷牙」会被误判成 rest，已修掉。
3. **坐姿是上半身**：`clipBottom=0.46` + 6% 渐隐，腿不显示；沙发/床沿会看到「腰以下断开」，
   但下半身藏在坐垫后面，比站穿沙发好。
4. **遮挡是画家算法**：Live2D 是整层叠在烘焙画面之上的，站在家具后面时她会**画在家具前面**
   （`B1_living_stand` 里站在沙发后但仍完整可见）。要更准得把 Live2D 渲到纹理再按深度合成，本轮不做。
5. **3 间「看不着」是既有的相机/站位问题**：entry（`stand` 点基本在相机背后）、bathroom（`mirror` 点投影在视口外）、
   balcony（`watch` 点被判定被挡）。手绘小人在这些点同样不显示，本轮**没有改相机**（任务书 §2 要求）。
6. **站/坐切换的重烘**：进第一人称时先烘一帧手绘，模型挂上后 `setHerMode(true)` 再重烘一次（约 2–8ms），
   第一帧可能闪一下手绘小人。
7. **内存**：模型 4096 纹理约 64MB，只在进第一人称/打视频时加载，退出即 `detach`（WebGL 上下文保留）。
8. **躺姿没接 Live2D**：「Live2D 只露头」的特写留到以后。
9. **`?t=` 只影响前端**：截图里状态行仍是真实时钟算的，属调试态（mock 里已按 `t` 重算 past/now/future）。

---

## 5. md5（v1.3.0，本地 = 宿主机 = 容器）

| 文件 | md5 |
|---|---|
| main.py | `fb9a7733646a407fb3e58f590be45892` |
| metadata.yaml | `98dcc040c33b5c1e2ecc36ef9af82c6b` |
| house/state.py | `ff5b7446b777fefdca2340c7ecc515ff` |
| house/selfhood.py（新） | `fad66d0dd74dfce3f53d1860dd18fba1` |
| house/prompts.py | `9a44e49e6ba7b347421482fb483b8e89` |
| house/ai.py | `6a20c85ae3ddd12f1428fcd5210d6471` |
| house/rooms.py | `50c47f00a5afd97a5a1734489622a72a` |
| views/house/index.html | `98a751cac47ecad79e69ab6bd04e8b7c` |
| views/house/app.js | `394570491fdf46080c7c51102a851fcc` |
| views/house/studio.js | `aa785844fb9a4f0931441b060409443e` |
| views/house/fp3d.js | `93b2ce10aa053e9be2846227cb2dcfa4` |
| views/house/style.css | `b93e1243c4a893078e44e490a1632a19` |
| views/house/live2d.js | `e254abe2a57c10266a293dc0ce726184` |

未变：`house/audio.py`、`house/media.py`、`house/mood.py`、`house/diary.py`、`views/house/god2d.js`（沿用任务书 §8 的 v1.2.0 基线）。

旧基线（v1.2.0，任务书 §8）用于回归对比：`main.py eb2bd…`、`state.py f0125…`、`fp3d.js 2d79c…`、
`app.js 3e03a…`、`studio.js 5dff7…`、`style.css 5cb5d…`、`index.html 8e317…`。

---

## 6. 回滚

1. 代码：把上表 13 个文件换回 `v1.2.0` 那版（`state.json.bak-before-v7` 同目录留了部署前的 state）。
2. 数据：`state.json` 里 `project/question/kind` 都是**追加字段**，老代码读不认就忽略，
   **不需要**改数据也能回滚；`schedule_source` 保持 `llm` 即可。
3. 界面：`views/house/api/...` 不动；前端如果只回滚 `fp3d.js`（去掉 `onFrame`），`app.js` 会拿到 `undefined` → `placeFp` 直接 return，页面仍正常（只是没模型）。
4. 部署：`docker restart astrbot` 后看 `docker logs astrbot | grep tide_house` 是否 `潮汐小屋已开门`。

---

## 7. 本地怎么复验

```bash
cd E:\deepseek work\haibian-v8
python tools\test_selfhood.py                     # 任务 A 全部检查
python tools\make_mock.py                         # 兜底日程冒烟页
set FISH_STATE=E:\deepseek work\_tmp\online_state.json
python tools\make_mock.py                         # 用线上真实那一天渲染
node E:\deepseek work\_tmp\shot.mjs <views/house> "api/v1/plugins/test/index.html?god=1&nodb=1&fp=living&point=2&t=13:30&mroom=living&mpose=stand&mact=stand" out.png 1440 900 '#godView' 6000
```

第 8 个参数可以传 base64 的 JS（`page.evaluate`），用来测「通话 / 挂断 / 404 / 十次刷新」这类流程。
