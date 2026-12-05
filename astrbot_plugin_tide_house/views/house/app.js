/* 潮汐小屋 · 监控台
 * 页面在 AstrBot 面板 iframe 里通过 bridge 调插件 API；也支持新窗口同源直连。
 */
'use strict';

const $ = (sel, root = document) => root.querySelector(sel);
const $$ = (sel, root = document) => Array.from(root.querySelectorAll(sel));

const PLUGIN_HINT = (() => {
  const m = location.pathname.match(/\/api\/v1\/plugins\/([^/]+)\//);
  return m ? m[1] : '';
})();

const S = {
  payload: null,
  state: null,
  schedule: [],
  rooms: [],
  roomMap: {},
  places: [],
  placeMap: {},
  mouseFollow: true,
  media: { rooms: {}, photo: null },
  settings: {},
  journal: [],
  photo: null,
  viewRoom: '',
  follow: true,
  plugin: PLUGIN_HINT,
  busy: false,
  refreshing: false,
  photoTimer: 0,
  bgTimer: 0,
  draft: null,
  lastError: 0,
  clockTimer: 0,
  pollTimer: 0,
  callPoll: 0,
};


/* ────────────────────────────── API ────────────────────────────── */
const API = {
  bridge: null,
  ctx: null,
  plugin: PLUGIN_HINT,
  base: '',

  async init() {
    // 独立窗口里没有面板父页面，直接走同源接口，别干等 bridge 超时（离线预览的假 bridge 除外）
    const mock = !!window.__TIDEHOUSE_MOCK__;
    this.bridge = (window.parent === window && !mock)
      ? null
      : (window.AstrBotPluginView || window.AstrBotPluginPage || null);
    if (this.bridge) {
      try {
        const ctx = await withTimeout(this.bridge.ready(), 2500);
        this.ctx = ctx || {};
        this.plugin = (ctx && (ctx.pluginName || ctx.plugin_name)) || this.plugin;
      } catch (err) {
        console.warn('[fish-house] bridge 未就绪，改用同源直连', err);
        this.bridge = null;
      }
    }
    if (!this.plugin) {
      const m = location.pathname.match(/\/api\/v1\/plugins\/([^/]+)\//);
      if (m) this.plugin = m[1];
    }
    this.base = this.plugin ? `/api/v1/plugins/extensions/${this.plugin}` : '';
    if (!this.bridge && !this.base) {
      throw new Error('找不到插件接口地址，请从 AstrBot 面板的插件页打开。');
    }
    S.plugin = this.plugin || S.plugin;
  },

  qs(params) {
    if (!params) return '';
    const usable = Object.entries(params).filter(([, v]) => v !== undefined && v !== null && v !== '');
    if (!usable.length) return '';
    return '?' + usable.map(([k, v]) => `${encodeURIComponent(k)}=${encodeURIComponent(v)}`).join('&');
  },

  async req(method, path, body, params) {
    if (this.bridge) {
      try {
        const data = method === 'GET'
          ? await withTimeout(this.bridge.apiGet(path, params || {}), 20000)
          : await withTimeout(this.bridge.apiPost(path, body || {}), 120000);
        return unwrap(data);
      } catch (err) {
        console.warn('[fish-house] bridge 调用失败，改用同源直连', path, err);
        this.bridge = null;
        if (!this.base) throw err;
      }
    }
    return this.direct(method, path, body, params);
  },

  async direct(method, path, body, params) {
    const url = this.base + path + this.qs(params);
    const opts = { method, credentials: 'include', headers: { Accept: 'application/json' } };
    if (body !== undefined && method !== 'GET') {
      opts.headers['Content-Type'] = 'application/json';
      opts.body = JSON.stringify(body || {});
    }
    const resp = await withTimeout(fetch(url, opts), method === 'GET' ? 20000 : 120000);
    const text = await resp.text();
    let data = null;
    try { data = text ? JSON.parse(text) : null; } catch (_) { data = text; }
    if (!resp.ok) {
      const msg = (data && (data.error || data.message)) || `HTTP ${resp.status}`;
      throw new Error(msg);
    }
    return unwrap(data);
  },

  get(path, params) { return this.req('GET', path, undefined, params); },
  post(path, body) { return this.req('POST', path, body || {}); },

  async upload(path, file, params) {
    if (this.bridge && typeof this.bridge.upload === 'function') {
      try {
        const data = await withTimeout(this.bridge.upload(path + this.qs(params), file), 120000);
        return unwrap(data);
      } catch (err) {
        console.warn('[fish-house] bridge 上传失败，尝试直连', err);
        if (!this.base) throw err;
      }
    }
    const form = new FormData();
    form.append('file', file, file.name || 'upload.png');
    const resp = await withTimeout(fetch(this.base + path + this.qs(params), {
      method: 'POST', credentials: 'include', body: form,
    }), 120000);
    const text = await resp.text();
    let data = null;
    try { data = text ? JSON.parse(text) : null; } catch (_) { data = text; }
    if (!resp.ok) throw new Error((data && (data.error || data.message)) || `HTTP ${resp.status}`);
    return unwrap(data);
  },

  url(path, params) { return this.base + path + this.qs(params); },
};

function unwrap(raw) {
  let data = raw;
  if (typeof data === 'string') {
    try { data = JSON.parse(data); } catch (_) { return data; }
  }
  if (data && typeof data === 'object') {
    if (data.ok === false) throw new Error(data.error || data.message || '请求失败');
    if (data.data !== undefined && data.ok === undefined) return unwrap(data.data);
  }
  return data;
}

function withTimeout(promise, ms) {
  return new Promise((resolve, reject) => {
    const timer = setTimeout(() => reject(new Error('请求超时')), ms);
    Promise.resolve(promise).then(
      (v) => { clearTimeout(timer); resolve(v); },
      (e) => { clearTimeout(timer); reject(e); },
    );
  });
}

/* ────────────────────────────── 工具 ────────────────────────────── */
const pad2 = (n) => String(n).padStart(2, '0');
const fmtHM = (ts) => {
  const d = new Date(ts * 1000);
  return `${pad2(d.getHours())}:${pad2(d.getMinutes())}`;
};
const fmtFull = (ts) => {
  const d = new Date(ts * 1000);
  return `${d.getMonth() + 1}月${d.getDate()}日 ${pad2(d.getHours())}:${pad2(d.getMinutes())}`;
};
const fmtDuration = (sec) => {
  sec = Math.max(0, Math.round(sec || 0));
  const h = Math.floor(sec / 3600);
  const m = Math.floor((sec % 3600) / 60);
  if (h) return `${h} 小时 ${m} 分`;
  if (m) return `${m} 分钟`;
  return `${sec} 秒`;
};
const fmtCallTime = (sec) => {
  const s = Math.max(0, Math.floor(Number(sec) || 0));
  return `${pad2(Math.floor(s / 60))}:${pad2(s % 60)}`;
};
const clampPct = (v) => Math.max(0, Math.min(100, Number(v) || 0));

function el(tag, cls, text) {
  const node = document.createElement(tag);
  if (cls) node.className = cls;
  if (text !== undefined) node.textContent = text;
  return node;
}

function roomById(id) { return S.roomMap[id] || S.rooms[0] || { name: '小屋', cam: 'CAM', area: '', pose: '' }; }

function versionOf(kind, id, slot) {
  const media = S.media || {};
  if (kind === 'room') return (media.rooms && media.rooms[id]) || 0;
  return 0;
}

function imgURL(kind, id, slot) {
  if (!versionOf(kind, id, slot)) return '';
  const v = versionOf(kind, id, slot);
  if (kind === 'room') return API.url(`/house/image/room/${id}`, { v });
  return '';
}

/* 通话背景：只给视频通话用（监控那张卡已经下线，不再有房间背景图） */
async function setCallBg(node, kind, id, slot) {
  const url = imgURL(kind, id, slot);
  if (!url) {
    node.style.backgroundImage = '';
    node.classList.remove('on');
    node.dataset.key = '';
    return false;
  }
  if (node.dataset.key === url) return true;
  node.dataset.key = url;
  return new Promise((resolve) => {
    const probe = new Image();
    probe.onload = () => {
      node.style.backgroundImage = `url("${url}")`;
      node.classList.add('on');
      resolve(true);
    };
    probe.onerror = async () => {
      try {
        const data = await API.get('/house/asset', { kind, id, slot });
        if (data && data.image) {
          node.style.backgroundImage = `url("data:${data.mime || 'image/jpeg'};base64,${data.image}")`;
          node.classList.add('on');
          resolve(true);
          return;
        }
      } catch (_) { /* ignore */ }
      node.classList.remove('on');
      resolve(false);
    };
    probe.src = url;
  });
}

function toast(message, bad = false) {
  const node = $('#toast');
  node.textContent = message;
  node.className = 'toast' + (bad ? ' bad' : '');
  node.hidden = false;
  clearTimeout(toast._timer);
  toast._timer = setTimeout(() => { node.hidden = true; }, bad ? 5200 : 3200);
}

function setBusy(btn, busy) {
  if (!btn) return;
  btn.classList.toggle('busy', !!busy);
  if (busy) btn.dataset.disabledByUs = '1';
  else delete btn.dataset.disabledByUs;
}

function errText(err) {
  const text = String((err && err.message) || err || '出错了');
  if (/Failed to fetch|NetworkError|Load failed/i.test(text)) {
    return '连不上小屋的接口，刷新页面或重开面板试试。';
  }
  return text;
}


/* ────────────────────────────── 主题 / 伪 Live2D ────────────────────────────── */
const THEME_KEY = 'tidehouse.theme';
const THEME_PLAN = {
  pink: { sea: ['#ffd9e6', '#ffc1d6', '#ffd9c2'], sand: ['#ffeccd', '#ffd9ad'], house: ['#fffafc', '#fff0f5'] },
  light: { sea: ['#cfe9f1', '#a9d5e2', '#bfe0ea'], sand: ['#f3ead9', '#e6d8c0'], house: ['#ffffff', '#f2f7f9'] },
  dark: { sea: ['#2b7d95', '#17566b', '#0e3a4b'], sand: ['#d9c096', '#ab8d61'], house: ['#123543', '#0a1f29'] },
};

function applyTheme(name, persist = true) {
  const theme = THEME_PLAN[name] ? name : 'pink';
  document.documentElement.dataset.houseTheme = theme;
  $$('#themeSwitch [data-theme-btn]').forEach((btn) => {
    btn.setAttribute('aria-pressed', btn.dataset.themeBtn === theme ? 'true' : 'false');
  });
  if (persist) { try { localStorage.setItem(THEME_KEY, theme); } catch (_) { /* 忽略 */ } }
}

const PLACE_ICON = { tree: '🌳', cup: '☕', book: '📚', shop: '🏬', film: '🎬', pier: '🌅', fish: '🐟', lantern: '🏮' };

const Rig = { x: 0, y: 0, tx: 0, ty: 0, raf: 0, enabled: true };

function rigLoop() {
  Rig.raf = 0;
  Rig.x += (Rig.tx - Rig.x) * 0.12;
  Rig.y += (Rig.ty - Rig.y) * 0.12;
  const tilt = Rig.enabled ? Rig.x * 2.4 : 0;
  const mx = Rig.enabled ? Rig.x * 7 : 0;
  const my = Rig.enabled ? Rig.y * 4 : 0;
  document.documentElement.style.setProperty('--rig-tilt', tilt.toFixed(2) + 'deg');
  document.documentElement.style.setProperty('--rig-x', mx.toFixed(2) + 'px');
  document.documentElement.style.setProperty('--rig-y', my.toFixed(2) + 'px');
  if (Fish.inst && Rig.enabled) Fish.inst.lookAt(Rig.x, Rig.y);
  if (Math.abs(Rig.tx - Rig.x) > 0.002 || Math.abs(Rig.ty - Rig.y) > 0.002) rigLoopLater();
}

function rigLoopLater() {
  if (!Rig.raf) Rig.raf = requestAnimationFrame(rigLoop);
}

function initRig() {
  document.addEventListener('pointermove', (event) => {
    if (!Rig.enabled) return;
    const w = window.innerWidth || 1;
    const h = window.innerHeight || 1;
    Rig.tx = Math.max(-1, Math.min(1, (event.clientX / w - 0.5) * 2));
    Rig.ty = Math.max(-1, Math.min(1, (event.clientY / h - 0.5) * 2));
    rigLoopLater();
  }, { passive: true });
  document.addEventListener('pointerleave', () => { Rig.tx = 0; Rig.ty = 0; rigLoopLater(); });
}

function setMouseFollow(on) {
  S.mouseFollow = !!on;
  Rig.enabled = !!on;
  document.body.classList.toggle('mouse-follow', Rig.enabled);
  if (!on) { Rig.tx = 0; Rig.ty = 0; rigLoopLater(); }
  try { localStorage.setItem('tidehouse.mouseFollow', on ? '1' : '0'); } catch (_) { /* 忽略 */ }
}

/* ────────────────────────────── Live2D ────────────────────────────── */
/* 整个页面只有一个模型实例：第一人称和视频通话共用它，只是在 host 之间搬，
   省一个 WebGL 上下文和一份显存。 */
const Fish = {
  inst: null,
  loading: null,
  host: '',
  fpOn: false,
  fpVisible: false,

  async ensure() {
    if (Fish.inst) return Fish.inst;
    if (!Fish.loading) {
      Fish.loading = (async () => {
        if (!window.Fish2D) throw new Error('Live2D 脚本没加载');
        const fish = Fish2D.create();
        await fish.load();
        Fish.inst = fish;
        return fish;
      })().catch((err) => {
        Fish.loading = null;
        throw err;
      });
    }
    return Fish.loading;
  },

  async mount(hostSel, opts, where) {
    const host = typeof hostSel === 'string' ? $(hostSel) : hostSel;
    if (!host) return null;
    try {
      const fish = await Fish.ensure();
      if (Fish.host === where) { fish.resize(); return fish; }
      fish.attach(host, opts || {});
      Fish.host = where;
      // 通话/整屋时把第一人称的叠加层收起来
      if (where !== 'fp') Fish.hideFpHost();
      return fish;
    } catch (err) {
      console.warn('[fish-house] Live2D 没起来', err);
      if (where === 'fp') {
        // 第一人称：模型挂了就回退手绘小人，不白屏、不报错
        Fish.failFp();
        return null;
      }
      if (!host.querySelector('.live2d-fail')) {
        host.textContent = '';
        host.append(el('div', 'live2d-fail',
          'Live2D 模型没加载出来：' + errText(err) + '（需要 WebGL，换个浏览器或用桌面端）'));
      }
      return null;
    }
  },

  /* ---------------- 第一人称 ---------------- */
  hideFpHost() {
    const host = $('#fpFishHost');
    if (host) host.hidden = true;
    Fish.fpVisible = false;
  },

  /* 进第一人称才挂：4096 纹理约 64MB，别在页面启动就加载 */
  async mountFp() {
    if (!window.HouseFP || !HouseFP.active) return null;
    Fish.fpOn = true;
    const host = $('#fpFishHost');
    if (!host) return null;
    host.hidden = false; // attach 前先让它有尺寸，layout 才不会算成 1x1
    const fish = await Fish.mount('#fpFishHost', { heightRatio: 1, bottom: 0, crop: true }, 'fp');
    if (!fish) return null;
    fish.place(null);
    fish.pause();          // 等 fp3d 第一帧投影到位再开始渲染
    host.hidden = true;
    Fish.fpVisible = false;
    Fish.fpKey = '';
    if (window.HouseFP) HouseFP.setHerMode(true);
    return fish;
  },

  detachFp() {
    Fish.fpOn = false;
    Fish.fpVisible = false;
    Fish.fpKey = '';
    Fish.hideFpHost();
    if (Fish.inst && Fish.host === 'fp') {
      Fish.inst.place(null);
      Fish.inst.detach();
      Fish.host = '';
    }
    if (window.HouseFP) HouseFP.setHerMode(false);
  },

  /* 模型加载失败：回退手绘小人，面板不报错 */
  failFp() {
    Fish.fpOn = false;
    Fish.fpVisible = false;
    Fish.fpKey = '';
    Fish.hideFpHost();
    if (window.HouseFP) HouseFP.setHerMode(false);
  },

  /* fp3d 每帧发来的投影：把模型摆到她的脚底/坐垫位置 */
  placeFp(info) {
    if (Fish.host !== 'fp' || !Fish.inst) return;
    if (!info || !info.visible || !info.ppm) {
      if (Fish.fpVisible) {
        Fish.hideFpHost();
        Fish.inst.place(null);
        Fish.inst.pause(); // 她不在画面里就别空转
      }
      return;
    }
    const sit = info.posture === 'sit';
    const place = {
      x: info.x,
      y: info.y,
      height: Math.max(12, info.ppm * 1.5), // 1.5 米站姿；坐姿按同一比例裁到腰，才不会忽大忽小
      clipBottom: sit ? 0.46 : 0,
      filter: FP_FILTER[info.phase] || '',
    };
    // 固定观察点不会动，投影基本不变：变了才写样式，别每帧都改 CSS
    const key = [place.x, place.y, place.height, place.clipBottom, place.filter].join('|');
    if (key === Fish.fpKey) return;
    Fish.fpKey = key;
    const host = $('#fpFishHost');
    if (host && host.hidden) host.hidden = false;
    if (!Fish.fpVisible) {
      Fish.fpVisible = true;
      Fish.inst.resume();
    }
    Fish.inst.place(place);
  },
};

/* 按光照阶段给她一点色温（只作用在 Live2D 那一层，不整屏滤镜）。
   亮度跟 fp3d 里各时段的曝光对齐，免得夜里她一个人发亮。 */
const FP_FILTER = {
  dawn: 'brightness(0.96) saturate(1.05) sepia(.09)',
  day: '',
  dusk: 'brightness(0.93) saturate(1.08) sepia(.12) hue-rotate(-6deg)',
  night: 'brightness(0.64) saturate(0.88) hue-rotate(-10deg)',
  deep: 'brightness(0.5) saturate(0.78) hue-rotate(-12deg)',
};

/* ────────────────────────────── 启动 ────────────────────────────── */
async function boot() {
  let savedTheme = 'pink';
  let savedFollow = '1';
  try {
    savedTheme = localStorage.getItem(THEME_KEY) || 'pink';
    savedFollow = localStorage.getItem('tidehouse.mouseFollow') || '1';
  } catch (_) { /* 忽略 */ }
  applyTheme(savedTheme, false);
  setMouseFollow(savedFollow !== '0');
  initRig();
  bindUI();
  try {
    await API.init();
  } catch (err) {
    $('#statusLeft').textContent = errText(err);
    toast(errText(err), true);
    return;
  }
  await refresh(true);
  renderStatic();
  startClocks();
  S.pollTimer = setInterval(() => refresh(), 3000);
  document.addEventListener('visibilitychange', () => {
    if (!document.hidden) refresh();
  });
}

function startClocks() {
  clearInterval(S.clockTimer);
  S.clockTimer = setInterval(() => {
    tickClock();
    if (Call.active) {
      $('#callTimer').textContent = fmtCallTime((Date.now() - Call.startedAt) / 1000);
    }
  }, 1000);
  tickClock();
}

function tickClock() {
  const d = new Date();
  $('#clock').textContent = `${pad2(d.getHours())}:${pad2(d.getMinutes())}`;
  if (S.state) {
    $('#date').textContent = `${S.state.day || ''} ${S.state.weekday || ''} · 海边`;
    $('#callClock').textContent = `${pad2(d.getHours())}:${pad2(d.getMinutes())}`;
  } else {
    $('#date').textContent = '连接中…';
  }
}

/* ────────────────────────────── 刷新 ────────────────────────────── */
async function refresh(initial = false) {
  if (S.refreshing) return;
  S.refreshing = true;
  try {
    const data = await API.get('/house/state');
    applyPayload(data, initial);
    S.lastError = 0;
  } catch (err) {
    S.lastError += 1;
    if (S.lastError >= 3 || initial) {
      $('#statusLeft').textContent = `信号不好：${errText(err)}`;
      $('#liveLabel').textContent = '连不上…';
    }
  } finally {
    S.refreshing = false;
  }
}

function applyPayload(data, initial) {
  if (!data || !data.state) return;
  S.payload = data;
  S.state = data.state;
  S.schedule = data.schedule || [];
  S.rooms = data.rooms || [];
  S.places = data.places || [];
  S.roomMap = {};
  S.rooms.forEach((item) => { S.roomMap[item.id] = item; });
  S.placeMap = {};
  S.places.forEach((item) => { S.placeMap[item.id] = item; S.roomMap[item.id] = item; });
  S.media = data.media || { rooms: {}, photo: null };
  S.settings = data.settings || {};
  S.journal = data.journal || [];
  S.photo = data.photo || null;

  renderAll();
  $('#statusLeft').textContent = `已连接 · ${S.plugin || 'fish-house'} · ${data.capabilities && data.capabilities.version ? 'v' + data.capabilities.version : ''}`.trim();
  $('#statusRight').textContent = `画面 ${S.state.clock || ''} · ${S.state.room_name || ''} · 心情 ${Math.round(S.state.mood)} / 体力 ${Math.round(S.state.energy)}`;
  $('#liveLabel').textContent = S.state.outside
    ? `她出门了 · ${S.state.place_name || ''}`
    : `她这会儿在${S.state.room_name || '屋里'}`;
}

function renderAll() {
  renderSchedule();
  renderStatus();
  renderJournal();
  renderPhoto();
}

/* 户型 SVG 已下线：整屋改由 god2d.js 的俯视平面渲染（room id 不变）。 */

/* ────────────────────────────── 日程 ────────────────────────────── */
/* 身体 / 日常 / 自己的事 / 歇会儿：小标签，不抢活动文案 */
const SCH_KIND = { drive: '身体', routine: '日常', agency: '自己的事', rest: '歇会儿' };

function renderSchedule() {
  const list = $('#scheduleList');
  if (!list) return;
  const scroll = list.scrollTop;
  list.textContent = '';
  if (!S.schedule.length) {
    list.append(el('div', 'journal-empty', '今天还没有日程。'));
  }
  S.schedule.forEach((item) => {
    const row = el('div', 'sch-row ' + (item.status || 'future'));
    const kind = SCH_KIND[item.kind] ? item.kind : '';
    row.append(el('span', 'sch-time', item.start || '--:--'));
    row.append(el('span', 'sch-activity', item.activity || '发呆'));
    if (kind) row.append(el('span', 'sch-kind kind-' + kind, SCH_KIND[kind]));
    row.append(el('span', 'sch-room', roomById(item.room).name));
    if (item.why) row.title = `${item.activity || ''} · ${item.why}`;
    else row.title = item.activity || '';
    list.append(row);
  });
  list.scrollTop = scroll || 0;
  const first = list.querySelector('.sch-row.now');
  if (first && !list.dataset.scrolled) {
    list.scrollTop = Math.max(0, first.offsetTop - list.clientHeight / 2);
    list.dataset.scrolled = '1';
  }
  const srcLabel = !S.state ? '--' : ({
    llm: '自己写的',
    manual: '手动调整',
    default: '兜底日程',
  }[S.state.schedule_source] || '默认');
  $('#scheduleSub').textContent = S.state ? `${S.state.weekday || ''} · ${S.schedule.length} 段 · ${srcLabel}` : '--';
  $('#scheduleNote').textContent = S.state && (S.state.note || S.state.theme) ? (S.state.note || `今天是「${S.state.theme}」`) : '';
}

/* 监控卡（房间背景 / Live2D 宿主 / 悬停切换）已下线；Live2D 只在通话里挂载。 */

/* ────────────────────────────── 右栏 ────────────────────────────── */
function renderStatus() {
  const state = S.state;
  if (!state) return;
  $('#statusClock').textContent = state.clock || '--:--';
  $('#activity').textContent = state.activity || '在发呆';
  $('#whereRoom').textContent = state.outside
    ? `${state.place_name || state.room_name} · 外出中`
    : (state.room_name || '');
  $('#whereSince').textContent = fmtDuration(state.elapsed);
  $('#barMood').style.width = clampPct(state.mood) + '%';
  $('#barEnergy').style.width = clampPct(state.energy) + '%';
  $('#barSatiety').style.width = clampPct(state.satiety) + '%';
  $('#valMood').textContent = Math.round(state.mood);
  $('#valEnergy').textContent = Math.round(state.energy);
  $('#valSatiety').textContent = Math.round(state.satiety);
  $('#themeLine').textContent = state.note ? `“${state.note}”` : state.theme ? `今天的主题：${state.theme}` : '';
  const nextEl = $('#nextLine');
  if (nextEl) {
    const parts = String(state.clock || '00:00').split(':').map(Number);
    const nowMin = (parts[0] || 0) * 60 + (parts[1] || 0);
    const next = (S.schedule || []).find((it) => it.status === 'future');
    if (next) {
      const sp = String(next.start || '00:00').split(':').map(Number);
      const mins = Math.max(0, (sp[0] || 0) * 60 + (sp[1] || 0) - nowMin);
      nextEl.textContent = mins > 0 ? `下一件 · ${mins} 分钟后 · ${next.activity}` : `下一件 · ${next.activity}`;
    } else {
      nextEl.textContent = '今天的事都排完了，该睡了';
    }
  }
}

function renderJournal() {
  const box = $('#journal');
  if (!box) return;
  box.textContent = '';
  if (!S.journal.length) {
    box.append(el('div', 'journal-empty', '还没有什么动静。'));
    return;
  }
  S.journal.forEach((item) => {
    const row = el('div', 'journal-item');
    row.append(el('time', '', fmtHM(item.at)));
    row.append(el('span', '', item.text));
    box.append(row);
  });
}

function renderPhoto() {
  const body = $('#photoBody');
  if (!body) return;
  const photo = S.photo;
  if (!photo || !photo.name) {
    body.textContent = '';
    body.append(el('div', 'photo-empty', '还没有照片。点右上角相机，让她拍一张。'));
    return;
  }
  body.textContent = '';
  const img = el('img');
  const version = (S.media.photo && S.media.photo.mtime) || photo.ts || 0;
  img.src = API.url(`/house/image/photo/${photo.name}`, { v: version });
  img.alt = photo.caption || '现场照片';
  img.loading = 'lazy';
  img.addEventListener('click', () => openPhoto(photo));
  body.append(img);
  const cap = el('div', 'photo-cap');
  cap.append(el('span', '', photo.caption || '她拍了一张。'));
  cap.append(el('time', '', `${fmtFull(photo.ts || Date.now() / 1000)} · ${photo.room_name || ''}`));
  const card = $('#photoCard');
  const old = card.querySelector('.photo-cap');
  if (old) old.remove();
  card.append(cap);
}

/* ────────────────────────────── 拍照 ────────────────────────────── */
async function takePhoto() {
  const btn = $('#btnPhoto');
  setBusy(btn, true);
  try {
    await API.post('/house/photo', { hint: '' });
    toast('她举起相机了，千问正在冲洗…');
    S.status = Object.assign({}, S.status, { running: true });
    pollPhoto();
  } catch (err) {
    toast('拍照失败：' + errText(err), true);
  } finally {
    setTimeout(() => setBusy(btn, false), 800);
  }
}

function pollPhoto() {
  clearInterval(S.photoTimer);
  const started = Date.now();
  S.photoTimer = setInterval(async () => {
    try {
      const st = await API.get('/house/photo/status');
      S.status = st;
      if (st.error) {
        clearInterval(S.photoTimer);
        toast('拍照失败：' + st.error, true);
        await refresh();
        return;
      }
      if (!st.running) {
        clearInterval(S.photoTimer);
        await refresh();
        if (st.photo) {
          toast('照片拍好了');
          openPhoto(st.photo);
        }
      } else if (Date.now() - started > 180000) {
        clearInterval(S.photoTimer);
        toast('等了很久还没好，可能服务商排队了。', true);
      }
    } catch (_) { /* 下一轮 */ }
  }, 3000);
}

function openPhoto(photo) {
  const name = photo && (photo.name || (photo.photo && photo.photo.name));
  if (!name) return;
  $('#lightboxImg').src = API.url(`/house/image/photo/${name}`, { v: photo.mtime || photo.ts || Date.now() });
  $('#lightboxCaption').textContent = photo.caption || '';
  openModal('photoModal');
}

/* ────────────────────────────── 弹层基础 ────────────────────────────── */
function openModal(id) {
  const modal = document.getElementById(id);
  if (!modal) return;
  modal.hidden = false;
  document.body.style.overflow = 'hidden';
  if (id === 'scheduleModal') openScheduleEditor();
  if (id === 'settingsModal') fillSettings();
}
function closeModal(id) {
  const modal = document.getElementById(id);
  if (!modal) return;
  modal.hidden = true;
  document.body.style.overflow = '';
}
function closeAllModals() {
  $$('.modal').forEach((m) => { m.hidden = true; });
  document.body.style.overflow = '';
}

/* ────────────────────────────── 日程编辑 ────────────────────────────── */
function openScheduleEditor() {
  const state = S.state || {};
  S.draft = {
    theme: state.theme || '',
    note: state.note || '',
    items: S.schedule.map((item) => ({
      start: item.start, end: item.end, room: item.room, pose: item.pose, activity: item.activity,
      kind: item.kind || '', why: item.why || '',
    })),
  };
  $('#schTheme').value = S.draft.theme;
  $('#schNote').value = S.draft.note;
  renderDraft();
}

function renderDraft() {
  const box = $('#schEditor');
  if (!box || !S.draft) return;
  box.textContent = '';
  S.draft.items.forEach((item, index) => {
    const row = el('div', 'sch-edit-row');
    row.dataset.index = String(index);
    const start = el('input');
    start.value = item.start;
    start.placeholder = '07:00';
    start.maxLength = 5;
    start.dataset.key = 'start';
    const end = el('input');
    end.value = item.end;
    end.placeholder = '08:00';
    end.maxLength = 5;
    end.dataset.key = 'end';
    const roomSel = el('select');
    roomSel.dataset.key = 'room';
    S.rooms.forEach((room) => {
      const opt = el('option', '', room.name);
      opt.value = room.id;
      roomSel.append(opt);
    });
    if (S.places.length) {
      const group = el('optgroup');
      group.label = '出门去';
      S.places.forEach((place) => {
        const opt = el('option', '', '出门 · ' + place.name);
        opt.value = place.id;
        group.append(opt);
      });
      roomSel.append(group);
    }
    roomSel.value = item.room;
    const poseSel = el('select');
    poseSel.dataset.key = 'pose';
    fillPoseOptions(poseSel, item.room, item.pose);
    const activity = el('input', 'activity');
    activity.value = item.activity || '';
    activity.placeholder = '她在做什么';
    activity.dataset.key = 'activity';
    const del = el('button', 'del', '✕');
    del.type = 'button';
    del.title = '删掉这段';
    del.addEventListener('click', () => {
      S.draft.items.splice(index, 1);
      renderDraft();
    });
    row.append(start, end, roomSel, poseSel, activity, del);
    box.append(row);
  });
}

function fillPoseOptions(select, roomId, current) {
  select.textContent = '';
  const room = roomById(roomId);
  (room.poses || ['idle']).forEach((pose) => {
    const opt = el('option', '', pose);
    opt.value = pose;
    select.append(opt);
  });
  if (current && !Array.from(select.options).some((o) => o.value === current)) {
    const opt = el('option', '', current);
    opt.value = current;
    select.append(opt);
  }
  select.value = current || (room.poses && room.poses[0]) || '';
}

function syncDraftFromInputs() {
  if (!S.draft) return;
  $$('.sch-edit-row').forEach((row) => {
    const index = Number(row.dataset.index);
    const item = S.draft.items[index];
    if (!item) return;
    $$('[data-key]', row).forEach((input) => { item[input.dataset.key] = input.value; });
  });
}

async function saveSchedule() {
  syncDraftFromInputs();
  const btn = $('#btnSaveSchedule');
  setBusy(btn, true);
  try {
    await API.post('/house/schedule', {
      theme: $('#schTheme').value,
      note: $('#schNote').value,
      items: S.draft.items,
    });
    closeModal('scheduleModal');
    await refresh();
    toast('日程改好了，她照着过。');
  } catch (err) {
    toast('保存失败：' + errText(err), true);
  } finally {
    setBusy(btn, false);
  }
}

async function regenSchedule() {
  const btn = $('#btnRegenSchedule');
  setBusy(btn, true);
  try {
    const data = await API.post('/house/schedule/generate', {});
    S.draft = {
      theme: data.theme || '',
      note: data.note || '',
      items: (data.items || []).map((item) => ({
        start: item.start, end: item.end, room: item.room, pose: item.pose, activity: item.activity,
        kind: item.kind || '', why: item.why || '',
      })),
    };
    $('#schTheme').value = S.draft.theme;
    $('#schNote').value = S.draft.note;
    renderDraft();
    toast('她重新写了一份日程。');
  } catch (err) {
    toast('重写失败：' + errText(err), true);
  } finally {
    setBusy(btn, false);
  }
}

/* ────────────────────────────── 设置 ────────────────────────────── */
function fillSettings() {
  const s = S.settings || {};
  $('#setAutoSchedule').checked = !!s.auto_schedule;
  $('#setVoice').checked = !!s.voice_enabled;
  $('#setMouseFollow').checked = !!S.mouseFollow;
  $('#setAutoSelfie').checked = !!s.auto_selfie;
  $('#setPushSelfie').checked = !!s.push_selfie;
  $('#setPitch').value = s.voice_pitch || 1.35;
  $('#setRate').value = s.voice_rate || 1.08;
  $('#setPersonaExtra').value = s.persona_extra || '';
  $('#setPhotoStyle').value = s.photo_style || '';
  $('#setTtsVoice').value = s.tts_voice || '';
  $('#setChatTts').checked = !!s.chat_tts;
  $('#setSelfieOn').checked = !!(s.selfie_enabled || s.auto_selfie);
  if ($('#setCallFollow')) $('#setCallFollow').checked = s.call_mouse_follow !== false;
  $('#setSelfieHours').value = s.selfie_hours || '09:00-22:30';
  $('#setSelfieDaily').value = s.selfie_daily || 3;
  $('#setSelfieMin').value = s.selfie_min_gap || 90;
  $('#setSelfieMax').value = s.selfie_max_gap || 240;
  $('#setCallRefuse').value = s.call_refuse_chance ?? 32;
  $('#setCallDelay').value = s.call_delay_chance ?? 55;
  $('#setCallCamOff').value = s.call_camera_off_chance ?? 30;
  $('#setEventChance').value = s.event_chance ?? 22;
  $('#setPokeOn').checked = !!s.poke_enabled;
  $('#setPokeCooldown').value = s.poke_cooldown || 2700;
  $('#setPokeQq').checked = !!s.poke_push_qq;
  $('#setDndOn').checked = !!s.dnd_enabled;
  $('#setDndStart').value = s.dnd_start || '23:00';
  $('#setDndEnd').value = s.dnd_end || '07:30';
  $('#setDndApps').value = s.dnd_apps || '';
  $('#setImageProviders').value = s.image_providers_json || '';
  $('#setAudioProviders').value = s.audio_providers_json || '';
  $('#setScreenShare').checked = !!s.screen_share_enabled;
  $('#setShareQq').checked = !!s.share_to_qq;
  const caps = (S.payload && S.payload.capabilities) || {};
  const providers = (S.payload && S.payload.providers) || {};
  const box = $('#providerBox');
  box.textContent = '';
  box.append(el('div', '', `生图服务商：${providers.count || 0} 个${providers.names && providers.names.length ? '（' + providers.names.join(' / ') + '）' : ''}`));
  box.append(el('div', '', `大模型：${caps.llm ? '可用' : '没找到，日程和通话会走兜底'}`));
  box.append(el('div', '', `照片尺寸：${caps.photo_size || '1024*1024'}`));
  if (providers.errors && providers.errors.length) {
    box.append(el('div', 'err', '提示：' + providers.errors.join('；')));
  }
  if (!providers.count) {
    box.append(el('div', 'err', '还没配生图 key，可以在插件配置里填 providers_json，或沿用之前生图插件的配置。'));
  }
}

async function saveSettings() {
  const btn = $('#btnSaveSettings');
  setBusy(btn, true);
  try {
    const data = await API.post('/house/settings', {
      auto_schedule: $('#setAutoSchedule').checked,
      auto_background: $('#setAutoBg') ? $('#setAutoBg').checked : !!((S.settings || {}).auto_background),
      voice_enabled: $('#setVoice').checked,
      voice_pitch: Number($('#setPitch').value) || 1.35,
      voice_rate: Number($('#setRate').value) || 1.08,
      auto_selfie: $('#setAutoSelfie').checked,
      push_selfie: $('#setPushSelfie').checked,
      persona_extra: $('#setPersonaExtra').value,
      photo_style: $('#setPhotoStyle').value,
      tts_voice: $('#setTtsVoice').value.trim(),
      chat_tts: $('#setChatTts').checked,
      selfie_enabled: $('#setSelfieOn').checked,
      call_mouse_follow: $('#setCallFollow') ? $('#setCallFollow').checked : true,
      auto_selfie: $('#setSelfieOn').checked,
      selfie_hours: $('#setSelfieHours').value.trim(),
      selfie_daily: Number($('#setSelfieDaily').value) || 3,
      selfie_min_gap: Number($('#setSelfieMin').value) || 90,
      selfie_max_gap: Number($('#setSelfieMax').value) || 240,
      call_refuse_chance: Number($('#setCallRefuse').value) || 0,
      call_delay_chance: Number($('#setCallDelay').value) || 0,
      call_camera_off_chance: Number($('#setCallCamOff').value) || 0,
      event_chance: Number($('#setEventChance').value) || 0,
      poke_enabled: $('#setPokeOn').checked,
      poke_cooldown: Number($('#setPokeCooldown').value) || 2700,
      poke_push_qq: $('#setPokeQq').checked,
      dnd_enabled: $('#setDndOn').checked,
      dnd_start: $('#setDndStart').value.trim(),
      dnd_end: $('#setDndEnd').value.trim(),
      dnd_apps: $('#setDndApps').value.trim(),
      image_providers_json: $('#setImageProviders').value.trim(),
      audio_providers_json: $('#setAudioProviders').value.trim(),
      screen_share_enabled: $('#setScreenShare').checked,
      share_to_qq: $('#setShareQq').checked,
    });
    S.settings = data.settings || S.settings;
    setMouseFollow($('#setMouseFollow').checked);
    closeModal('settingsModal');
    await refresh();
    toast('设置保存好了');
  } catch (err) {
    toast('保存失败：' + errText(err), true);
  } finally {
    setBusy(btn, false);
  }
}

/* ────────────────────────────── 视频通话 ────────────────────────────── */
const Call = {
  active: false,
  client: '',
  startedAt: 0,
  stream: null,
  audioCtx: null,
  analyser: null,
  micRaf: 0,
  recog: null,
  recognizing: false,
  speaking: false,
  micOn: false,
  camOn: false,
  canCam: false,
  canMic: false,
  canSR: false,
  busy: false,
  autoListen: true,
  history: [],
  bgRoom: '',
  noteTimer: 0,
  audioCtx: null,
  audioSrc: null,
  audioAbort: null,
  speakSeq: 0,
};

function callSupported() {
  return !!(navigator.mediaDevices && typeof navigator.mediaDevices.getUserMedia === 'function');
}

async function openCall() {
  if (Call.active) return;
  if (!S.state) { toast('还没连上小屋，稍等。', true); return; }
  Call.active = true;
  ensureCallAudio();
  Call.client = 'web-' + Math.random().toString(36).slice(2, 10);
  Call.startedAt = Date.now();
  Call.history = [];
  Call.busy = false;
  Call.micOn = false;
  Call.camOn = false;
  Call.canCam = callSupported();
  Call.canSR = !!(window.SpeechRecognition || window.webkitSpeechRecognition);
  Call.canMic = !!(callSupported() && Call.canSR);
  $('#callLayer').hidden = false;
  if (window.HouseGod) window.HouseGod.show(false);
  if (window.HouseFP) window.HouseFP.setVisible(false);
  // 通话优先：模型搬到通话层，第一人称那边先收起（同一个实例，不允许两个模型同时渲染）
  Fish.hideFpHost();
  Fish.fpVisible = false;
  document.body.style.overflow = 'hidden';
  $('#transcript').textContent = '';
  $('#callSubtitle').classList.remove('show');
  $('#callText').value = '';
  $('#callTimer').textContent = '00:00';
  $('#callRoom').textContent = S.state.room_name;
  $('#callNote').textContent = '';
  $('#callNote').innerHTML = '';
  updateCallBg(true);
  renderCallFish();
  addSys('正在接通…');
  updateCallButtons();
  setCallBusy(true);

  // 设备授权可能弹窗等待很久，不能挡着接通；先连上，再异步补设备。
  syncCallMedia(true).catch(() => {});
  try {
    const data = await API.post('/house/call/start', {
      client: Call.client,
      devices: { camera: Call.camOn, mic: Call.micOn },
    });
    updateCallState(data.state);
    if (data.refused) {
      setCallBusy(false);
      addSys(data.reply || '她这会儿不方便接。');
      showSubtitle(data.reply || '等会儿再打给你。');
      toast(data.reply || '她这会儿不方便接。');
      const wait = Number(data.retry_after || 0);
      setTimeout(() => endCall(false), 2600);
      if (wait > 0) {
        $('#callNote').textContent = `她说 ${wait} 秒后回拨…`;
        setTimeout(() => { if (!Call.active) openCall(); }, Math.max(5, wait) * 1000);
      }
      return;
    }
    Call.camOff = !!data.camera_off;
    if (data.camera_off) {
      $('#callVideo').classList.add('cam-off');
      $('#callLayer').classList.add('cam-off');
      $('#callCamOff').hidden = false;
      const bg = $('#callBg');
      if (bg) { bg.style.backgroundImage = ''; bg.classList.remove('on'); }
    } else {
      $('#callVideo').classList.remove('cam-off');
      $('#callLayer').classList.remove('cam-off');
      $('#callCamOff').hidden = true;
      updateCallBg(true);
    }
    if (data.media) {
      S.media = Object.assign({}, S.media, data.media);
      updateCallBg(true);
      renderCallFish();
    }
    setCallBusy(false);
    const greeting = data.greeting || {};
    if (greeting.reply) {
      addBubble('fish', greeting.reply);
      showSubtitle(greeting.reply);
      applyCallMotion(greeting.motion, greeting.expression, greeting.gaze);
      speakCall(greeting.reply);
    }
    addSys('已接通 · 直接说话或打字都行');
    Call.history.push({ role: 'assistant', text: greeting.reply || '' });
    clearInterval(S.callPoll);
    S.callPoll = setInterval(callPoll, 8000);
  } catch (err) {
    setCallBusy(false);
    toast('通话没接通：' + errText(err), true);
    endCall(false);
    return;
  }
}

function setCallBusy(busy) {
  Call.busy = !!busy;
  $('#btnSend').disabled = busy;
  $('#callText').disabled = busy;
  $('#btnPushTalk').disabled = busy;
  if (busy) $('#btnSend').classList.add('busy');
  else $('#btnSend').classList.remove('busy');
}

function updateCallButtons() {
  const micBtn = $('#btnMic');
  const camBtn = $('#btnCam');
  micBtn.disabled = !Call.canMic;
  camBtn.disabled = !Call.canCam;
  micBtn.classList.toggle('off', !Call.canMic || !Call.micOn);
  camBtn.classList.toggle('off', !Call.canCam || !Call.camOn);
  micBtn.title = Call.canMic ? (Call.micOn ? '关掉麦克风' : '打开麦克风') : '这个环境用不了麦克风';
  camBtn.title = Call.canCam ? (Call.camOn ? '关掉摄像头' : '打开摄像头') : '这个环境用不了摄像头';
  $('#btnPushTalk').disabled = !Call.canMic;
  const note = [];
  if (!window.isSecureContext && !callSupported()) {
    note.push('当前面板是 HTTP 访问，浏览器只在 HTTPS 或 localhost 下给摄像头/麦克风；先打字聊，或换 HTTPS 打开。');
  } else if (!Call.canCam) {
    note.push('摄像头不可用：面板里的页面拿不到摄像头权限，点顶栏 ⤢ 用新窗口打开。');
  } else if (!Call.camOn) {
    note.push('摄像头已关。');
  }
  if (!Call.canSR) note.push('这个浏览器不支持语音识别，麦克风先禁用，用打字聊。');
  else if (!Call.micOn && Call.canMic) note.push('麦克风已关，只能打字。');
  if (note.length) $('#callNote').textContent = note.join(' ');
  else if (!$('#callNote').dataset.keep) $('#callNote').textContent = '按住说话，或者说一句就停；她说话时会自动闭麦。';
}

async function syncCallMedia(initial = false) {
  if (!Call.canCam && !Call.canMic) { updateCallButtons(); return; }
  const wantCam = initial ? Call.canCam : Call.camOn;
  const wantMic = initial ? Call.canMic : Call.micOn;
  try {
    await acquire({ video: wantCam, audio: wantMic });
  } catch (err) {
    console.warn('[fish-house] 取设备失败', err);
    const timedOut = err && err.message === '请求超时';
    if (!timedOut && wantCam && wantMic) {
      try { await acquire({ video: false, audio: true }); } catch (_) { /* ignore */ }
      if (!Call.stream || !Call.stream.getAudioTracks().length) {
        try { await acquire({ video: true, audio: false }); } catch (_) { /* ignore */ }
      }
    }
  }
  const videoTracks = Call.stream ? Call.stream.getVideoTracks() : [];
  const audioTracks = Call.stream ? Call.stream.getAudioTracks() : [];
  Call.camOn = videoTracks.length > 0;
  Call.micOn = audioTracks.length > 0;
  if (!Call.micOn) Call.canMic = false;
  if (!Call.camOn && initial) Call.canCam = false;
  $('#pip').classList.toggle('off', !Call.camOn);
  updateCallButtons();
  updateMicLevel();
  if (Call.micOn) startListening();
}

async function acquire(constraints) {
  if (!constraints.video && !constraints.audio) {
    stopStream();
    return;
  }
  const stream = await withTimeout(navigator.mediaDevices.getUserMedia({
    video: constraints.video ? { width: { ideal: 1280 }, height: { ideal: 720 }, facingMode: 'user' } : false,
    audio: constraints.audio ? { echoCancellation: true, noiseSuppression: true, autoGainControl: true } : false,
  }), 8000);
  if (Call.stream) Call.stream.getTracks().forEach((track) => track.stop());
  Call.stream = stream;
  $('#selfVideo').srcObject = stream;
}

function stopStream() {
  if (Call.stream) {
    Call.stream.getTracks().forEach((track) => track.stop());
    Call.stream = null;
  }
  $('#selfVideo').srcObject = null;
  clearInterval(Call.micRaf);
  if (Call.audioCtx) {
    try { Call.audioCtx.close(); } catch (_) { /* ignore */ }
    Call.audioCtx = null;
  }
}

function stopTrackKind(kind) {
  if (!Call.stream) return false;
  const tracks = kind === 'video' ? Call.stream.getVideoTracks() : Call.stream.getAudioTracks();
  if (!tracks.length) return false;
  tracks.forEach((track) => { track.stop(); Call.stream.removeTrack(track); });
  return true;
}

async function toggleMic() {
  if (!Call.canMic) { toast('这个环境用不了麦克风。', true); return; }
  if (Call.micOn) {
    Call.micOn = false;
    stopListening();
    stopTrackKind('audio');
    $('#pipMic').classList.add('off');
    updateCallButtons();
    return;
  }
  try {
    const stream = await navigator.mediaDevices.getUserMedia({ audio: { echoCancellation: true, noiseSuppression: true } });
    const track = stream.getAudioTracks()[0];
    if (!Call.stream) Call.stream = new MediaStream();
    Call.stream.addTrack(track);
    Call.micOn = true;
    $('#pipMic').classList.remove('off');
    updateCallButtons();
    updateMicLevel();
    startListening();
  } catch (err) {
    toast('麦克风打不开：' + errText(err), true);
    Call.canMic = false;
    updateCallButtons();
  }
}

async function toggleCam() {
  if (!Call.canCam) { toast('这个环境用不了摄像头。', true); return; }
  if (Call.camOn) {
    Call.camOn = false;
    stopTrackKind('video');
    $('#pip').classList.add('off');
    updateCallButtons();
    return;
  }
  try {
    const stream = await navigator.mediaDevices.getUserMedia({ video: { width: { ideal: 1280 }, height: { ideal: 720 } } });
    const track = stream.getVideoTracks()[0];
    if (!Call.stream) Call.stream = new MediaStream();
    Call.stream.addTrack(track);
    $('#selfVideo').srcObject = Call.stream;
    Call.camOn = true;
    $('#pip').classList.remove('off');
    updateCallButtons();
  } catch (err) {
    toast('摄像头打不开：' + errText(err), true);
    Call.canCam = false;
    updateCallButtons();
  }
}

function updateMicLevel() {
  clearInterval(Call.micRaf);
  if (!Call.stream || !Call.micOn) return;
  const audioTracks = Call.stream.getAudioTracks();
  if (!audioTracks.length) return;
  try {
    const Ctx = window.AudioContext || window.webkitAudioContext;
    if (!Ctx) return;
    if (!Call.audioCtx) Call.audioCtx = new Ctx();
    if (Call.audioCtx.state === 'suspended') Call.audioCtx.resume();
    const source = Call.audioCtx.createMediaStreamSource(new MediaStream([audioTracks[0]]));
    const analyser = Call.audioCtx.createAnalyser();
    analyser.fftSize = 512;
    source.connect(analyser);
    Call.analyser = analyser;
    const buf = new Uint8Array(analyser.fftSize);
    Call.micRaf = setInterval(() => {
      if (!Call.analyser) return;
      Call.analyser.getByteTimeDomainData(buf);
      let sum = 0;
      for (let i = 0; i < buf.length; i += 1) {
        const v = (buf[i] - 128) / 128;
        sum += v * v;
      }
      const rms = Math.sqrt(sum / buf.length);
      $('#pipMic').classList.toggle('loud', rms > 0.08);
    }, 180);
  } catch (_) { /* 没有 WebAudio 就只显示开关状态 */ }
}

function ensureRecognizer() {
  if (Call.recog || !Call.canSR) return Call.recog;
  const SR = window.SpeechRecognition || window.webkitSpeechRecognition;
  const recog = new SR();
  recog.lang = 'zh-CN';
  recog.interimResults = true;
  recog.continuous = false;
  recog.maxAlternatives = 1;
  recog.onstart = () => { Call.recognizing = true; };
  recog.onresult = (event) => {
    let interim = '';
    let final = '';
    for (let i = event.resultIndex; i < event.results.length; i += 1) {
      const result = event.results[i];
      if (result.isFinal) final += result[0].transcript;
      else interim += result[0].transcript;
    }
    if (interim) setCallNote('听到：' + interim);
    if (final.trim()) {
      setCallNote('听到了。');
      sendCallText(final.trim());
    }
  };
  recog.onend = () => {
    Call.recognizing = false;
    if (Call.active && Call.micOn && Call.autoListen && !Call.speaking) {
      setTimeout(() => startListening(), 300);
    }
  };
  recog.onerror = (event) => {
    Call.recognizing = false;
    if (event.error === 'not-allowed' || event.error === 'service-not-allowed') {
      Call.canMic = false;
      Call.micOn = false;
      updateCallButtons();
      setCallNote('麦克风权限被拒了，只能用打字。');
    } else if (event.error === 'no-speech' || event.error === 'aborted') {
      /* 正常，忽略 */
    } else {
      setCallNote('语音识别出了点问题：' + event.error);
    }
  };
  Call.recog = recog;
  return recog;
}

function startListening() {
  if (!Call.active || !Call.micOn || Call.speaking) return;
  const recog = ensureRecognizer();
  if (!recog || Call.recognizing) return;
  try {
    recog.start();
  } catch (_) { /* 已经在跑了 */ }
}

function stopListening() {
  if (Call.recog && Call.recognizing) {
    try { Call.recog.stop(); } catch (_) { /* ignore */ }
  }
  Call.recognizing = false;
}

function setCallNote(text) {
  if (!text) return;
  const note = $('#callNote');
  note.textContent = text;
  note.dataset.keep = '1';
  clearTimeout(Call.noteTimer);
  Call.noteTimer = setTimeout(() => {
    delete note.dataset.keep;
    updateCallButtons();
  }, 5000);
}

/* ── 通话画面 ── */
function updateCallState(state) {
  if (!state) return;
  S.state = state;
  $('#callRoom').textContent = state.room_name;
  updateCallBg();
  renderCallFish();
  renderStatus();
}

function updateCallBg(force = false) {
  if (!S.state) return;
  if (Call.camOff) {
    const bg0 = $('#callBg');
    if (bg0) { bg0.style.backgroundImage = ''; bg0.classList.remove('on'); }
    return;
  }
  const rid = S.state.room;
  Call.bgRoom = rid;
  setCallBg($('#callBg'), 'room', rid);
  if (!versionOf('room', rid)) {
    Call.bgAsked = Call.bgAsked || {};
    const last = Call.bgAsked[rid] || 0;
    if (force || Date.now() - last > 120000) {
      Call.bgAsked[rid] = Date.now();
      API.post(`/house/room/${rid}/generate`, {}).catch(() => {});
    }
  }
}

function renderCallFish() {
  if (!S.state || !Call.active) return;
  Fish.mount('#callFishHost', { heightRatio: 1.3, bottom: -0.35, crop: false }, 'call');
}

/* 后端给的 motion/expression/gaze 直接转给渲染层 */
function applyCallMotion(motion, expression, gaze) {
  const fish = Fish.inst;
  if (!fish) return;
  if (gaze) fish.gaze(gaze);
  if (expression) fish.expression(expression);
  if (motion && motion !== 'idle') fish.play(motion);
}

function showSubtitle(text) {
  const node = $('#callSubtitle');
  node.textContent = text || '';
  node.classList.toggle('show', !!text);
}

function addBubble(who, text) {
  const box = $('#transcript');
  if (!box) return;
  const bubble = el('div', 'bubble ' + who, text);
  box.append(bubble);
  while (box.childElementCount > 40) box.firstElementChild.remove();
  box.scrollTop = box.scrollHeight;
}

function addSys(text) { addBubble('sys', text); }

async function sendCallText(text) {
  const clean = String(text || '').trim();
  if (!clean || !Call.active || Call.busy) return;
  Call.busy = true;
  setCallBusy(true);
  addBubble('me', clean);
  $('#callText').value = '';
  showSubtitle('');
  try {
    const data = await API.post('/house/call/turn', { client: Call.client, text: clean });
    const reply = data.reply || {};
    if (reply.reply) {
      addBubble('fish', reply.reply);
      showSubtitle(reply.reply);
      applyCallMotion(reply.motion, reply.expression, reply.gaze);
      speakCall(reply.reply);
    }
    if (data.state) updateCallState(data.state);
    Call.history.push({ role: 'user', text: clean }, { role: 'assistant', text: reply.reply || '' });
  } catch (err) {
    addSys('（信号断了：' + errText(err) + '）');
    toast(errText(err), true);
  } finally {
    Call.busy = false;
    setCallBusy(false);
  }
}

async function callPoll() {
  if (!Call.active) return;
  try {
    const data = await API.get('/house/state');
    if (!data || !data.state) return;
    const prevRoom = S.state ? S.state.room : '';
    S.payload = data;
    S.media = data.media || S.media;
    S.state = data.state;
    if (data.state.room !== prevRoom) {
      addSys(`她走到了${data.state.room_name}`);
    }
    updateCallBg();
    $('#callRoom').textContent = data.state.room_name;
    renderStatus();
  } catch (_) { /* 下一轮 */ }
}

function callAudioSupported() {
  return !!(window.AudioContext || window.webkitAudioContext);
}

/* 在通话按钮的手势里创建/唤醒 AudioContext，避免自动播放被浏览器拦 */
function ensureCallAudio() {
  if (!callAudioSupported()) return null;
  if (!Call.audioCtx) {
    try { Call.audioCtx = new (window.AudioContext || window.webkitAudioContext)(); } catch (_) { Call.audioCtx = null; }
  }
  if (Call.audioCtx && Call.audioCtx.state === 'suspended') {
    try { Call.audioCtx.resume().catch(() => {}); } catch (_) { /* ignore */ }
  }
  return Call.audioCtx;
}

/* 一次回复只播一条：新语音开始前把上一条和浏览器朗读都停掉，杜绝双声 */
function stopCallAudio() {
  Call.speakSeq += 1;
  if (Call.audioAbort) { try { Call.audioAbort.abort(); } catch (_) { /* ignore */ } Call.audioAbort = null; }
  if (Call.audioSrc) { try { Call.audioSrc.onended = null; Call.audioSrc.stop(); } catch (_) { /* ignore */ } Call.audioSrc = null; }
  if ('speechSynthesis' in window) { try { window.speechSynthesis.cancel(); } catch (_) { /* ignore */ } }
  Call.speaking = false;
}

function callSpeakBegin() {
  Call.speaking = true;
  if (Fish.inst) Fish.inst.setSpeaking(true);
  stopListening();
}

function callSpeakEnd(seq) {
  if (seq != null && seq !== Call.speakSeq) return;
  Call.speaking = false;
  if (Fish.inst) Fish.inst.setSpeaking(false);
  if (Call.micOn) startListening();
}

function b64ToBuf(b64) {
  const bin = atob(String(b64 || ''));
  const buf = new Uint8Array(bin.length);
  for (let i = 0; i < bin.length; i++) buf[i] = bin.charCodeAt(i);
  return buf.buffer;
}

function speakBrowser(text, seq) {
  if (!('speechSynthesis' in window)) { callSpeakEnd(seq); return; }
  try {
    window.speechSynthesis.cancel();
    const utter = new SpeechSynthesisUtterance(text);
    utter.lang = 'zh-CN';
    utter.pitch = Number(S.settings.voice_pitch) || 1.35;
    utter.rate = Number(S.settings.voice_rate) || 1.08;
    const voices = window.speechSynthesis.getVoices();
    const zh = voices.filter((v) => /zh|Chinese|中文/i.test(v.lang + ' ' + v.name));
    const preferred = zh.find((v) => /Xiaoxiao|Yaoyao|Huihui|Tingting|Mei|Female|女/i.test(v.name));
    if (preferred) utter.voice = preferred;
    else if (zh.length) utter.voice = zh[0];
    utter.onend = () => callSpeakEnd(seq);
    utter.onerror = () => callSpeakEnd(seq);
    window.speechSynthesis.speak(utter);
  } catch (_) {
    callSpeakEnd(seq);
  }
}

/* 通话朗读：文字/字幕先出，音频走 /house/chat/tts（服务器 feiyu 音色优先） */
function speakCall(text) {
  if (!Call.active || !S.settings.voice_enabled) return;
  const plain = String(text || '').replace(/[（(][^）)]{0,60}[）)]/g, '').trim();
  if (!plain) return;
  stopCallAudio();
  const seq = Call.speakSeq;
  callSpeakBegin();
  const wait = Math.max(5, Number(S.settings.call_voice_wait) || 45);
  let timer = 0;
  const finish = (fallback) => {
    if (timer) clearTimeout(timer);
    timer = 0;
    if (!Call.active || seq !== Call.speakSeq) return;
    if (fallback === 'browser') speakBrowser(plain, seq);
    else callSpeakEnd(seq);
  };
  const timeout = new Promise((_, reject) => {
    timer = setTimeout(() => reject(new Error('tts timeout')), (wait + 3) * 1000);
  });
  // 走 API.post，页面在面板里时能借 bridge 鉴权；直连/失败都按兜底处理
  const request = API.post('/house/chat/tts', { text: plain, voice: String(S.settings.tts_voice || '') });
  Promise.race([request, timeout]).then(async (data) => {
    if (!data || !data.audio) throw new Error((data && (data.error || data.message)) || '没有音频');
    if (!Call.active || seq !== Call.speakSeq) return;
    const ctx = ensureCallAudio();
    if (!ctx) throw new Error('浏览器不支持 WebAudio');
    const buf = await new Promise((resolve, reject) => {
      try { ctx.decodeAudioData(b64ToBuf(data.audio), resolve, reject); } catch (e) { reject(e); }
    });
    if (!Call.active || seq !== Call.speakSeq) return;
    if (timer) clearTimeout(timer);
    timer = 0;
    const src = ctx.createBufferSource();
    src.buffer = buf;
    src.connect(ctx.destination);
    src.onended = () => { if (seq === Call.speakSeq) callSpeakEnd(seq); };
    Call.audioSrc = src;
    src.start();
  }).catch(() => {
    const fb = String(S.settings.call_voice_fallback || 'browser').toLowerCase();
    finish(fb === 'off' ? 'off' : 'browser');
  });
}

function endCall(send = true) {
  if (!Call.active) return;
  const seconds = Math.round((Date.now() - Call.startedAt) / 1000);
  Call.active = false;
  clearInterval(S.callPoll);
  stopListening();
  stopCallAudio();
  if (Call.audioCtx) { try { Call.audioCtx.close(); } catch (_) { /* ignore */ } Call.audioCtx = null; }
  if ('speechSynthesis' in window) window.speechSynthesis.cancel();
  stopStream();
  if (Fish.inst) { Fish.inst.setSpeaking(false); Fish.inst.stop(); Fish.inst.clearLook(); }
  $('#callLayer').hidden = true;
  if (window.HouseGod) window.HouseGod.show(true);
  if (window.HouseFP) window.HouseFP.setVisible(true);
  // 挂断后如果还站在第一人称里，把同一个模型搬回叠加层；否则保持通话布局
  if (window.HouseFP && HouseFP.active) Fish.mountFp();
  else Fish.detachFp();
  document.body.style.overflow = '';
  $('#callSubtitle').classList.remove('show');
  $('#pip').classList.add('off');
  if (send) {
    API.post('/house/call/end', { client: Call.client, seconds }).catch(() => {});
    toast('通话结束');
    refresh();
  }
}

/* ────────────────────────────── 事件绑定 ────────────────────────────── */
function bindUI() {
  $('#btnSchedule').addEventListener('click', () => openModal('scheduleModal'));
  $('#btnEditSchedule').addEventListener('click', () => openModal('scheduleModal'));
  $('#btnSettings').addEventListener('click', () => openModal('settingsModal'));
  $('#btnWindow').addEventListener('click', () => {
    window.open(location.href, '_blank', 'noopener');
  });
  $('#btnCall').addEventListener('click', openCall);
  $$('#themeSwitch [data-theme-btn]').forEach((btn) => {
    btn.addEventListener('click', () => applyTheme(btn.dataset.themeBtn));
  });
  $('#btnPhoto').addEventListener('click', takePhoto);
  $('#btnPhotoCard').addEventListener('click', takePhoto);
  $('#btnAddRow').addEventListener('click', () => {
    syncDraftFromInputs();
    const last = S.draft.items[S.draft.items.length - 1];
    S.draft.items.push({
      start: last ? last.end : '08:00', end: last ? last.end : '09:00',
      room: last ? last.room : 'living', pose: last ? last.pose : 'sit', activity: '发一会儿呆',
    });
    renderDraft();
  });
  $('#btnRegenSchedule').addEventListener('click', regenSchedule);
  $('#btnSaveSchedule').addEventListener('click', saveSchedule);
  $('#btnSaveSettings').addEventListener('click', saveSettings);
  $('#btnRefreshState').addEventListener('click', async () => {
    await refresh();
    fillSettings();
    toast('状态刷新了');
  });
  $('#btnCallClose').addEventListener('click', () => endCall(true));
  $('#btnHangup').addEventListener('click', () => endCall(true));
  $('#btnMic').addEventListener('click', toggleMic);
  $('#btnCam').addEventListener('click', toggleCam);
  $('#btnSend').addEventListener('click', () => sendCallText($('#callText').value));
  $('#callText').addEventListener('keydown', (event) => {
    if (event.key === 'Enter' && !event.shiftKey) {
      event.preventDefault();
      sendCallText(event.target.value);
    }
  });
  const push = $('#btnPushTalk');
  push.addEventListener('pointerdown', async (event) => {
    event.preventDefault();
    if (!Call.active) return;
    if (!Call.canMic) { toast('这个环境用不了麦克风，用打字吧。', true); return; }
    if (!Call.micOn) await toggleMic();
    if (!Call.micOn) return;
    push.classList.add('busy');
    startListening();
  });
  const stopPush = () => {
    push.classList.remove('busy');
    stopListening();
  };
  push.addEventListener('pointerup', stopPush);
  push.addEventListener('pointerleave', stopPush);
  push.addEventListener('pointercancel', stopPush);
  $('#callLayer').addEventListener('click', (event) => {
    if (event.target.id === 'callLayer') endCall(true);
  });
  const callStage = $('#callVideo');
  if (callStage) {
    callStage.addEventListener('pointermove', (event) => {
      if (!Fish.inst || S.settings.call_mouse_follow === false) return;
      const r = callStage.getBoundingClientRect();
      if (!r.width || !r.height) return;
      Fish.inst.lookAt(
        ((event.clientX - r.left) / r.width - 0.5) * 2,
        ((event.clientY - r.top) / r.height - 0.5) * 2,
      );
    }, { passive: true });
    callStage.addEventListener('pointerleave', () => {
      if (Fish.inst) Fish.inst.clearLook();
    });
  }

  $$('[data-close]').forEach((btn) => {
    btn.addEventListener('click', () => closeModal(btn.dataset.close));
  });
  $$('.modal').forEach((modal) => {
    modal.addEventListener('click', (event) => {
      if (event.target === modal) closeModal(modal.id);
    });
  });
  document.addEventListener('keydown', (event) => {
    if (event.key === 'Escape') {
      if (!$('#callLayer').hidden) endCall(true);
      else closeAllModals();
    }
  });
  $('#schEditor').addEventListener('change', (event) => {
    const row = event.target.closest('.sch-edit-row');
    if (!row || !S.draft) return;
    const index = Number(row.dataset.index);
    const item = S.draft.items[index];
    if (!item) return;
    const key = event.target.dataset.key;
    if (key) item[key] = event.target.value;
    if (key === 'room') {
      fillPoseOptions($('[data-key="pose"]', row), item.room, '');
      item.pose = $('[data-key="pose"]', row).value;
    }
  });
  $('#schEditor').addEventListener('input', (event) => {
    const row = event.target.closest('.sch-edit-row');
    if (!row || !S.draft) return;
    const item = S.draft.items[Number(row.dataset.index)];
    const key = event.target.dataset.key;
    if (item && key) item[key] = event.target.value;
  });
}

/* ────────────────────────────── 静态构建 ────────────────────────────── */
function renderStatic() {
  if ('speechSynthesis' in window) {
    window.speechSynthesis.onvoiceschanged = () => { /* 触发一次加载 */ };
    window.speechSynthesis.getVoices();
  }
}

if (document.readyState === 'loading') {
  document.addEventListener('DOMContentLoaded', boot);
} else {
  boot();
}
