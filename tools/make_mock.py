"""生成一个假的 /house/state，用来在本地无头浏览器里验证页面。

真正的运行时依赖 AstrBot，本地起不来；这个脚本直接复用 house/state.py 和 house/rooms.py
里的纯 Python 逻辑，拼出和插件 _public() 同形状的 payload。
"""

from __future__ import annotations

import json
import os
import sys
from datetime import datetime
from pathlib import Path
from zoneinfo import ZoneInfo

PLUGIN = Path(r"E:\deepseek work\haibian-v8\astrbot_plugin_tide_house")
HOUSE = PLUGIN / "views" / "house"
SMOKE = HOUSE / "api" / "v1" / "plugins" / "test"

sys.path.insert(0, str(PLUGIN.parent))

from astrbot_plugin_tide_house.house.rooms import OUTSIDE_ORDER, PLAN_H, PLAN_W, public_places, public_rooms  # noqa: E402
from astrbot_plugin_tide_house.house.state import HouseState, default_schedule, normalize_schedule  # noqa: E402
from astrbot_plugin_tide_house.house.rooms import default_project, default_question  # noqa: E402

TZ = ZoneInfo("Asia/Shanghai")

state = HouseState()
state.form = "chibi"
state.room = "living"
state.pose = "sit"
state.activity = "窝在沙发上发呆，尾巴一下一下拍着坐垫"
state.mood = 78
state.energy = 63
state.satiety = 55
state.day = datetime.now(TZ).strftime("%Y-%m-%d")
state.theme = "和海风一起发呆"
state.note = ""
state.project = default_project()
state.question = default_question()
state.schedule = [dict(item) for item in default_schedule()]
for idx, item in enumerate(state.schedule):
    # 兜底日程本来就带 kind；这里顺手过一遍「身体校正」之外的归一
    item.setdefault("kind", "routine")
state.schedule_source = "auto"
state.emotion = "开心"

# FISH_STATE=<线上 state.json>：用线上真实那一天渲染冒烟页（1:1 验收用）
_real = os.environ.get("FISH_STATE", "").strip()
if _real and Path(_real).is_file():
    _raw = json.loads(Path(_real).read_text(encoding="utf-8"))
    state.day = _raw.get("day") or state.day
    state.theme = _raw.get("theme") or state.theme
    state.note = _raw.get("note") or ""
    state.project = _raw.get("project") or ""
    state.question = _raw.get("question") or ""
    state.energy = _raw.get("energy", state.energy)
    state.satiety = _raw.get("satiety", state.satiety)
    state.mood = _raw.get("mood", state.mood)
    _sched = normalize_schedule(_raw.get("schedule"))
    if _sched:
        state.schedule = _sched
    state.schedule_source = _raw.get("schedule_source") or "llm"
    print(f"用线上日程渲染：{len(state.schedule)} 段 · project={state.project!r}")

now = datetime.now(TZ)
public = state.public_state(now)

minute = now.hour * 60 + now.minute
mark = []
for item in state.schedule:
    def mins(value: str) -> int:
        try:
            h, m = str(value).split(":")
            return int(h) * 60 + int(m)
        except Exception:
            return 0
    start, end = mins(item.get("start")), mins(item.get("end"))
    cursor = "past" if end <= minute else ("now" if start <= minute < end else "future")
    mark.append({**item, "status": cursor})

payload = {
    "ok": True,
    "state": public,
    "schedule": mark,
    "rooms": public_rooms(),
    "room_order": [r["id"] for r in public_rooms()],
    "places": public_places(),
    "place_order": OUTSIDE_ORDER,
    "slots": [],
    "plan": {"w": PLAN_W, "h": PLAN_H},
    "media": {"rooms": {}, "photo": None},
    "providers": {"count": 1, "names": ["mock"], "errors": []},
    "capabilities": {
        "auto_schedule": True,
        "auto_background": False,
        "image": True,
        "llm": True,
        "photo_size": "1024*1024",
        "version": "1.1.0",
        "build": "mock",
        "live2d": True,
    },
    "settings": {
        "auto_schedule": True,
        "voice_enabled": True,
        "voice_pitch": 1.35,
        "voice_rate": 1.08,
        "call_mouse_follow": True,
        "call_voice_wait": 45,
        "call_voice_fallback": "browser",
    },
    "journal": [{"at": now.timestamp(), "text": "她把阳台的门推开了一条缝"}],
    "photo": None,
}

SMOKE.mkdir(parents=True, exist_ok=True)
(SMOKE / "state.json").write_text(json.dumps(payload, ensure_ascii=False), encoding="utf-8")

# 从真 index.html 派生出冒烟页：只改相对路径 + 注入假接口
html = (HOUSE / "index.html").read_text(encoding="utf-8")
html = html.replace('href="./', 'href="../../../../').replace('src="./', 'src="../../../../')

mock_script = """<script>
(function () {
  window.__ERRORS__ = [];
  window.addEventListener('error', function (e) { window.__ERRORS__.push(String(e.message || e)); });
  window.addEventListener('unhandledrejection', function (e) {
    window.__ERRORS__.push('reject: ' + String((e.reason && e.reason.message) || e.reason));
  });
  var STATE = window.__MOCK_STATE__ = %s;
  var Q = new URLSearchParams(location.search);
  // 截图用：?mroom=bedroom&mpose=sleep&mact=...&mclock=23:40
  if (Q.get('mroom')) {
    var rid = Q.get('mroom');
    STATE.state.room = rid;
    STATE.state.outside = !STATE.rooms.some(function (r) { return r.id === rid; });
    var hit = STATE.rooms.concat(STATE.places || []).filter(function (r) { return r.id === rid; })[0];
    STATE.state.room_name = hit ? hit.name : rid;
    STATE.state.place_name = STATE.state.outside ? (hit ? hit.name : rid) : '';
  }
  if (Q.get('mpose')) STATE.state.pose = Q.get('mpose');
  if (Q.get('mact')) STATE.state.activity = Q.get('mact');
  // 她自己的小事 / 想知道的事：mproj= 空串就能验证「没有就不显示」
  if (Q.get('mproj') !== null) STATE.state.project = Q.get('mproj');
  if (Q.get('mques') !== null) STATE.state.question = Q.get('mques');
  if (Q.get('mclock')) STATE.state.clock = Q.get('mclock');
  if (Q.get('t')) STATE.state.clock = Q.get('t');
  // 截图时把日程的 past/now/future 也按 t 重算，免得高亮行和左上角时钟不是同一时刻
  if (Q.get('t') && /^\\d{1,2}:\\d{2}$/.test(Q.get('t')) && STATE.schedule) {
    var mk = function (v) { var a = String(v || '0:0').split(':'); return (Number(a[0]) || 0) * 60 + (Number(a[1]) || 0); };
    var t0 = mk(Q.get('t'));
    STATE.schedule.forEach(function (it) {
      var s = mk(it.start), e = mk(it.end);
      it.status = e <= t0 ? 'past' : (s <= t0 && t0 < e ? 'now' : 'future');
    });
  }
  if (Q.get('mmood')) STATE.state.mood = Number(Q.get('mmood'));
  if (Q.get('fb')) STATE.settings.call_voice_fallback = Q.get('fb');
  if (Q.get('menergy')) STATE.state.energy = Number(Q.get('menergy'));
  var real = window.fetch ? window.fetch.bind(window) : null;
  var json = function (obj) {
    return new Response(JSON.stringify(obj), { status: 200, headers: { 'Content-Type': 'application/json' } });
  };
  window.fetch = function (url, opts) {
    var u = String(url);
    if (u.indexOf('/api/v1/plugins/extensions/test') === 0) {
      if (u.indexOf('/house/state') >= 0) return Promise.resolve(json(STATE));
      if (u.indexOf('/house/call/start') >= 0) {
        return Promise.resolve(json({
          ok: true, state: STATE.state, media: STATE.media,
          greeting: { reply: '喂？听得见吗——你那边怎么这么安静。', motion: 'wave', expression: 'smile', gaze: 'camera' },
        }));
      }
      if (u.indexOf('/house/call/turn') >= 0) {
        return Promise.resolve(json({
          ok: true, state: STATE.state,
          reply: { reply: '……才没有在等你呢。', motion: 'shy', expression: 'blush', gaze: 'away' },
        }));
      }
      if (u.indexOf('/house/call/end') >= 0) return Promise.resolve(json({ ok: true }));
      if (u.indexOf('/house/chat/tts') >= 0) {
        if (Q.get('ttsfail')) return Promise.resolve(new Response('', { status: 503 }));
        return Promise.resolve(json({
          ok: true, mime: 'audio/wav', provider: 'mock·肥鱼', cached: false, wait: 45,
          audio: 'UklGRqQ+AABXQVZFZm10IBAAAAABAAEAgD4AAAB9AAACABAAZGF0YYA+AAAAAAcE8AecC/AO0hEsFOwVBRdvFyYXLBaJFEoSfw8+DKAIwAS8ALP8wvgJ9aPxq+437FnqIemX6MDomuke60Lt9e8i87L2iPqI/pICiQZPCsYN1BBiE1wVsxZdF1UXmxY0FSwTkhB6DfoJLwY0Air+LPpb9tTyse8K7fTqf+m16JzoNul+6mrs6+7u8V31HPkR/RoBHAX4CI4Mxg+EErYUShY0F20X8xbKFfsTlBGnDkoLlweqA6L/nPu49xL0yPDx7aXr8+nq6JDo6ujz6aXr8e3I8BL0uPec+6L/qgOXB0oLpw6UEfsTyhXzFm0XNBdKFrYUhBLGD44M+AgcBRoBEf0c+V317vHr7mrsfuo26Zzoteh/6fTqCu2x79TyW/Ys+ir+NAIvBvoJeg2SECwTNBWbFlUXXRezFlwVYhPUEMYNTwqJBpICiP6I+rL2IvP170LtHuua6cDol+gh6VnqN+yr7qPxCfXC+LP8vADABKAIPgx/D0oSiRQsFiYXbxcFF+wVLBTSEfAOnAvwBwcEAAD5+xD4ZPQQ8S7u1OsU6vvokeja6NTpd+u27YHwwvNg90D7RP9NAz4H9wpdDlURyROnFd8WaRdAF2YW4hS+EgsQ3gxOCXgFeAFu/Xf5sfU68izvnuyk6k3po+ir6GXpzOrU7G7vhvIG9tH5zP3WAdQFpQksDU8Q9hIMFYEWSxdkF8oWghWWExUREg6jCuQG7wLm/uT6CPdy8zrwfO1K67bpzOiT6A3pNuoF7GzuWfG29Gn4VvxeAGQESAjuCzgPDxJbFA0WFhdwFxYXDRZbFA8SOA/uC0gIZAReAFb8afi29FnxbO4F7DbqDemT6MzotulK63ztOvBy8wj35Prm/u8C5AajChIOFRGWE4IVyhZkF0sXgRYMFfYSTxAsDaUJ1AXWAcz90fkG9obybu/U7MzqZemr6KPoTemk6p7sLO868rH1d/lu/XgBeAVOCd4MCxC+EuIUZhZAF2kX3xanFckTVRFdDvcKPgdNA0T/QPtg98LzgfC27Xfr1Ona6JHo++gU6tTrLu4Q8WT0EPj5+wAABwTwB5wL8A7SESwU7BUFF28XJhcsFokUShJ/Dz4MoAjABLwAs/zC+An1o/Gr7jfsWeoh6ZfowOia6R7rQu317yLzsvaI+oj+kgKJBk8Kxg3UEGITXBWzFl0XVRebFjQVLBOSEHoN+gkvBjQCKv4s+lv21PKx7wrt9Op/6bXonOg26X7qauzr7u7xXfUc+RH9GgEcBfgIjgzGD4QSthRKFjQXbRfzFsoV+xOUEacOSguXB6oDov+c+7j3EvTI8PHtpevz6erokOjq6PPppevx7cjwEvS495z7ov+qA5cHSgunDpQR+xPKFfMWbRc0F0oWthSEEsYPjgz4CBwFGgER/Rz5XfXu8evuaux+6jbpnOi16H/p9OoK7bHv1PJb9iz6Kv40Ai8G+gl6DZIQLBM0FZsWVRddF7MWXBViE9QQxg1PCokGkgKI/oj6svYi8/XvQu0e65rpwOiX6CHpWeo37Kvuo/EJ9cL4s/y8AMAEoAg+DH8PShKJFCwWJhdvFwUX7BUsFNIR8A6cC/AHBwQAAPn7EPhk9BDxLu7U6xTq++iR6Nro1Ol367btgfDC82D3QPtE/00DPgf3Cl0OVRHJE6cV3xZpF0AXZhbiFL4SCxDeDE4JeAV4AW79d/mx9TryLO+e7KTqTemj6KvoZenM6tTsbu+G8gb20fnM/dYB1AWlCSwNTxD2EgwVgRZLF2QXyhaCFZYTFRESDqMK5AbvAub+5PoI93LzOvB87UrrtunM6JPoDek26gXsbO5Z8bb0afhW/F4AZARICO4LOA8PElsUDRYWF3AXFhcNFlsUDxI4D+4LSAhkBF4AVvxp+Lb0WfFs7gXsNuoN6ZPozOi26UrrfO068HLzCPfk+ub+7wLkBqMKEg4VEZYTghXKFmQXSxeBFgwV9hJPECwNpQnUBdYBzP3R+Qb2hvJu79TszOpl6avoo+hN6aTqnuws7zrysfV3+W79eAF4BU4J3gwLEL4S4hRmFkAXaRffFqcVyRNVEV0O9wo+B00DRP9A+2D3wvOB8Lbtd+vU6drokej76BTq1Osu7hDxZPQQ+Pn7AAAHBPAHnAvwDtIRLBTsFQUXbxcmFywWiRRKEn8PPgygCMAEvACz/ML4CfWj8avuN+xZ6iHpl+jA6JrpHutC7fXvIvOy9oj6iP6SAokGTwrGDdQQYhNcFbMWXRdVF5sWNBUsE5IQeg36CS8GNAIq/iz6W/bU8rHvCu306n/pteic6Dbpfupq7Ovu7vFd9Rz5Ef0aARwF+AiODMYPhBK2FEoWNBdtF/MWyhX7E5QRpw5KC5cHqgOi/5z7uPcS9Mjw8e2l6/Pp6uiQ6Oro8+ml6/HtyPAS9Lj3nPui/6oDlwdKC6cOlBH7E8oV8xZtFzQXSha2FIQSxg+ODPgIHAUaARH9HPld9e7x6+5q7H7qNumc6LXof+n06grtse/U8lv2LPoq/jQCLwb6CXoNkhAsEzQVmxZVF10XsxZcFWIT1BDGDU8KiQaSAoj+iPqy9iLz9e9C7R7rmunA6JfoIelZ6jfsq+6j8Qn1wviz/LwAwASgCD4Mfw9KEokULBYmF28XBRfsFSwU0hHwDpwL8AcHBAAA+fsQ+GT0EPEu7tTrFOr76JHo2ujU6Xfrtu2B8MLzYPdA+0T/TQM+B/cKXQ5VEckTpxXfFmkXQBdmFuIUvhILEN4MTgl4BXgBbv13+bH1OvIs757spOpN6aPoq+hl6czq1Oxu74byBvbR+cz91gHUBaUJLA1PEPYSDBWBFksXZBfKFoIVlhMVERIOowrkBu8C5v7k+gj3cvM68HztSuu26czok+gN6TbqBexs7lnxtvRp+Fb8XgBkBEgI7gs4Dw8SWxQNFhYXcBcWFw0WWxQPEjgP7gtICGQEXgBW/Gn4tvRZ8WzuBew26g3pk+jM6LbpSut87TrwcvMI9+T65v7vAuQGowoSDhURlhOCFcoWZBdLF4EWDBX2Ek8QLA2lCdQF1gHM/dH5BvaG8m7v1OzM6mXpq+ij6E3ppOqe7CzvOvKx9Xf5bv14AXgFTgneDAsQvhLiFGYWQBdpF98WpxXJE1URXQ73Cj4HTQNE/0D7YPfC84Hwtu1369Tp2uiR6PvoFOrU6y7uEPFk9BD4+fsAAAcE8AecC/AO0hEsFOwVBRdvFyYXLBaJFEoSfw8+DKAIwAS8ALP8wvgJ9aPxq+437FnqIemX6MDomuke60Lt9e8i87L2iPqI/pICiQZPCsYN1BBiE1wVsxZdF1UXmxY0FSwTkhB6DfoJLwY0Air+LPpb9tTyse8K7fTqf+m16JzoNul+6mrs6+7u8V31HPkR/RoBHAX4CI4Mxg+EErYUShY0F20X8xbKFfsTlBGnDkoLlweqA6L/nPu49xL0yPDx7aXr8+nq6JDo6ujz6aXr8e3I8BL0uPec+6L/qgOXB0oLpw6UEfsTyhXzFm0XNBdKFrYUhBLGD44M+AgcBRoBEf0c+V317vHr7mrsfuo26Zzoteh/6fTqCu2x79TyW/Ys+ir+NAIvBvoJeg2SECwTNBWbFlUXXRezFlwVYhPUEMYNTwqJBpICiP6I+rL2IvP170LtHuua6cDol+gh6VnqN+yr7qPxCfXC+LP8vADABKAIPgx/D0oSiRQsFiYXbxcFF+wVLBTSEfAOnAvwBwcEAAD5+xD4ZPQQ8S7u1OsU6vvokeja6NTpd+u27YHwwvNg90D7RP9NAz4H9wpdDlURyROnFd8WaRdAF2YW4hS+EgsQ3gxOCXgFeAFu/Xf5sfU68izvnuyk6k3po+ir6GXpzOrU7G7vhvIG9tH5zP3WAdQFpQksDU8Q9hIMFYEWSxdkF8oWghWWExUREg6jCuQG7wLm/uT6CPdy8zrwfO1K67bpzOiT6A3pNuoF7GzuWfG29Gn4VvxeAGQESAjuCzgPDxJbFA0WFhdwFxYXDRZbFA8SOA/uC0gIZAReAFb8afi29FnxbO4F7DbqDemT6MzotulK63ztOvBy8wj35Prm/u8C5AajChIOFRGWE4IVyhZkF0sXgRYMFfYSTxAsDaUJ1AXWAcz90fkG9obybu/U7MzqZemr6KPoTemk6p7sLO868rH1d/lu/XgBeAVOCd4MCxC+EuIUZhZAF2kX3xanFckTVRFdDvcKPgdNA0T/QPtg98LzgfC27Xfr1Ona6JHo++gU6tTrLu4Q8WT0EPj5+wAABwTwB5wL8A7SESwU7BUFF28XJhcsFokUShJ/Dz4MoAjABLwAs/zC+An1o/Gr7jfsWeoh6ZfowOia6R7rQu317yLzsvaI+oj+kgKJBk8Kxg3UEGITXBWzFl0XVRebFjQVLBOSEHoN+gkvBjQCKv4s+lv21PKx7wrt9Op/6bXonOg26X7qauzr7u7xXfUc+RH9GgEcBfgIjgzGD4QSthRKFjQXbRfzFsoV+xOUEacOSguXB6oDov+c+7j3EvTI8PHtpevz6erokOjq6PPppevx7cjwEvS495z7ov+qA5cHSgunDpQR+xPKFfMWbRc0F0oWthSEEsYPjgz4CBwFGgER/Rz5XfXu8evuaux+6jbpnOi16H/p9OoK7bHv1PJb9iz6Kv40Ai8G+gl6DZIQLBM0FZsWVRddF7MWXBViE9QQxg1PCokGkgKI/oj6svYi8/XvQu0e65rpwOiX6CHpWeo37Kvuo/EJ9cL4s/y8AMAEoAg+DH8PShKJFCwWJhdvFwUX7BUsFNIR8A6cC/AHBwQAAPn7EPhk9BDxLu7U6xTq++iR6Nro1Ol367btgfDC82D3QPtE/00DPgf3Cl0OVRHJE6cV3xZpF0AXZhbiFL4SCxDeDE4JeAV4AW79d/mx9TryLO+e7KTqTemj6KvoZenM6tTsbu+G8gb20fnM/dYB1AWlCSwNTxD2EgwVgRZLF2QXyhaCFZYTFRESDqMK5AbvAub+5PoI93LzOvB87UrrtunM6JPoDek26gXsbO5Z8bb0afhW/F4AZARICO4LOA8PElsUDRYWF3AXFhcNFlsUDxI4D+4LSAhkBF4AVvxp+Lb0WfFs7gXsNuoN6ZPozOi26UrrfO068HLzCPfk+ub+7wLkBqMKEg4VEZYTghXKFmQXSxeBFgwV9hJPECwNpQnUBdYBzP3R+Qb2hvJu79TszOpl6avoo+hN6aTqnuws7zrysfV3+W79eAF4BU4J3gwLEL4S4hRmFkAXaRffFqcVyRNVEV0O9wo+B00DRP9A+2D3wvOB8Lbtd+vU6drokej76BTq1Osu7hDxZPQQ+Pn7AAAHBPAHnAvwDtIRLBTsFQUXbxcmFywWiRRKEn8PPgygCMAEvACz/ML4CfWj8avuN+xZ6iHpl+jA6JrpHutC7fXvIvOy9oj6iP6SAokGTwrGDdQQYhNcFbMWXRdVF5sWNBUsE5IQeg36CS8GNAIq/iz6W/bU8rHvCu306n/pteic6Dbpfupq7Ovu7vFd9Rz5Ef0aARwF+AiODMYPhBK2FEoWNBdtF/MWyhX7E5QRpw5KC5cHqgOi/5z7uPcS9Mjw8e2l6/Pp6uiQ6Oro8+ml6/HtyPAS9Lj3nPui/6oDlwdKC6cOlBH7E8oV8xZtFzQXSha2FIQSxg+ODPgIHAUaARH9HPld9e7x6+5q7H7qNumc6LXof+n06grtse/U8lv2LPoq/jQCLwb6CXoNkhAsEzQVmxZVF10XsxZcFWIT1BDGDU8KiQaSAoj+iPqy9iLz9e9C7R7rmunA6JfoIelZ6jfsq+6j8Qn1wviz/LwAwASgCD4Mfw9KEokULBYmF28XBRfsFSwU0hHwDpwL8AcHBAAA+fsQ+GT0EPEu7tTrFOr76JHo2ujU6Xfrtu2B8MLzYPdA+0T/TQM+B/cKXQ5VEckTpxXfFmkXQBdmFuIUvhILEN4MTgl4BXgBbv13+bH1OvIs757spOpN6aPoq+hl6czq1Oxu74byBvbR+cz91gHUBaUJLA1PEPYSDBWBFksXZBfKFoIVlhMVERIOowrkBu8C5v7k+gj3cvM68HztSuu26czok+gN6TbqBexs7lnxtvRp+Fb8XgBkBEgI7gs4Dw8SWxQNFhYXcBcWFw0WWxQPEjgP7gtICGQEXgBW/Gn4tvRZ8WzuBew26g3pk+jM6LbpSut87TrwcvMI9+T65v7vAuQGowoSDhURlhOCFcoWZBdLF4EWDBX2Ek8QLA2lCdQF1gHM/dH5BvaG8m7v1OzM6mXpq+ij6E3ppOqe7CzvOvKx9Xf5bv14AXgFTgneDAsQvhLiFGYWQBdpF98WpxXJE1URXQ73Cj4HTQNE/0D7YPfC84Hwtu1369Tp2uiR6PvoFOrU6y7uEPFk9BD4+fsAAAcE8AecC/AO0hEsFOwVBRdvFyYXLBaJFEoSfw8+DKAIwAS8ALP8wvgJ9aPxq+437FnqIemX6MDomuke60Lt9e8i87L2iPqI/pICiQZPCsYN1BBiE1wVsxZdF1UXmxY0FSwTkhB6DfoJLwY0Air+LPpb9tTyse8K7fTqf+m16JzoNul+6mrs6+7u8V31HPkR/RoBHAX4CI4Mxg+EErYUShY0F20X8xbKFfsTlBGnDkoLlweqA6L/nPu49xL0yPDx7aXr8+nq6JDo6ujz6aXr8e3I8BL0uPec+6L/qgOXB0oLpw6UEfsTyhXzFm0XNBdKFrYUhBLGD44M+AgcBRoBEf0c+V317vHr7mrsfuo26Zzoteh/6fTqCu2x79TyW/Ys+ir+NAIvBvoJeg2SECwTNBWbFlUXXRezFlwVYhPUEMYNTwqJBpICiP6I+rL2IvP170LtHuua6cDol+gh6VnqN+yr7qPxCfXC+LP8vADABKAIPgx/D0oSiRQsFiYXbxcFF+wVLBTSEfAOnAvwBwcEAAD5+xD4ZPQQ8S7u1OsU6vvokeja6NTpd+u27YHwwvNg90D7RP9NAz4H9wpdDlURyROnFd8WaRdAF2YW4hS+EgsQ3gxOCXgFeAFu/Xf5sfU68izvnuyk6k3po+ir6GXpzOrU7G7vhvIG9tH5zP3WAdQFpQksDU8Q9hIMFYEWSxdkF8oWghWWExUREg6jCuQG7wLm/uT6CPdy8zrwfO1K67bpzOiT6A3pNuoF7GzuWfG29Gn4VvxeAGQESAjuCzgPDxJbFA0WFhdwFxYXDRZbFA8SOA/uC0gIZAReAFb8afi29FnxbO4F7DbqDemT6MzotulK63ztOvBy8wj35Prm/u8C5AajChIOFRGWE4IVyhZkF0sXgRYMFfYSTxAsDaUJ1AXWAcz90fkG9obybu/U7MzqZemr6KPoTemk6p7sLO868rH1d/lu/XgBeAVOCd4MCxC+EuIUZhZAF2kX3xanFckTVRFdDvcKPgdNA0T/QPtg98LzgfC27Xfr1Ona6JHo++gU6tTrLu4Q8WT0EPj5+wAABwTwB5wL8A7SESwU7BUFF28XJhcsFokUShJ/Dz4MoAjABLwAs/zC+An1o/Gr7jfsWeoh6ZfowOia6R7rQu317yLzsvaI+oj+kgKJBk8Kxg3UEGITXBWzFl0XVRebFjQVLBOSEHoN+gkvBjQCKv4s+lv21PKx7wrt9Op/6bXonOg26X7qauzr7u7xXfUc+RH9GgEcBfgIjgzGD4QSthRKFjQXbRfzFsoV+xOUEacOSguXB6oDov+c+7j3EvTI8PHtpevz6erokOjq6PPppevx7cjwEvS495z7ov+qA5cHSgunDpQR+xPKFfMWbRc0F0oWthSEEsYPjgz4CBwFGgER/Rz5XfXu8evuaux+6jbpnOi16H/p9OoK7bHv1PJb9iz6Kv40Ai8G+gl6DZIQLBM0FZsWVRddF7MWXBViE9QQxg1PCokGkgKI/oj6svYi8/XvQu0e65rpwOiX6CHpWeo37Kvuo/EJ9cL4s/y8AMAEoAg+DH8PShKJFCwWJhdvFwUX7BUsFNIR8A6cC/AHBwQAAPn7EPhk9BDxLu7U6xTq++iR6Nro1Ol367btgfDC82D3QPtE/00DPgf3Cl0OVRHJE6cV3xZpF0AXZhbiFL4SCxDeDE4JeAV4AW79d/mx9TryLO+e7KTqTemj6KvoZenM6tTsbu+G8gb20fnM/dYB1AWlCSwNTxD2EgwVgRZLF2QXyhaCFZYTFRESDqMK5AbvAub+5PoI93LzOvB87UrrtunM6JPoDek26gXsbO5Z8bb0afhW/F4AZARICO4LOA8PElsUDRYWF3AXFhcNFlsUDxI4D+4LSAhkBF4AVvxp+Lb0WfFs7gXsNuoN6ZPozOi26UrrfO068HLzCPfk+ub+7wLkBqMKEg4VEZYTghXKFmQXSxeBFgwV9hJPECwNpQnUBdYBzP3R+Qb2hvJu79TszOpl6avoo+hN6aTqnuws7zrysfV3+W79eAF4BU4J3gwLEL4S4hRmFkAXaRffFqcVyRNVEV0O9wo+B00DRP9A+2D3wvOB8Lbtd+vU6drokej76BTq1Osu7hDxZPQQ+Pn7AAAHBPAHnAvwDtIRLBTsFQUXbxcmFywWiRRKEn8PPgygCMAEvACz/ML4CfWj8avuN+xZ6iHpl+jA6JrpHutC7fXvIvOy9oj6iP6SAokGTwrGDdQQYhNcFbMWXRdVF5sWNBUsE5IQeg36CS8GNAIq/iz6W/bU8rHvCu306n/pteic6Dbpfupq7Ovu7vFd9Rz5Ef0aARwF+AiODMYPhBK2FEoWNBdtF/MWyhX7E5QRpw5KC5cHqgOi/5z7uPcS9Mjw8e2l6/Pp6uiQ6Oro8+ml6/HtyPAS9Lj3nPui/6oDlwdKC6cOlBH7E8oV8xZtFzQXSha2FIQSxg+ODPgIHAUaARH9HPld9e7x6+5q7H7qNumc6LXof+n06grtse/U8lv2LPoq/jQCLwb6CXoNkhAsEzQVmxZVF10XsxZcFWIT1BDGDU8KiQaSAoj+iPqy9iLz9e9C7R7rmunA6JfoIelZ6jfsq+6j8Qn1wviz/LwAwASgCD4Mfw9KEokULBYmF28XBRfsFSwU0hHwDpwL8AcHBAAA+fsQ+GT0EPEu7tTrFOr76JHo2ujU6Xfrtu2B8MLzYPdA+0T/TQM+B/cKXQ5VEckTpxXfFmkXQBdmFuIUvhILEN4MTgl4BXgBbv13+bH1OvIs757spOpN6aPoq+hl6czq1Oxu74byBvbR+cz91gHUBaUJLA1PEPYSDBWBFksXZBfKFoIVlhMVERIOowrkBu8C5v7k+gj3cvM68HztSuu26czok+gN6TbqBexs7lnxtvRp+Fb8XgBkBEgI7gs4Dw8SWxQNFhYXcBcWFw0WWxQPEjgP7gtICGQEXgBW/Gn4tvRZ8WzuBew26g3pk+jM6LbpSut87TrwcvMI9+T65v7vAuQGowoSDhURlhOCFcoWZBdLF4EWDBX2Ek8QLA2lCdQF1gHM/dH5BvaG8m7v1OzM6mXpq+ij6E3ppOqe7CzvOvKx9Xf5bv14AXgFTgneDAsQvhLiFGYWQBdpF98WpxXJE1URXQ73Cj4HTQNE/0D7YPfC84Hwtu1369Tp2uiR6PvoFOrU6y7uEPFk9BD4+fsAAAcE8AecC/AO0hEsFOwVBRdvFyYXLBaJFEoSfw8+DKAIwAS8ALP8wvgJ9aPxq+437FnqIemX6MDomuke60Lt9e8i87L2iPqI/pICiQZPCsYN1BBiE1wVsxZdF1UXmxY0FSwTkhB6DfoJLwY0Air+LPpb9tTyse8K7fTqf+m16JzoNul+6mrs6+7u8V31HPkR/RoBHAX4CI4Mxg+EErYUShY0F20X8xbKFfsTlBGnDkoLlweqA6L/nPu49xL0yPDx7aXr8+nq6JDo6ujz6aXr8e3I8BL0uPec+6L/qgOXB0oLpw6UEfsTyhXzFm0XNBdKFrYUhBLGD44M+AgcBRoBEf0c+V317vHr7mrsfuo26Zzoteh/6fTqCu2x79TyW/Ys+ir+NAIvBvoJeg2SECwTNBWbFlUXXRezFlwVYhPUEMYNTwqJBpICiP6I+rL2IvP170LtHuua6cDol+gh6VnqN+yr7qPxCfXC+LP8vADABKAIPgx/D0oSiRQsFiYXbxcFF+wVLBTSEfAOnAvwBwcEAAD5+xD4ZPQQ8S7u1OsU6vvokeja6NTpd+u27YHwwvNg90D7RP9NAz4H9wpdDlURyROnFd8WaRdAF2YW4hS+EgsQ3gxOCXgFeAFu/Xf5sfU68izvnuyk6k3po+ir6GXpzOrU7G7vhvIG9tH5zP3WAdQFpQksDU8Q9hIMFYEWSxdkF8oWghWWExUREg6jCuQG7wLm/uT6CPdy8zrwfO1K67bpzOiT6A3pNuoF7GzuWfG29Gn4VvxeAGQESAjuCzgPDxJbFA0WFhdwFxYXDRZbFA8SOA/uC0gIZAReAFb8afi29FnxbO4F7DbqDemT6MzotulK63ztOvBy8wj35Prm/u8C5AajChIOFRGWE4IVyhZkF0sXgRYMFfYSTxAsDaUJ1AXWAcz90fkG9obybu/U7MzqZemr6KPoTemk6p7sLO868rH1d/lu/XgBeAVOCd4MCxC+EuIUZhZAF2kX3xanFckTVRFdDvcKPgdNA0T/QPtg98LzgfC27Xfr1Ona6JHo++gU6tTrLu4Q8WT0EPj5+wAABwTwB5wL8A7SESwU7BUFF28XJhcsFokUShJ/Dz4MoAjABLwAs/zC+An1o/Gr7jfsWeoh6ZfowOia6R7rQu317yLzsvaI+oj+kgKJBk8Kxg3UEGITXBWzFl0XVRebFjQVLBOSEHoN+gkvBjQCKv4s+lv21PKx7wrt9Op/6bXonOg26X7qauzr7u7xXfUc+RH9GgEcBfgIjgzGD4QSthRKFjQXbRfzFsoV+xOUEacOSguXB6oDov+c+7j3EvTI8PHtpevz6erokOjq6PPppevx7cjwEvS495z7ov+qA5cHSgunDpQR+xPKFfMWbRc0F0oWthSEEsYPjgz4CBwFGgER/Rz5XfXu8evuaux+6jbpnOi16H/p9OoK7bHv1PJb9iz6Kv40Ai8G+gl6DZIQLBM0FZsWVRddF7MWXBViE9QQxg1PCokGkgKI/oj6svYi8/XvQu0e65rpwOiX6CHpWeo37Kvuo/EJ9cL4s/y8AMAEoAg+DH8PShKJFCwWJhdvFwUX7BUsFNIR8A6cC/AHBwQAAPn7EPhk9BDxLu7U6xTq++iR6Nro1Ol367btgfDC82D3QPtE/00DPgf3Cl0OVRHJE6cV3xZpF0AXZhbiFL4SCxDeDE4JeAV4AW79d/mx9TryLO+e7KTqTemj6KvoZenM6tTsbu+G8gb20fnM/dYB1AWlCSwNTxD2EgwVgRZLF2QXyhaCFZYTFRESDqMK5AbvAub+5PoI93LzOvB87UrrtunM6JPoDek26gXsbO5Z8bb0afhW/F4AZARICO4LOA8PElsUDRYWF3AXFhcNFlsUDxI4D+4LSAhkBF4AVvxp+Lb0WfFs7gXsNuoN6ZPozOi26UrrfO068HLzCPfk+ub+7wLkBqMKEg4VEZYTghXKFmQXSxeBFgwV9hJPECwNpQnUBdYBzP3R+Qb2hvJu79TszOpl6avoo+hN6aTqnuws7zrysfV3+W79eAF4BU4J3gwLEL4S4hRmFkAXaRffFqcVyRNVEV0O9wo+B00DRP9A+2D3wvOB8Lbtd+vU6drokej76BTq1Osu7hDxZPQQ+Pn7AAAHBPAHnAvwDtIRLBTsFQUXbxcmFywWiRRKEn8PPgygCMAEvACz/ML4CfWj8avuN+xZ6iHpl+jA6JrpHutC7fXvIvOy9oj6iP6SAokGTwrGDdQQYhNcFbMWXRdVF5sWNBUsE5IQeg36CS8GNAIq/iz6W/bU8rHvCu306n/pteic6Dbpfupq7Ovu7vFd9Rz5Ef0aARwF+AiODMYPhBK2FEoWNBdtF/MWyhX7E5QRpw5KC5cHqgOi/5z7uPcS9Mjw8e2l6/Pp6uiQ6Oro8+ml6/HtyPAS9Lj3nPui/6oDlwdKC6cOlBH7E8oV8xZtFzQXSha2FIQSxg+ODPgIHAUaARH9HPld9e7x6+5q7H7qNumc6LXof+n06grtse/U8lv2LPoq/jQCLwb6CXoNkhAsEzQVmxZVF10XsxZcFWIT1BDGDU8KiQaSAoj+iPqy9iLz9e9C7R7rmunA6JfoIelZ6jfsq+6j8Qn1wviz/LwAwASgCD4Mfw9KEokULBYmF28XBRfsFSwU0hHwDpwL8AcHBAAA+fsQ+GT0EPEu7tTrFOr76JHo2ujU6Xfrtu2B8MLzYPdA+0T/TQM+B/cKXQ5VEckTpxXfFmkXQBdmFuIUvhILEN4MTgl4BXgBbv13+bH1OvIs757spOpN6aPoq+hl6czq1Oxu74byBvbR+cz91gHUBaUJLA1PEPYSDBWBFksXZBfKFoIVlhMVERIOowrkBu8C5v7k+gj3cvM68HztSuu26czok+gN6TbqBexs7lnxtvRp+Fb8XgBkBEgI7gs4Dw8SWxQNFhYXcBcWFw0WWxQPEjgP7gtICGQEXgBW/Gn4tvRZ8WzuBew26g3pk+jM6LbpSut87TrwcvMI9+T65v7vAuQGowoSDhURlhOCFcoWZBdLF4EWDBX2Ek8QLA2lCdQF1gHM/dH5BvaG8m7v1OzM6mXpq+ij6E3ppOqe7CzvOvKx9Xf5bv14AXgFTgneDAsQvhLiFGYWQBdpF98WpxXJE1URXQ73Cj4HTQNE/0D7YPfC84Hwtu1369Tp2uiR6PvoFOrU6y7uEPFk9BD4+fsAAAcE8AecC/AO0hEsFOwVBRdvFyYXLBaJFEoSfw8+DKAIwAS8ALP8wvgJ9aPxq+437FnqIemX6MDomuke60Lt9e8i87L2iPqI/pICiQZPCsYN1BBiE1wVsxZdF1UXmxY0FSwTkhB6DfoJLwY0Air+LPpb9tTyse8K7fTqf+m16JzoNul+6mrs6+7u8V31HPkR/RoBHAX4CI4Mxg+EErYUShY0F20X8xbKFfsTlBGnDkoLlweqA6L/nPu49xL0yPDx7aXr8+nq6JDo6ujz6aXr8e3I8BL0uPec+6L/qgOXB0oLpw6UEfsTyhXzFm0XNBdKFrYUhBLGD44M+AgcBRoBEf0c+V317vHr7mrsfuo26Zzoteh/6fTqCu2x79TyW/Ys+ir+NAIvBvoJeg2SECwTNBWbFlUXXRezFlwVYhPUEMYNTwqJBpICiP6I+rL2IvP170LtHuua6cDol+gh6VnqN+yr7qPxCfXC+LP8vADABKAIPgx/D0oSiRQsFiYXbxcFF+wVLBTSEfAOnAvwBwcEAAD5+xD4ZPQQ8S7u1OsU6vvokeja6NTpd+u27YHwwvNg90D7RP9NAz4H9wpdDlURyROnFd8WaRdAF2YW4hS+EgsQ3gxOCXgFeAFu/Xf5sfU68izvnuyk6k3po+ir6GXpzOrU7G7vhvIG9tH5zP3WAdQFpQksDU8Q9hIMFYEWSxdkF8oWghWWExUREg6jCuQG7wLm/uT6CPdy8zrwfO1K67bpzOiT6A3pNuoF7GzuWfG29Gn4VvxeAGQESAjuCzgPDxJbFA0WFhdwFxYXDRZbFA8SOA/uC0gIZAReAFb8afi29FnxbO4F7DbqDemT6MzotulK63ztOvBy8wj35Prm/u8C5AajChIOFRGWE4IVyhZkF0sXgRYMFfYSTxAsDaUJ1AXWAcz90fkG9obybu/U7MzqZemr6KPoTemk6p7sLO868rH1d/lu/XgBeAVOCd4MCxC+EuIUZhZAF2kX3xanFckTVRFdDvcKPgdNA0T/QPtg98LzgfC27Xfr1Ona6JHo++gU6tTrLu4Q8WT0EPj5+wAABwTwB5wL8A7SESwU7BUFF28XJhcsFokUShJ/Dz4MoAjABLwAs/zC+An1o/Gr7jfsWeoh6ZfowOia6R7rQu317yLzsvaI+oj+kgKJBk8Kxg3UEGITXBWzFl0XVRebFjQVLBOSEHoN+gkvBjQCKv4s+lv21PKx7wrt9Op/6bXonOg26X7qauzr7u7xXfUc+RH9GgEcBfgIjgzGD4QSthRKFjQXbRfzFsoV+xOUEacOSguXB6oDov+c+7j3EvTI8PHtpevz6erokOjq6PPppevx7cjwEvS495z7ov+qA5cHSgunDpQR+xPKFfMWbRc0F0oWthSEEsYPjgz4CBwFGgER/Rz5XfXu8evuaux+6jbpnOi16H/p9OoK7bHv1PJb9iz6Kv40Ai8G+gl6DZIQLBM0FZsWVRddF7MWXBViE9QQxg1PCokGkgKI/oj6svYi8/XvQu0e65rpwOiX6CHpWeo37Kvuo/EJ9cL4s/y8AMAEoAg+DH8PShKJFCwWJhdvFwUX7BUsFNIR8A6cC/AHBwQAAPn7EPhk9BDxLu7U6xTq++iR6Nro1Ol367btgfDC82D3QPtE/00DPgf3Cl0OVRHJE6cV3xZpF0AXZhbiFL4SCxDeDE4JeAV4AW79d/mx9TryLO+e7KTqTemj6KvoZenM6tTsbu+G8gb20fnM/dYB1AWlCSwNTxD2EgwVgRZLF2QXyhaCFZYTFRESDqMK5AbvAub+5PoI93LzOvB87UrrtunM6JPoDek26gXsbO5Z8bb0afhW/F4AZARICO4LOA8PElsUDRYWF3AXFhcNFlsUDxI4D+4LSAhkBF4AVvxp+Lb0WfFs7gXsNuoN6ZPozOi26UrrfO068HLzCPfk+ub+7wLkBqMKEg4VEZYTghXKFmQXSxeBFgwV9hJPECwNpQnUBdYBzP3R+Qb2hvJu79TszOpl6avoo+hN6aTqnuws7zrysfV3+W79eAF4BU4J3gwLEL4S4hRmFkAXaRffFqcVyRNVEV0O9wo+B00DRP9A+2D3wvOB8Lbtd+vU6drokej76BTq1Osu7hDxZPQQ+Pn7AAAHBPAHnAvwDtIRLBTsFQUXbxcmFywWiRRKEn8PPgygCMAEvACz/ML4CfWj8avuN+xZ6iHpl+jA6JrpHutC7fXvIvOy9oj6iP6SAokGTwrGDdQQYhNcFbMWXRdVF5sWNBUsE5IQeg36CS8GNAIq/iz6W/bU8rHvCu306n/pteic6Dbpfupq7Ovu7vFd9Rz5Ef0aARwF+AiODMYPhBK2FEoWNBdtF/MWyhX7E5QRpw5KC5cHqgOi/5z7uPcS9Mjw8e2l6/Pp6uiQ6Oro8+ml6/HtyPAS9Lj3nPui/6oDlwdKC6cOlBH7E8oV8xZtFzQXSha2FIQSxg+ODPgIHAUaARH9HPld9e7x6+5q7H7qNumc6LXof+n06grtse/U8lv2LPoq/jQCLwb6CXoNkhAsEzQVmxZVF10XsxZcFWIT1BDGDU8KiQaSAoj+iPqy9iLz9e9C7R7rmunA6JfoIelZ6jfsq+6j8Qn1wviz/LwAwASgCD4Mfw9KEokULBYmF28XBRfsFSwU0hHwDpwL8AcHBAAA+fsQ+GT0EPEu7tTrFOr76JHo2ujU6Xfrtu2B8MLzYPdA+0T/TQM+B/cKXQ5VEckTpxXfFmkXQBdmFuIUvhILEN4MTgl4BXgBbv13+bH1OvIs757spOpN6aPoq+hl6czq1Oxu74byBvbR+cz91gHUBaUJLA1PEPYSDBWBFksXZBfKFoIVlhMVERIOowrkBu8C5v7k+gj3cvM68HztSuu26czok+gN6TbqBexs7lnxtvRp+Fb8XgBkBEgI7gs4Dw8SWxQNFhYXcBcWFw0WWxQPEjgP7gtICGQEXgBW/Gn4tvRZ8WzuBew26g3pk+jM6LbpSut87TrwcvMI9+T65v7vAuQGowoSDhURlhOCFcoWZBdLF4EWDBX2Ek8QLA2lCdQF1gHM/dH5BvaG8m7v1OzM6mXpq+ij6E3ppOqe7CzvOvKx9Xf5bv14AXgFTgneDAsQvhLiFGYWQBdpF98WpxXJE1URXQ73Cj4HTQNE/0D7YPfC84Hwtu1369Tp2uiR6PvoFOrU6y7uEPFk9BD4+fsAAAcE8AecC/AO0hEsFOwVBRdvFyYXLBaJFEoSfw8+DKAIwAS8ALP8wvgJ9aPxq+437FnqIemX6MDomuke60Lt9e8i87L2iPqI/pICiQZPCsYN1BBiE1wVsxZdF1UXmxY0FSwTkhB6DfoJLwY0Air+LPpb9tTyse8K7fTqf+m16JzoNul+6mrs6+7u8V31HPkR/RoBHAX4CI4Mxg+EErYUShY0F20X8xbKFfsTlBGnDkoLlweqA6L/nPu49xL0yPDx7aXr8+nq6JDo6ujz6aXr8e3I8BL0uPec+6L/qgOXB0oLpw6UEfsTyhXzFm0XNBdKFrYUhBLGD44M+AgcBRoBEf0c+V317vHr7mrsfuo26Zzoteh/6fTqCu2x79TyW/Ys+ir+NAIvBvoJeg2SECwTNBWbFlUXXRezFlwVYhPUEMYNTwqJBpICiP6I+rL2IvP170LtHuua6cDol+gh6VnqN+yr7qPxCfXC+LP8vADABKAIPgx/D0oSiRQsFiYXbxcFF+wVLBTSEfAOnAvwBwcEAAD5+xD4ZPQQ8S7u1OsU6vvokeja6NTpd+u27YHwwvNg90D7RP9NAz4H9wpdDlURyROnFd8WaRdAF2YW4hS+EgsQ3gxOCXgFeAFu/Xf5sfU68izvnuyk6k3po+ir6GXpzOrU7G7vhvIG9tH5zP3WAdQFpQksDU8Q9hIMFYEWSxdkF8oWghWWExUREg6jCuQG7wLm/uT6CPdy8zrwfO1K67bpzOiT6A3pNuoF7GzuWfG29Gn4VvxeAGQESAjuCzgPDxJbFA0WFhdwFxYXDRZbFA8SOA/uC0gIZAReAFb8afi29FnxbO4F7DbqDemT6MzotulK63ztOvBy8wj35Prm/u8C5AajChIOFRGWE4IVyhZkF0sXgRYMFfYSTxAsDaUJ1AXWAcz90fkG9obybu/U7MzqZemr6KPoTemk6p7sLO868rH1d/lu/XgBeAVOCd4MCxC+EuIUZhZAF2kX3xanFckTVRFdDvcKPgdNA0T/QPtg98LzgfC27Xfr1Ona6JHo++gU6tTrLu4Q8WT0EPj5+wAABwTwB5wL8A7SESwU7BUFF28XJhcsFokUShJ/Dz4MoAjABLwAs/zC+An1o/Gr7jfsWeoh6ZfowOia6R7rQu317yLzsvaI+oj+kgKJBk8Kxg3UEGITXBWzFl0XVRebFjQVLBOSEHoN+gkvBjQCKv4s+lv21PKx7wrt9Op/6bXonOg26X7qauzr7u7xXfUc+RH9GgEcBfgIjgzGD4QSthRKFjQXbRfzFsoV+xOUEacOSguXB6oDov+c+7j3EvTI8PHtpevz6erokOjq6PPppevx7cjwEvS495z7ov+qA5cHSgunDpQR+xPKFfMWbRc0F0oWthSEEsYPjgz4CBwFGgER/Rz5XfXu8evuaux+6jbpnOi16H/p9OoK7bHv1PJb9iz6Kv40Ai8G+gl6DZIQLBM0FZsWVRddF7MWXBViE9QQxg1PCokGkgKI/oj6svYi8/XvQu0e65rpwOiX6CHpWeo37Kvuo/EJ9cL4s/y8AMAEoAg+DH8PShKJFCwWJhdvFwUX7BUsFNIR8A6cC/AHBwQAAPn7EPhk9BDxLu7U6xTq++iR6Nro1Ol367btgfDC82D3QPtE/00DPgf3Cl0OVRHJE6cV3xZpF0AXZhbiFL4SCxDeDE4JeAV4AW79d/mx9TryLO+e7KTqTemj6KvoZenM6tTsbu+G8gb20fnM/dYB1AWlCSwNTxD2EgwVgRZLF2QXyhaCFZYTFRESDqMK5AbvAub+5PoI93LzOvB87UrrtunM6JPoDek26gXsbO5Z8bb0afhW/F4AZARICO4LOA8PElsUDRYWF3AXFhcNFlsUDxI4D+4LSAhkBF4AVvxp+Lb0WfFs7gXsNuoN6ZPozOi26UrrfO068HLzCPfk+ub+7wLkBqMKEg4VEZYTghXKFmQXSxeBFgwV9hJPECwNpQnUBdYBzP3R+Qb2hvJu79TszOpl6avoo+hN6aTqnuws7zrysfV3+W79eAF4BU4J3gwLEL4S4hRmFkAXaRffFqcVyRNVEV0O9wo+B00DRP9A+2D3wvOB8Lbtd+vU6drokej76BTq1Osu7hDxZPQQ+Pn7AAAHBPAHnAvwDtIRLBTsFQUXbxcmFywWiRRKEn8PPgygCMAEvACz/ML4CfWj8avuN+xZ6iHpl+jA6JrpHutC7fXvIvOy9oj6iP6SAokGTwrGDdQQYhNcFbMWXRdVF5sWNBUsE5IQeg36CS8GNAIq/iz6W/bU8rHvCu306n/pteic6Dbpfupq7Ovu7vFd9Rz5Ef0aARwF+AiODMYPhBK2FEoWNBdtF/MWyhX7E5QRpw5KC5cHqgOi/5z7uPcS9Mjw8e2l6/Pp6uiQ6Oro8+ml6/HtyPAS9Lj3nPui/6oDlwdKC6cOlBH7E8oV8xZtFzQXSha2FIQSxg+ODPgIHAUaARH9HPld9e7x6+5q7H7qNumc6LXof+n06grtse/U8lv2LPoq/jQCLwb6CXoNkhAsEzQVmxZVF10XsxZcFWIT1BDGDU8KiQaSAoj+iPqy9iLz9e9C7R7rmunA6JfoIelZ6jfsq+6j8Qn1wviz/LwAwASgCD4Mfw9KEokULBYmF28XBRfsFSwU0hHwDpwL8AcHBAAA+fsQ+GT0EPEu7tTrFOr76JHo2ujU6Xfrtu2B8MLzYPdA+0T/TQM+B/cKXQ5VEckTpxXfFmkXQBdmFuIUvhILEN4MTgl4BXgBbv13+bH1OvIs757spOpN6aPoq+hl6czq1Oxu74byBvbR+cz91gHUBaUJLA1PEPYSDBWBFksXZBfKFoIVlhMVERIOowrkBu8C5v7k+gj3cvM68HztSuu26czok+gN6TbqBexs7lnxtvRp+Fb8XgBkBEgI7gs4Dw8SWxQNFhYXcBcWFw0WWxQPEjgP7gtICGQEXgBW/Gn4tvRZ8WzuBew26g3pk+jM6LbpSut87TrwcvMI9+T65v7vAuQGowoSDhURlhOCFcoWZBdLF4EWDBX2Ek8QLA2lCdQF1gHM/dH5BvaG8m7v1OzM6mXpq+ij6E3ppOqe7CzvOvKx9Xf5bv14AXgFTgneDAsQvhLiFGYWQBdpF98WpxXJE1URXQ73Cj4HTQNE/0D7YPfC84Hwtu1369Tp2uiR6PvoFOrU6y7uEPFk9BD4+fsAAAcE8AecC/AO0hEsFOwVBRdvFyYXLBaJFEoSfw8+DKAIwAS8ALP8wvgJ9aPxq+437FnqIemX6MDomuke60Lt9e8i87L2iPqI/pICiQZPCsYN1BBiE1wVsxZdF1UXmxY0FSwTkhB6DfoJLwY0Air+LPpb9tTyse8K7fTqf+m16JzoNul+6mrs6+7u8V31HPkR/RoBHAX4CI4Mxg+EErYUShY0F20X8xbKFfsTlBGnDkoLlweqA6L/nPu49xL0yPDx7aXr8+nq6JDo6ujz6aXr8e3I8BL0uPec+6L/qgOXB0oLpw6UEfsTyhXzFm0XNBdKFrYUhBLGD44M+AgcBRoBEf0c+V317vHr7mrsfuo26Zzoteh/6fTqCu2x79TyW/Ys+ir+NAIvBvoJeg2SECwTNBWbFlUXXRezFlwVYhPUEMYNTwqJBpICiP6I+rL2IvP170LtHuua6cDol+gh6VnqN+yr7qPxCfXC+LP8vADABKAIPgx/D0oSiRQsFiYXbxcFF+wVLBTSEfAOnAvwBwcEAAD5+xD4ZPQQ8S7u1OsU6vvokeja6NTpd+u27YHwwvNg90D7RP9NAz4H9wpdDlURyROnFd8WaRdAF2YW4hS+EgsQ3gxOCXgFeAFu/Xf5sfU68izvnuyk6k3po+ir6GXpzOrU7G7vhvIG9tH5zP3WAdQFpQksDU8Q9hIMFYEWSxdkF8oWghWWExUREg6jCuQG7wLm/uT6CPdy8zrwfO1K67bpzOiT6A3pNuoF7GzuWfG29Gn4VvxeAGQESAjuCzgPDxJbFA0WFhdwFxYXDRZbFA8SOA/uC0gIZAReAFb8afi29FnxbO4F7DbqDemT6MzotulK63ztOvBy8wj35Prm/u8C5AajChIOFRGWE4IVyhZkF0sXgRYMFfYSTxAsDaUJ1AXWAcz90fkG9obybu/U7MzqZemr6KPoTemk6p7sLO868rH1d/lu/XgBeAVOCd4MCxC+EuIUZhZAF2kX3xanFckTVRFdDvcKPgdNA0T/QPtg98LzgfC27Xfr1Ona6JHo++gU6tTrLu4Q8WT0EPj5+wAABwTwB5wL8A7SESwU7BUFF28XJhcsFokUShJ/Dz4MoAjABLwAs/zC+An1o/Gr7jfsWeoh6ZfowOia6R7rQu317yLzsvaI+oj+kgKJBk8Kxg3UEGITXBWzFl0XVRebFjQVLBOSEHoN+gkvBjQCKv4s+lv21PKx7wrt9Op/6bXonOg26X7qauzr7u7xXfUc+RH9GgEcBfgIjgzGD4QSthRKFjQXbRfzFsoV+xOUEacOSguXB6oDov+c+7j3EvTI8PHtpevz6erokOjq6PPppevx7cjwEvS495z7ov+qA5cHSgunDpQR+xPKFfMWbRc0F0oWthSEEsYPjgz4CBwFGgER/Rz5XfXu8evuaux+6jbpnOi16H/p9OoK7bHv1PJb9iz6Kv40Ai8G+gl6DZIQLBM0FZsWVRddF7MWXBViE9QQxg1PCokGkgKI/oj6svYi8/XvQu0e65rpwOiX6CHpWeo37Kvuo/EJ9cL4s/y8AMAEoAg+DH8PShKJFCwWJhdvFwUX7BUsFNIR8A6cC/AHBwQAAPn7EPhk9BDxLu7U6xTq++iR6Nro1Ol367btgfDC82D3QPtE/00DPgf3Cl0OVRHJE6cV3xZpF0AXZhbiFL4SCxDeDE4JeAV4AW79d/mx9TryLO+e7KTqTemj6KvoZenM6tTsbu+G8gb20fnM/dYB1AWlCSwNTxD2EgwVgRZLF2QXyhaCFZYTFRESDqMK5AbvAub+5PoI93LzOvB87UrrtunM6JPoDek26gXsbO5Z8bb0afhW/F4AZARICO4LOA8PElsUDRYWF3AXFhcNFlsUDxI4D+4LSAhkBF4AVvxp+Lb0WfFs7gXsNuoN6ZPozOi26UrrfO068HLzCPfk+ub+7wLkBqMKEg4VEZYTghXKFmQXSxeBFgwV9hJPECwNpQnUBdYBzP3R+Qb2hvJu79TszOpl6avoo+hN6aTqnuws7zrysfV3+W79eAF4BU4J3gwLEL4S4hRmFkAXaRffFqcVyRNVEV0O9wo+B00DRP9A+2D3wvOB8Lbtd+vU6drokej76BTq1Osu7hDxZPQQ+Pn7',
        }));
      }
      return Promise.resolve(json({ ok: true }));
    }
    if (u.indexOf('/house/image/') >= 0) return Promise.resolve(new Response('', { status: 404 }));
    return real ? real(url, opts) : Promise.resolve(json({ ok: true }));
  };
})();
</script>""" % json.dumps(payload, ensure_ascii=False)

html = html.replace('<script src="../../../../app.js"></script>', mock_script + '\n  <script src="../../../../app.js"></script>')

# 调试条 / 接通通话：?god=1 只看整屋；不带 god 就自动打一通视频（沿用旧冒烟页的做法）
html = html.replace("</body>", """<script>
(function () {
  var Q = new URLSearchParams(location.search);
  var errs = function () { return window.__ERRORS__ || []; };
  function report(tag, extra) {
    document.title = (errs().length ? 'ERR ' + errs().join(' | ') : tag) + ' ' + (extra || '');
  }
  function debug() {
    if (Q.get('nodb')) return;
    try {
      var s = window.HouseGod ? HouseGod.stats() : {};
      var cv = document.getElementById('godCanvas');
      var r = cv ? cv.getBoundingClientRect() : { width: 0, height: 0 };
      var dbg = document.createElement('pre');
      dbg.id = 'debug';
      dbg.style.cssText = 'position:fixed;left:8px;bottom:8px;z-index:9999;color:#bff;font:11px monospace;background:rgba(0,0,0,.72);padding:6px 9px;border-radius:6px;white-space:pre-wrap;line-height:1.5';
      dbg.textContent = 'canvas=' + Math.round(r.width) + 'x' + Math.round(r.height) +
        ' cam=' + (window.HouseGod ? HouseGod.cam.zoom.toFixed(3) + '@' + HouseGod.cam.x.toFixed(0) + ',' + HouseGod.cam.y.toFixed(0) : '?') +
        ' iw=' + window.innerWidth + ' ih=' + window.innerHeight + ' dpr=' + window.devicePixelRatio +
        ' bodyH=' + document.body.scrollHeight +
        ' phase=' + s.phase + ' bake=' + s.bakeMs + 'ms' +
        ' mode=' + s.mode + ' asleep=' + s.asleep + ' lamps=' + s.lamps +
        ' fp=' + (window.HouseFP ? HouseFP.stats().room + '/' + HouseFP.stats().pointLabel + '/her=' + HouseFP.stats().her + '/bake=' + HouseFP.stats().bakeMs + 'ms' : '-') +
        ' errs=' + errs().length + (errs().length ? ' :: ' + errs().join(' | ') : '');
      document.body.appendChild(dbg);
      report('OK', dbg.textContent);
    } catch (e) { document.title = 'DBG-ERR ' + e.message; }
  }
  if (Q.get('god')) {
    setTimeout(debug, 2600);
    if (Q.get('peek')) {
      setTimeout(function () { if (window.houseGod) window.houseGod.focus(Q.get('peek')); }, 1000);
    }
    // 真点一下：验证 canvas 的命中 + peek + 按钮全链路
    if (Q.get('click')) {
      setTimeout(function () {
        try {
          var cv = document.getElementById('godCanvas');
          var c = HouseGod.roomCenter(Q.get('click'));
          var r = cv.getBoundingClientRect();
          var x = r.left + (c[0] - HouseGod.cam.x) * HouseGod.cam.zoom;
          var y = r.top + (c[1] - HouseGod.cam.y) * HouseGod.cam.zoom;
          ['pointerdown', 'pointerup'].forEach(function (type) {
            cv.dispatchEvent(new PointerEvent(type, { bubbles: true, pointerId: 1, clientX: x, clientY: y }));
          });
          if (Q.get('enter')) {
            setTimeout(function () { var b = document.getElementById('gbEnter'); if (b && !b.hidden) b.click(); }, 1400);
          }
        } catch (e) { (window.__ERRORS__ = window.__ERRORS__ || []).push('click: ' + e.message); }
      }, 900);
    }
    return;
  }
  setTimeout(function () {
    try { if (window.openCall) openCall(); } catch (e) { (window.__ERRORS__ = window.__ERRORS__ || []).push('openCall: ' + e.message); }
    setTimeout(function () {
      try { if (window.sendCallText) sendCallText('你在干嘛呢'); } catch (e) { (window.__ERRORS__ = window.__ERRORS__ || []).push('turn: ' + e.message); }
    }, 3200);
    setTimeout(function () {
      var live = document.querySelector('#callFishHost canvas');
      report('OK', 'canvas=' + (live ? live.width + 'x' + live.height : 'none'));
      debug();
    }, 6000);
  }, 1200);
})();
</script>
</body>""")

(SMOKE / "index.html").write_text(html, encoding="utf-8")
print("mock 页面 ->", SMOKE / "index.html")
