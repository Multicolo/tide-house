"""提示词：角色、照片、房间背景、日程与通话。"""

from __future__ import annotations

from typing import Any

from .rooms import ALL_ROOMS, OUTSIDE, ROOMS, is_outside, room

CHARACTER_LOOK = (
    "蓝发鲸鱼女仆少女：深蓝色长发、发梢偏亮蓝，鲸鱼耳鳍，白色荷叶边女仆头饰配蓝色蝴蝶结，"
    "深蓝色长袖女仆连衣裙、白色荷叶边围裙（围裙上有小鲸鱼刺绣），白色泡泡袖，"
    "蓝色大眼睛，白色荷叶边短袜与深蓝玛丽珍鞋，身后有一条蓝色鲸鱼尾巴"
)

POSE_TEXT = {
    "sleep": "蜷成一团睡着",
    "nap": "靠在软东西上打盹",
    "lie": "趴着晃脚",
    "sit": "坐着，身体放松",
    "stand": "站着",
    "walk": "慢慢走",
    "run": "跑起来",
    "swim": "在水里游",
    "float": "仰面漂着",
    "splash": "拍水",
    "dive": "潜进水里",
    "tail": "尾巴露出水面",
    "cook": "在灶台前忙，手里拿着锅铲",
    "taste": "端着勺子尝味道",
    "wash": "在水池边洗碗",
    "open_fridge": "打开冰箱探头找吃的",
    "bath": "泡在浴缸里，头上顶着毛巾",
    "brush": "拿着牙刷",
    "mirror": "对着镜子",
    "hum": "哼歌",
    "stretch": "伸懒腰",
    "read": "捧着书",
    "phone": "低头看手机",
    "dance": "跟着音乐晃",
    "watch": "托着腮看远处",
    "lean": "趴在栏杆上",
    "dry_hair": "用毛巾擦头发",
    "build": "蹲着堆沙堡",
    "collect": "弯腰捡贝壳",
    "change_shoes": "蹲着换鞋",
    "arrive": "刚进门",
    "leave": "准备出门",
    "curl": "抱着抱枕缩着",
}

STYLE = (
    "日系动画风格，干净的赛璐璐上色，柔和的自然光，色彩清透，"
    "画面完整，生活感强，不要文字、水印、边框，不要崩坏的手指"
)


def character_look() -> str:
    return CHARACTER_LOOK


def pose_text(pose: str) -> str:
    return POSE_TEXT.get(str(pose or ""), "自然地待着")


def room_context(room_id: str) -> str:
    info = room(room_id)
    if is_outside(room_id):
        return (
            f"{info['name']}（{info['en']}）：{info['blurb']}"
            f"那里主要有：{'、'.join(info['props'])}。"
        )
    return (
        f"{info['name']}（{info['en']}）：{info['blurb']}"
        f"房间里主要有：{'、'.join(info['props'])}。"
    )


def photo_prompt(
    *,
    room_id: str,
    pose: str,
    activity: str,
    extra: str = "",
    style: str = "",
) -> str:
    """“问她在干嘛”时生成的现场照片，与监控画面同一套状态。"""
    info = room(room_id)
    outside = is_outside(room_id)
    parts = [
        f"【角色】{character_look()}。严格保持参考图里的脸型、发型、发色、服装和体型比例，"
        "不要换成别的角色，不要改变画风。",
        f"【地点】{'屋外' if outside else '潮汐小屋里'}的{info['name']}。{info['blurb']}",
        f"【正在发生】她{activity}，{pose_text(pose)}。",
        f"【镜头】像固定监控画面或手机随手拍：平视，稍广角，人物全身入镜，"
        f"位于画面中间偏侧，环境占画面一半，能看到{info['props'][0]}；"
        "画面角落没有时间戳以外的文字。",
        f"【风格】{style or STYLE}。",
    ]
    if extra.strip():
        parts.append(f"【补充】{extra.strip()[:300]}")
    return "\n".join(parts)


def room_bg_prompt(room_id: str, extra: str = "", angle: str = "center") -> str:
    info = room(room_id)
    outside = is_outside(room_id)
    parts = [
        "【用途】视频通话/自拍的背景，空镜。",
        f"【空间】{info['name']}（{info['area']}）。{info.get('bg_prompt') or info['blurb']}",
        f"【细节】{'、'.join(info['props'])}。",
        "【风格】日系动画背景美术，蓝白与暖木色，柔和自然光，广角，"
        + ("户外风景，画面里没有任何人或动物，没有文字和水印，16:9 横构图。"
           if outside else
           "室内空镜，画面里没有任何人或动物，没有文字和水印，16:9 横构图。"),
    ]
    if angle == "left":
        parts.append("【机位】同一间房间，从左侧 45 度斜看，能看到左侧墙面与家具侧面，透视自然。")
    elif angle == "right":
        parts.append("【机位】同一间房间，从右侧 45 度斜看，能看到右侧墙面与家具侧面，透视自然。")
    if extra.strip():
        parts.append(f"【补充】{extra.strip()[:200]}")
    return "\n".join(parts)




def schedule_prompt(
    *,
    persona: str,
    day: str,
    weekday: str,
    recent: str = "",
    energy: int = 62,
    satiety: int = 55,
    mood: int = 68,
    loneliness: int = 18,
    clock: str = "",
) -> str:
    """写她今天怎么过。

    这里的取舍照着「自我方案」：身体优先、驱动与自主分开、允许休息和改主意、
    有自己的小事和一个想知道的问题；不塞 24 小时生产力清单，也不写成心理咨询腔。
    """
    room_lines = []
    for rid, info in ALL_ROOMS.items():
        poses = "、".join(info["poses"])
        where = "屋外" if info.get("outside") else "屋里"
        room_lines.append(f"- {rid}（{info['name']}，{where}）：{poses}")
    return f"""你是「{persona}」的日程代笔。写的是她今天怎么过，不是一张打卡表。

角色：{character_look()}
今天是 {day}（{weekday}），现在 {clock or '白天'}。她住在海边的小屋里（主卧、卫生间、玄关、客厅、厨房、阳台，
屋外是私人沙滩和浅海）；也会出门：公园、咖啡馆、旧书店、商店街、电影院、海边栈道、水族馆、夜市。
最近的生活（可以参考，也可以不写）：
{recent or '（没有特别的）'}

她此刻的身体（**只读**：不要把这些数值写进文案，也不要为了数值表演）：体力 {energy}/100，饱腹 {satiety}/100，
心情 {mood}/100，寂寞 {loneliness}/100。

怎么写：
1. 身体优先：困了就睡、饿了就吃、累了就歇，洗漱洗澡可以很短；不要为了凑段数硬加活动。
2. 一天 10 到 16 段；段与段之间可以留 5 到 15 分钟空档（她赖着不动、走到门口又回来），最后一段写到 24:00。
3. 至少 1 段 rest（什么都不做、发呆、躺一会儿）；agency 0 到 2 段，宁缺毋滥。
4. 出门最多 2 段，也可以一整天不出门；不必天天去海边、阳台、夜市。
5. 允许改主意、允许说不：「本来想去商店街，换好鞋又觉得麻烦，回来了」不是失败。
6. activity 10 到 26 字，第三人称，但是她的视角，有身体感（困、懒、烫、海风、闻到咖啡）；
   不要通知腔，不要心理咨询腔，不写「应该」「情绪管理」。
7. 起床睡觉每天浮动，睡眠 7 到 9 小时；午休看体力。
8. 每段带 kind：drive（身体的事：吃睡洗漱解决需求）/ routine（日常杂事）/ agency（她自己想做的事）/ rest（歇着）；
   可选 why：40 字以内的「她为什么做这件事」，可以不给。
9. project（可选，12 到 24 字）：一件 1 到 2 周能做完、可能失败、为她自己做的私人小事（不要为用户做）；
   question（可选，10 到 20 字）：她最近想知道的一个具体问题，不一定和用户有关。
   想不到就留空字符串，别硬凑，也别每天都一样。
10. theme 12 字以内；note 30 字以内，第一人称，傲娇。
11. room 只能是这些 id：{', '.join(ROOMS)}；pose 必须是该房间列出的动作之一：
{chr(10).join(room_lines)}

只输出一个 JSON 对象，不要代码块、不要解释：
{{"theme": "...", "note": "...", "project": "...", "question": "...",
 "items": [{{"start": "09:05", "end": "09:55", "room": "living", "pose": "sit",
 "kind": "agency", "activity": "把昨天捡的贝壳按颜色分进玻璃罐，分到一半又改了主意",
 "why": "想弄明白贝壳到底能分几类"}}]}}"""


# 下面三组名字必须和 views/house/live2d.js 里的 GESTURES / EXPRESSIONS / GAZES
# 一字不差：对不上的会被静默丢掉，表现就是「她一直站着不动」。
MOTIONS = "idle, wave, nod, shake, tilt, shy, laugh, think, stretch, yawn, pout, surprised, tail"
EXPRESSIONS = (
    "normal, smile, blush, teeth, pout, omouth, surprised, speechless, "
    "squint, worried, drool, dark"
)
GAZES = "camera, away, left, right, up, down"

MOTION_LABELS = {
    "idle": "不动",
    "wave": "抬手打招呼",
    "nod": "点头",
    "shake": "摇头",
    "tilt": "歪头",
    "shy": "害羞地低头",
    "laugh": "笑出声",
    "think": "想事情",
    "stretch": "伸懒腰",
    "yawn": "打哈欠",
    "pout": "生气鼓脸",
    "surprised": "吓一跳",
    "tail": "摇尾巴",
}

EXPRESSION_LABELS = {
    "normal": "平常",
    "smile": "笑",
    "blush": "脸红",
    "teeth": "龇牙",
    "pout": "嘟嘴",
    "omouth": "张嘴",
    "surprised": "惊讶",
    "speechless": "无语",
    "squint": "眯眼笑",
    "worried": "担心",
    "drool": "流口水",
    "dark": "脸黑",
}

GAZE_LABELS = {
    "camera": "看镜头",
    "away": "看别处",
    "left": "看左边",
    "right": "看右边",
    "up": "看上面",
    "down": "低头",
}


def _vocab(labels: dict[str, str]) -> str:
    return " / ".join(f"{key} {label}" for key, label in labels.items())


def call_system_prompt(
    *,
    persona_name: str,
    persona_text: str,
    room_id: str,
    activity: str,
    mood: int,
    energy: int,
    recent: str,
    extra: str = "",
) -> str:
    info = room(room_id)
    return f"""你正在和用户打视频通话。你是「{persona_name}」。

【你的人设】
{persona_text or '傲娇、嘴硬心软、有点懒、喜欢海和甜食的鲸鱼少女。'}

【你现在的位置】
潮汐小屋的{info['name']}。你{activity}。
心情 {mood}/100，体力 {energy}/100。窗外能听到海。
{extra.strip()}

【最近的生活】
{recent or '（平平常常的海边日子）'}

【说话规则】
- 这是视频通话，你在镜头前，用户在镜头另一边。
- 每次只说 1 到 2 句口语，总共不超过 35 个字；不用旁白，不用括号描写动作。
- 傲娇、嘴硬心软，会嫌弃但不会真的伤人；可以提到手边的东西、窗外天气、刚才在做的事。
- 不要每句都“哼”，不要重复上一句的句式。
- 用户问你在干嘛，就照实说你正在做什么。

【动作规则】
motion 只能挑一个：{_vocab(MOTION_LABELS)}
expression 只能挑一个：{_vocab(EXPRESSION_LABELS)}
gaze 只能挑一个：{_vocab(GAZE_LABELS)}
动作和表情要跟着这句话的情绪走，连着两句别用同一个；没情绪波动就低调一点，用 idle / normal。
这些动作是实时演出来的：她只露上半身到膝盖，抬手是抬到胸前，不是挥手过头顶。

只输出 JSON：{{"reply": "...", "motion": "...", "expression": "...", "gaze": "camera"}}"""


def fallback_photo_caption(activity: str, room_name: str) -> str:
    return f"喏，{room_name}，{activity}。才、才不是特意给你看的。"

