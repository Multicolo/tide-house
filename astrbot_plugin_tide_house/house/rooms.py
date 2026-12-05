"""潮汐小屋：房间、镜头、户型与场景定义。"""

from __future__ import annotations

from typing import Any

# 户型图画布尺寸（前端 SVG 直接使用同一套坐标）
PLAN_W = 760
PLAN_H = 430

ROOMS: dict[str, dict[str, Any]] = {
    "bedroom": {
        "name": "她的房间",
        "en": "MASTER BEDROOM",
        "cam": "CAM 01",
        "area": "屋子西侧",
        "scene": "bedroom",
        "icon": "bed",
        "plan": "30,64 150,64 150,168 30,168",
        "label": (90, 116),
        "wall": "#3b3350",
        "floor": "#6b4f42",
        "accent": "#ffc98a",
        "blurb": "朝海的窗，床单被海风吹得鼓起来，枕头边常年压着没看完的书。",
        "bg_prompt": (
            "日系动画风格的卧室空镜，浅蓝与暖木色，靠海的大窗户洒进晨光，"
            "白色床铺、木质床头柜、鲸鱼玩偶、贝壳风铃，整洁温暖，无人，广角室内摄影"
        ),
        "props": ["床", "窗", "鲸鱼玩偶", "书"],
        "poses": ["sleep", "lie", "sit", "stretch", "read", "phone"],
        "activities": {
            "sleep": "在被子里睡得四仰八叉",
            "lie": "趴在床上晃脚丫",
            "sit": "坐在床沿发呆",
            "stretch": "伸了个很长的懒腰",
            "read": "窝在床头看绘本",
            "phone": "躺在床上刷手机",
        },
    },
    "bathroom": {
        "name": "卫生间",
        "en": "BATHROOM",
        "cam": "CAM 02",
        "area": "屋子北侧",
        "scene": "bathroom",
        "icon": "bath",
        "plan": "150,64 226,64 226,168 150,168",
        "label": (188, 112),
        "wall": "#2c4a52",
        "floor": "#7a8f92",
        "accent": "#9be7e1",
        "blurb": "有浴缸和一整排小黄鸭，镜子上永远留着水汽写的字。",
        "bg_prompt": (
            "日系动画风格的浴室空镜，浅青色瓷砖，白色浴缸、木凳、小黄鸭、"
            "贝壳置物架，雾气与柔光，干净通透，无人，广角室内摄影"
        ),
        "props": ["浴缸", "小黄鸭", "镜子"],
        "poses": ["bath", "brush", "mirror", "hum"],
        "activities": {
            "bath": "泡在浴缸里唱歌",
            "brush": "认真刷牙（大概）",
            "mirror": "对着镜子练习傲娇表情",
            "hum": "一边洗手一边哼歌",
        },
    },
    "entry": {
        "name": "走廊",
        "en": "ENTRANCE",
        "cam": "CAM 03",
        "area": "屋子北侧",
        "scene": "entry",
        "icon": "door",
        "plan": "226,64 330,64 330,168 226,168",
        "label": (278, 112),
        "wall": "#4a3b3b",
        "floor": "#8a6a4f",
        "accent": "#ffd9a0",
        "blurb": "门口挂着写有「花影落闲庭」的小木牌，鞋柜上堆着捡回来的贝壳。",
        "bg_prompt": (
            "日系动画风格的玄关空镜，深木色门、白色鞋柜、贝壳与小木牌、"
            "草编地垫、墙上挂钩与帆布包，暖黄壁灯，无人，广角室内摄影"
        ),
        "props": ["木牌", "鞋柜", "帆布包"],
        "poses": ["stand", "change_shoes", "arrive", "leave"],
        "activities": {
            "stand": "站在门口找钥匙",
            "change_shoes": "蹲着换鞋",
            "arrive": "刚从海边回来，鞋里都是沙",
            "leave": "正准备出门去海边",
        },
    },
    "living": {
        "name": "客厅",
        "en": "LIVING ROOM",
        "cam": "CAM 04",
        "area": "屋子南侧",
        "scene": "living",
        "icon": "sofa",
        "plan": "30,168 212,168 212,334 30,334",
        "label": (120, 252),
        "wall": "#39424f",
        "floor": "#7a5a44",
        "accent": "#ffbe73",
        "blurb": "落地窗外就是海。沙发很软，地毯很厚，电视基本只用来放海浪声。",
        "bg_prompt": (
            "日系动画风格的客厅空镜，面向大海的落地窗、米色布艺沙发、"
            "木地板、厚地毯、矮茶几上有柠檬水与贝壳，夕阳暖光，无人，广角室内摄影"
        ),
        "props": ["沙发", "落地窗", "茶几"],
        "poses": ["sit", "curl", "stand", "dance", "stretch", "nap"],
        "activities": {
            "sit": "窝在沙发上刷手机",
            "curl": "抱着抱枕在沙发上发呆",
            "stand": "站在窗边看海",
            "dance": "跟着音乐乱晃",
            "stretch": "在地毯上拉伸",
            "nap": "在沙发上睡着了",
        },
    },
    "kitchen": {
        "name": "厨房",
        "en": "KITCHEN",
        "cam": "CAM 05",
        "area": "屋子东南侧",
        "scene": "kitchen",
        "icon": "pan",
        "plan": "212,168 330,168 330,334 212,334",
        "label": (272, 252),
        "wall": "#33463f",
        "floor": "#8a7a5f",
        "accent": "#ffe29a",
        "blurb": "灶台上永远有一锅汤。她嘴上说随便煮煮，其实会尝三次咸淡。",
        "bg_prompt": (
            "日系动画风格的厨房空镜，浅绿橱柜、木质台面、灶上一锅热汤、"
            "挂着的锅铲与干花、窗外海景，午后暖光，无人，广角室内摄影"
        ),
        "props": ["灶台", "汤锅", "冰箱"],
        "poses": ["cook", "taste", "wash", "open_fridge"],
        "activities": {
            "cook": "踮着脚在灶台前煮汤",
            "taste": "偷尝汤的咸淡",
            "wash": "在水池边洗碗",
            "open_fridge": "开着冰箱门找吃的",
        },
    },
    "balcony": {
        "name": "阳台",
        "en": "BALCONY",
        "cam": "CAM 06",
        "area": "屋子南面",
        "scene": "balcony",
        "icon": "sun",
        "plan": "30,334 212,334 212,392 30,392",
        "label": (120, 366),
        "wall": "#4d5566",
        "floor": "#8f7f6a",
        "accent": "#ffcf8a",
        "blurb": "木地板被晒得暖暖的，栏杆上晾着泳衣，退潮时能直接下到沙滩。",
        "bg_prompt": (
            "日系动画风格的海边阳台空镜，木地板、白色栏杆、晾着的泳衣与浴巾、"
            "小圆桌和柠檬水、远处大海与天空，明亮通透，无人，广角摄影"
        ),
        "props": ["躺椅", "栏杆", "柠檬水"],
        "poses": ["sit", "lean", "stretch", "watch", "dry_hair"],
        "activities": {
            "sit": "坐在阳台晒太阳",
            "lean": "趴在栏杆上看海",
            "stretch": "迎着海风伸懒腰",
            "watch": "托着腮看日落",
            "dry_hair": "擦着刚洗过的头发",
        },
    },
    "beach": {
        "name": "沙滩",
        "en": "BEACH",
        "cam": "CAM 07",
        "area": "屋外沙滩",
        "scene": "beach",
        "icon": "umbrella",
        "plan": "350,150 612,150 690,398 350,398",
        "label": (470, 250),
        "wall": "#2f6f8f",
        "floor": "#e8cfa4",
        "accent": "#ffd98a",
        "blurb": "她的私人沙滩。沙子很细，浪很轻，贝壳捡了满满一玻璃罐。",
        "bg_prompt": (
            "日系动画风格的海边沙滩空镜，细白沙滩、浅蓝海水、遮阳伞与沙滩椅、"
            "贝壳与脚印、远处海平线与积云，午后阳光，无人，广角风景摄影"
        ),
        "props": ["遮阳伞", "贝壳", "浪"],
        "poses": ["walk", "run", "build", "collect", "sit"],
        "activities": {
            "walk": "沿海边慢慢走，浪打到脚踝",
            "run": "追着浪花跑",
            "build": "蹲在沙地上堆城堡",
            "collect": "低头捡贝壳",
            "sit": "坐在沙滩上看海",
        },
    },
    "shallows": {
        "name": "浅海",
        "en": "SHALLOWS",
        "cam": "CAM 08",
        "area": "屋外浅滩",
        "scene": "shallows",
        "icon": "wave",
        "plan": "618,210 744,210 744,398 618,398",
        "label": (676, 300),
        "wall": "#1f6f86",
        "floor": "#3fa3b8",
        "accent": "#a8f0ff",
        "blurb": "水只到腰，能看见脚背和小鱼。她在这里会不自觉露出尾巴。",
        "bg_prompt": (
            "日系动画风格的浅海空镜，清澈见底的蓝绿色海水、白沙海底、"
            "阳光光斑、远处海面与小船，夏日清透，无人，水下与水面交界视角"
        ),
        "props": ["水光", "小鱼", "浮标"],
        "poses": ["swim", "float", "splash", "dive", "tail"],
        "activities": {
            "swim": "在浅海里游来游去",
            "float": "仰面漂在水上",
            "splash": "拍水玩",
            "dive": "潜下去看小鱼",
            "tail": "尾巴没藏住，在水面拍了一下",
        },
    },
}

ROOM_ORDER = list(ROOMS)

# 屋子外面能去玩的地方。日程可以把她排到这些地方；
# 外出时家里监控拍不到，通话/自拍的背景由千问按地点和活动生成。
OUTSIDE: dict[str, dict[str, Any]] = {
    "park": {
        "name": "海风公园",
        "en": "SEASIDE PARK",
        "outside": True,
        "icon": "tree",
        "area": "屋外 · 沿海步道",
        "blurb": "长满草的小坡，几张旧长椅，风里全是咸咸的海味和割草的味道。",
        "bg_prompt": (
            "日系动画风格的海边公园，缓坡草地、旧木长椅、白色遮阳伞、"
            "棕榈树与绣球花，远处是蓝色大海和防波堤，午后阳光，无人，广角风景"
        ),
        "props": ["长椅", "草地", "海风"],
        "poses": ["walk", "sit", "run", "watch", "stretch", "hop"],
        "activities": {
            "walk": "沿着草坡慢慢散步",
            "sit": "坐在长椅上晃腿",
            "run": "追着一只海鸥跑",
            "watch": "托着腮看远处的人放风筝",
            "stretch": "在草地上伸了个大懒腰",
            "hop": "踩着石板一格一格跳",
        },
    },
    "cafe": {
        "name": "海边咖啡馆",
        "en": "SEASIDE CAFE",
        "outside": True,
        "icon": "cup",
        "area": "屋外 · 街角",
        "blurb": "木窗正对海，热可可上永远挤着过多的奶油，店里放着轻轻的爵士。",
        "bg_prompt": (
            "日系动画风格的海边小咖啡馆内景，木质吧台、黄铜吊灯、"
            "靠窗的小圆桌与藤椅，窗外是海，暖色灯光与午后阳光，无人，广角室内摄影"
        ),
        "props": ["热可可", "木窗", "唱片机"],
        "poses": ["sit", "read", "phone", "taste", "watch"],
        "activities": {
            "sit": "捧着热可可小口小口喝",
            "read": "在窗边看借来的绘本",
            "phone": "低头给谁发消息又删掉",
            "taste": "偷吃奶油，嘴角沾了一点",
            "watch": "看窗外的人来人往",
        },
    },
    "bookstore": {
        "name": "旧书店",
        "en": "OLD BOOKSHOP",
        "outside": True,
        "icon": "book",
        "area": "屋外 · 小巷",
        "blurb": "从地板堆到天花板的老书，猫在书堆上睡觉，空气里有纸和木头的味道。",
        "bg_prompt": (
            "日系动画风格的旧书店内景，高到天花板的木书架、成堆的旧书、"
            "梯子、暖黄台灯、窗边一只睡觉的猫，安静温暖，无人，广角室内摄影"
        ),
        "props": ["旧书", "木梯", "猫"],
        "poses": ["read", "sit", "stand", "stretch"],
        "activities": {
            "read": "蹲在书架前翻一本旧画册",
            "sit": "坐在书堆边看得入神",
            "stand": "踮脚够最上层的书",
            "stretch": "伸懒腰时差点碰倒一摞书",
        },
    },
    "arcade": {
        "name": "商店街",
        "en": "SHOPPING STREET",
        "outside": True,
        "icon": "shop",
        "area": "屋外 · 商店街",
        "blurb": "挂着彩色旗子的老商店街，有扭蛋、章鱼烧和会唱歌的喇叭。",
        "bg_prompt": (
            "日系动画风格的日本海边小镇商店街，彩色遮阳棚与旗子、"
            "扭蛋机、章鱼烧摊、旧招牌，傍晚暖色灯光，无人，广角街景"
        ),
        "props": ["扭蛋机", "章鱼烧", "旗子"],
        "poses": ["walk", "hop", "phone", "taste", "run"],
        "activities": {
            "walk": "背着手一家一家逛",
            "hop": "在扭蛋机前纠结要哪个",
            "phone": "举着章鱼烧吹气",
            "taste": "被烫到又舍不得吐",
            "run": "追着会唱歌的喇叭跑",
        },
    },
    "cinema": {
        "name": "电影院",
        "en": "CINEMA",
        "outside": True,
        "icon": "film",
        "area": "屋外 · 商场三层",
        "blurb": "老式红丝绒座椅，散场时灯一盏盏亮起来，爆米花桶比她的头还大。",
        "bg_prompt": (
            "日系动画风格的复古电影院放映厅，红色丝绒座椅、银幕微光、"
            "走道壁灯，空无一人，氛围安静，广角室内摄影"
        ),
        "props": ["红座椅", "银幕", "爆米花"],
        "poses": ["sit", "curl", "watch", "sleep"],
        "activities": {
            "sit": "抱着爆米花看得目不转睛",
            "curl": "被吓到缩进座椅里",
            "watch": "盯着银幕，尾巴忘了收",
            "sleep": "看到一半靠着自己睡着了",
        },
    },
    "pier": {
        "name": "海边栈道",
        "en": "SEA PIER",
        "outside": True,
        "icon": "pier",
        "area": "屋外 · 木栈道",
        "blurb": "一直伸到海里的木栈道，尽头有盏旧灯，傍晚会有人在钓鱼。",
        "bg_prompt": (
            "日系动画风格的海边木栈道，木栏杆、旧路灯、尽头是海与晚霞、"
            "远处钓鱼的人影很小，海面反光，无人，广角风景"
        ),
        "props": ["木栏杆", "旧灯", "晚霞"],
        "poses": ["walk", "lean", "watch", "sit", "tail"],
        "activities": {
            "walk": "沿着栈道走到尽头",
            "lean": "趴在栏杆上看海",
            "watch": "看钓鱼的人收线",
            "sit": "坐在栈道边晃脚",
            "tail": "尾巴垂到水面上，被路过的小鱼啄了一下",
        },
    },
    "aquarium": {
        "name": "水族馆",
        "en": "AQUARIUM",
        "outside": True,
        "icon": "fish",
        "area": "屋外 · 海湾另一头",
        "blurb": "蓝色的隧道，鱼群从头顶游过，她会盯着看很久，然后小声说“也就那样”。",
        "bg_prompt": (
            "日系动画风格的水族馆海底隧道，弧形玻璃、蓝色水光、"
            "成群的小鱼与鳐鱼、地面反光，梦幻安静，无人，广角室内摄影"
        ),
        "props": ["海底隧道", "鱼群", "水光"],
        "poses": ["walk", "stand", "watch", "tail", "phone"],
        "activities": {
            "walk": "在海底隧道里慢慢走",
            "stand": "贴着玻璃看鱼",
            "watch": "仰头看鳐鱼游过头顶",
            "tail": "尾巴不自觉跟着鱼群摆",
            "phone": "偷偷拍一张鱼发给人",
        },
    },
    "nightmarket": {
        "name": "夜市",
        "en": "NIGHT MARKET",
        "outside": True,
        "icon": "lantern",
        "area": "屋外 · 码头广场",
        "blurb": "一串串灯笼，烤鱿鱼的烟，捞金鱼的摊子，海风把音乐吹得忽远忽近。",
        "bg_prompt": (
            "日系动画风格的海边夜市，红灯笼串、摊位暖光、捞金鱼的水盆、"
            "远处摩天轮与海，夜色热闹，无人，广角街景"
        ),
        "props": ["灯笼", "烤鱿鱼", "金鱼摊"],
        "poses": ["walk", "hop", "taste", "laugh", "watch"],
        "activities": {
            "walk": "在灯笼底下慢慢逛",
            "hop": "蹲在摊子前捞金鱼",
            "taste": "边走边吃烤鱿鱼",
            "laugh": "被摊主的笑话逗笑",
            "watch": "抬头看远处的摩天轮",
        },
    },
}

OUTSIDE_ORDER = list(OUTSIDE)
ALL_ROOMS: dict[str, dict[str, Any]] = {**ROOMS, **OUTSIDE}


def room(room_id: str | None) -> dict[str, Any]:
    return ALL_ROOMS.get(str(room_id or "").strip()) or ROOMS["living"]


def room_id_or(room_id: str | None, fallback: str = "living") -> str:
    key = str(room_id or "").strip()
    return key if key in ALL_ROOMS else fallback


def is_outside(room_id: str | None) -> bool:
    return str(room_id or "").strip() in OUTSIDE


def public_places() -> list[dict[str, Any]]:
    """给前端用的外出地点（不含提示词）。"""
    out: list[dict[str, Any]] = []
    for pid in OUTSIDE_ORDER:
        item = OUTSIDE[pid]
        out.append(
            {
                "id": pid,
                "name": item["name"],
                "en": item["en"],
                "icon": item["icon"],
                "area": item["area"],
                "blurb": item["blurb"],
                "props": list(item["props"]),
                "poses": list(item["poses"]),
                "activities": dict(item["activities"]),
                "outside": True,
            }
        )
    return out


def public_rooms() -> list[dict[str, Any]]:
    """给前端用的房间元数据（不含提示词）。"""
    out: list[dict[str, Any]] = []
    for rid in ROOM_ORDER:
        item = ROOMS[rid]
        out.append(
            {
                "id": rid,
                "name": item["name"],
                "en": item["en"],
                "cam": item["cam"],
                "area": item["area"],
                "scene": item["scene"],
                "icon": item["icon"],
                "plan": item["plan"],
                "label": list(item["label"]),
                "wall": item["wall"],
                "floor": item["floor"],
                "accent": item["accent"],
                "blurb": item["blurb"],
                "props": list(item["props"]),
                "poses": list(item["poses"]),
                "activities": dict(item["activities"]),
            }
        )
    return out


def default_project() -> str:
    """兜底日的「给自己的小事」：为她自己、能失败、一两周做得完。"""
    return "把捡回来的贝壳按颜色分进三个玻璃罐"


def default_question() -> str:
    """兜底日的「最近想弄明白的事」。"""
    return "为什么汤总是不够鲜"


def default_schedule() -> list[dict[str, Any]]:
    """没有 LLM 时的兜底日程：不是旅游行程，是她自己的一天。

    - 10 到 16 段，段与段之间留 5–15 分钟空档；
    - 至少一段 rest，一段 agency（分贝壳），一段「换好鞋又不想出门」；
    - kind 分开记：drive 身体 / routine 日常 / agency 自己的事 / rest 歇会儿；
    - 24:00 收尾，房间和姿势都在这张表里合法。
    """
    return [
        {"start": "00:00", "end": "07:20", "room": "bedroom", "pose": "sleep", "kind": "rest",
         "activity": "睡到自然醒，被子蹬到脚底也不能怪谁"},
        {"start": "07:20", "end": "07:55", "room": "bedroom", "pose": "phone", "kind": "rest",
         "activity": "赖床刷手机，看见一条海獭视频笑了一下"},
        {"start": "08:05", "end": "08:25", "room": "bathroom", "pose": "brush", "kind": "drive",
         "activity": "刷牙洗脸，头发随便扎一下就完事", "why": "困，不想折腾"},
        {"start": "08:40", "end": "09:20", "room": "kitchen", "pose": "cook", "kind": "drive",
         "activity": "煎蛋煎糊了，还是铲起来吃掉"},
        {"start": "09:35", "end": "10:40", "room": "living", "pose": "sit", "kind": "agency",
         "activity": "把昨天捡的贝壳按颜色分进玻璃罐，分到一半又改了主意",
         "why": "想弄明白贝壳到底能分几类"},
        {"start": "10:40", "end": "11:10", "room": "balcony", "pose": "watch", "kind": "rest",
         "activity": "趴在栏杆上看海，什么都没想"},
        {"start": "11:25", "end": "12:10", "room": "kitchen", "pose": "cook", "kind": "drive",
         "activity": "煮了碗面，汤淡了，蹲在灶台边想为什么"},
        {"start": "12:10", "end": "12:55", "room": "living", "pose": "curl", "kind": "rest",
         "activity": "抱着抱枕在沙发上眯了一会儿"},
        {"start": "13:05", "end": "13:50", "room": "entry", "pose": "change_shoes", "kind": "routine",
         "activity": "本来想去商店街，换好鞋又觉得麻烦，回来了"},
        {"start": "14:00", "end": "15:10", "room": "bedroom", "pose": "read", "kind": "routine",
         "activity": "趴在床上看绘本，看到一半睡着了"},
        {"start": "15:25", "end": "16:45", "room": "living", "pose": "sit", "kind": "agency",
         "activity": "把贝壳罐搬到窗台，换个方向看颜色"},
        {"start": "17:00", "end": "18:20", "room": "kitchen", "pose": "cook", "kind": "drive",
         "activity": "做晚饭，汤这次多放了半勺虾皮"},
        {"start": "18:20", "end": "19:20", "room": "living", "pose": "sit", "kind": "drive",
         "activity": "端着碗边吃边看窗外，海面暗下来了"},
        {"start": "19:35", "end": "20:40", "room": "bathroom", "pose": "bath", "kind": "drive",
         "activity": "泡澡泡到水凉，唱歌还跑调"},
        {"start": "20:55", "end": "22:10", "room": "bedroom", "pose": "read", "kind": "routine",
         "activity": "在床上翻绘本，翻两页就困了"},
        {"start": "22:10", "end": "24:00", "room": "bedroom", "pose": "sleep", "kind": "rest",
         "activity": "睡着，尾巴还搭在被子外面"},
    ]
