"""心情与生活事件。

不依赖模型也能运转：事件先由本地规则产生，再由模型补一句符合人设的反应。
"""
from __future__ import annotations

import random
from typing import Any

# 情绪词库：按大类和正负向分组，UI 里显示具体词，底层用分值驱动
GROUPS: dict[str, dict[str, Any]] = {
    "快乐幸福": {
        "sign": 1,
        "words": "高兴 好受 开心 快活 快乐 庆幸 舒畅 舒服 舒坦 爽快 甜美 甜蜜 喜出望外 心花怒放 心旷神怡 愉悦 怡然 快意 宽畅 舒心 欢畅 欢喜 豁朗 可喜 狂喜".split(),
    },
    "自豪欣赏": {
        "sign": 1,
        "words": "自豪 敬仰 敬重 佩服 仰慕 尊敬 尊重 赞赏 赞美 赞叹 感动 可怜 可惜 惋惜 心疼 怀念 牵挂 想念".split(),
    },
    "平静安稳": {
        "sign": 1,
        "words": "安宁 安然 安详 安心 安慰 冷静 漠然 淡然 放心 镇定 镇静 轻松 塌实 踏实 坦然 心安理得 心静 心平气和 泰然 闲适 自在".split(),
    },
    "积极振奋": {
        "sign": 1,
        "words": "鼓舞 振奋 振作 昂扬 激昂 激奋 激越 亢奋 扬眉吐气 受宠若惊 欣慰".split(),
    },
    "愤怒生气": {
        "sign": -1,
        "words": "愤慨 愤怒 恼火 气愤 盛怒 震怒 愤激 恼怒 激愤 气恼 恼羞成怒".split(),
    },
    "悲伤难过": {
        "sign": -1,
        "words": "悲哀 悲伤 沉痛 伤感 伤心 痛苦 惨然 痛心 心酸 悲苦 悲酸 悲辛 哀伤 哀戚 哀痛 悲怆 惨苦 凄惨 伤神 酸楚 痛心疾首 哀怨 悲愤 悲郁 怅恨 愁苦 寂寞".split(),
    },
    "恐惧害怕": {
        "sign": -1,
        "words": "胆怯 胆战心惊 发憷 害怕 惊吓 恐怖 恐惧 受惊 心有余悸 诚惶诚恐 惶惶 惶惑 惊恐 惧怕 畏惧 心惊胆战 心惊肉跳".split(),
    },
    "厌恶反感": {
        "sign": -1,
        "words": "反感 可恨 可恶 厌恶 憎恨 别扭 不快 不爽 烦闷 难受 窝火 窝囊 心烦 厌烦 鄙视 鄙夷 侮蔑 厌弃".split(),
    },
    "焦虑忧愁": {
        "sign": -1,
        "words": "担心 担忧 发愁 犯愁 忧虑 忧郁 压抑 郁闷 焦虑 急躁 焦急 心急 心急火燎 心切 发慌 恐慌 心慌意乱 愁闷 穷愁 殷忧 沉郁 阴郁 忧烦 忧愤 忧惧 忧闷 怨愤".split(),
    },
    "自卑愧疚": {
        "sign": -1,
        "words": "无能感 惭愧 丢脸 丢人 丢丑 害羞 亏心 愧疚 腼腆 难堪 难看 怕羞 羞耻 羞辱 悔悟 忏悔 后悔 过意不去 内疚 抱屈 冤枉 自惭形秽 自馁 抱愧 愧恨 无地自容 羞人 羞涩 悔恨 失悔 追悔 自怨自艾 歉疚".split(),
    },
    "迷茫困惑": {
        "sign": -1,
        "words": "迷茫 为难 无所适从 迷惑 迷惘 彷徨 疑忌 疑虑 疑惧".split(),
    },
    "消极颓废": {
        "sign": -1,
        "words": "失意 懊丧 抱憾 惆怅 落魄 惘然 孤寂 哀思 怅惘 闷倦 颓废 颓靡 颓丧 颓唐 委靡".split(),
    },
}

BY_WORD: dict[str, str] = {}
for _group, _info in GROUPS.items():
    for _word in _info["words"]:
        BY_WORD[_word] = _group


def emotion_group(word: str) -> str:
    return BY_WORD.get(word, "平静安稳")


def is_positive(word: str) -> bool:
    group = BY_WORD.get(word)
    return bool(group and GROUPS[group]["sign"] > 0)


def pick_emotion(mood: int, loneliness: int, rng: random.Random) -> str:
    """按心情分值挑一个具体情绪词。"""
    if loneliness >= 78:
        return rng.choice(["寂寞", "孤寂", "怅惘", "想念", "失落"])
    if mood >= 86:
        pool = ["狂喜", "心花怒放", "喜出望外", "欢畅", "甜蜜"]
    elif mood >= 72:
        pool = ["开心", "舒畅", "愉悦", "安心", "惬意"] if False else ["开心", "舒畅", "愉悦", "安心", "闲适", "欣慰"]
    elif mood >= 58:
        pool = ["平静", "安然", "自在", "淡然", "轻松"]
    elif mood >= 44:
        pool = ["闷倦", "迷惑", "怅惘", "别扭", "发愁"]
    elif mood >= 30:
        pool = ["郁闷", "烦闷", "焦虑", "惆怅", "委屈"]
    elif mood >= 18:
        pool = ["难过", "心酸", "失落", "烦躁", "委屈"]
    else:
        pool = ["伤心", "痛苦", "委屈", "绝望", "麻木"]
    return rng.choice(pool)


# 事件池：(文本, 心情变化, 类别)
EVENTS: dict[str, list[tuple[str, int]]] = {
    "beach": [
        ("捡到一颗像月牙的贝壳，偷偷收进口袋", 6),
        ("一只小螃蟹横着从脚边跑过去，蹲下来看了半天", 4),
        ("海风把刚买的可丽饼吹掉了，愣在原地", -7),
        ("被一个浪打湿了裙摆，凉得直跺脚", -4),
        ("看到远处有人在放风筝，尾巴跟着晃", 5),
    ],
    "shallows": [
        ("有小鱼蹭过脚踝，痒得笑出声", 5),
        ("踩到滑溜溜的海藻，差点摔进水里", -5),
        ("在水里漂着看云，差点睡着", 3),
        ("脚趾被小螃蟹夹了一下，气鼓鼓", -4),
    ],
    "balcony": [
        ("看到一整片粉色晚霞，赶紧拿手机拍下来", 7),
        ("晾着的裙子被风吹到楼下，跑下去捡", -5),
        ("被蚊子咬了个包，挠得心烦", -4),
        ("楼下的猫抬头看她，她学猫叫了一声", 3),
    ],
    "cafe": [
        ("店员多送了一块小饼干，心情一下变好", 6),
        ("咖啡洒在白裙子上，擦了半天还是有印子", -7),
        ("窗边的位置空出来了，抱着杯子坐了一下午", 4),
        ("隔壁桌的小孩一直盯着她看，有点不自在", -3),
    ],
    "park": [
        ("沿着草坡散步，顺手揪了一根狗尾巴草", 3),
        ("看到一只胖鸽子抢薯条，笑到扶膝", 5),
        ("被洒水器淋了一身，头发塌了", -6),
        ("长椅上捡到一本别人落下的书，交给了管理员", 4),
    ],
    "bookstore": [
        ("翻到一本绝版画册，蹲在角落看了很久", 6),
        ("想买的书最后一本被拿走了", -4),
        ("老板送了一张旧书签", 4),
    ],
    "arcade": [
        ("抓到一只超丑的鲸鱼玩偶，越看越喜欢", 6),
        ("夹娃娃连输三次，气到想拍机器", -6),
        ("音游打出了新纪录", 5),
    ],
    "cinema": [
        ("电影结尾看哭了，出来还在吸鼻子", -2),
        ("旁边的人一直踢椅背，忍了整场", -6),
        ("买到最后一桶焦糖爆米花", 5),
    ],
    "aquarium": [
        ("隔着玻璃和一条大鲸鱼对视，尾巴都忘了摆", 7),
        ("水母馆的灯很暗，差点走散", -3),
        ("摸到了海星，凉凉的", 5),
    ],
    "pier": [
        ("栈道尽头有人钓鱼，站着看了很久", 4),
        ("鞋底卡进木板缝里，拔了半天", -4),
        ("海风把头发吹得乱七八糟", -2),
    ],
    "nightmarket": [
        ("买到一串烤鱿鱼，边走边吃", 6),
        ("被摊主多找了零钱，纠结要不要还", 2),
        ("人太多被踩了一脚，白鞋变黑鞋", -6),
    ],
    "kitchen": [
        ("煎蛋完美成型，偷偷得意了一下", 5),
        ("切洋葱辣到眼睛，眼泪止不住", -4),
        ("汤炖得刚刚好，尝了一口很满足", 5),
        ("打翻了一袋面粉，厨房像下雪", -5),
    ],
    "bedroom": [
        ("晒过的被子有太阳味，埋进去深吸一口", 5),
        ("手机砸到脸，疼得直哼哼", -5),
        ("翻到以前的照片，看了很久", 2),
        ("睡衣扣子崩了一颗，愣住", -3),
    ],
    "bathroom": [
        ("泡澡泡到手指发皱，舒服得不想起来", 6),
        ("水温忽冷忽热，洗到一半想骂人", -5),
        ("镜子里的自己头发翘起来，笑了", 3),
    ],
    "living": [
        ("找到一部超对胃口的番，一口气看了三集", 6),
        ("遥控器又找不到，翻遍沙发缝", -4),
        ("抱着靠垫在沙发上睡着，醒来脖子疼", -3),
        ("听到楼下的猫叫，趴窗台看了半天", 3),
    ],
    "entry": [
        ("发现鞋柜上落了一层灰，顺手擦了", 2),
        ("出门前找不到另一只袜子，迟到了", -5),
    ],
}

HOME_ROOMS = {"kitchen", "bedroom", "bathroom", "living", "entry", "balcony"}


def roll_event(room_id: str, pose: str, rng: random.Random) -> tuple[str, int] | None:
    """抽一条生活事件；没抽到返回 None。"""
    pool = EVENTS.get(room_id)
    if not pool:
        pool = EVENTS["living"] if room_id in HOME_ROOMS else EVENTS["beach"]
    if rng.random() < 0.35:
        return None
    return rng.choice(pool)


def apply_event(state: Any, text: str, delta: int, rng: random.Random) -> None:
    state.add_event("good" if delta > 0 else "bad", text, delta)
    state.emotion = pick_emotion(state.mood, state.loneliness, rng)


def mood_face(mood: int, emotion: str) -> str:
    if emotion in {"寂寞", "孤寂", "想念", "失落", "怅惘"}:
        return "🥺"
    if mood >= 82:
        return "😊"
    if mood >= 64:
        return "🙂"
    if mood >= 48:
        return "😐"
    if mood >= 30:
        return "😔"
    return "😢"
