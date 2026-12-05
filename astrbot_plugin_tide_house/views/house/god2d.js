/* 大平层 · 俯视平面剖面（2026-11-17 第四轮）
 *
 * 一刀从屋顶切下去、往下看：没有屋顶，墙是剖面（有厚度、有排线），
 * 家具是顶视剪影，窗洞在地板上打光斑。整屋 12m × 8m，1m = 70px。
 *
 * 三段结构：
 *   · 静态层（按「时段」烘焙）：地面/海/沙滩、房间地板、墙剖面、顶视家具、窗光斑、纸纹
 *   · 动态层（每帧）：灯（五段亮度，她睡着时全灭）、她、尘埃、海面亮痕、雾、悬停/选中框、标签
 *   · 相机：只有「全屋 / 推近某间 / 独占某间」三种固定机位，没有滚轮、没有 ± 按钮、没有双指。
 *
 * 对外：window.HouseGod
 *   mount({rooms, places, state}) / setData() / setClock('21:30')
 *   focus(id) 推近到一间（peek）、enter(id) 独占一间、exit() 回全屋、reset()
 *   onPick(id) 点了某间 / onEnter(id) 进了独占 / onExit()
 *   stats() -> { bakeMs, phase, zoom, asleep }
 * 以及 window.HousePhase.of(clock) 给左上角「时段 + 她此刻」卡用。
 */
(function (global) {
  'use strict';

  /* ── 调色：纸上的墨 + 木/石/沙的底色，时段用整张画面调色 ── */
  const INK = 'rgba(246,240,228,';
  const WALL = '#262329';
  const WALL_EDGE = 'rgba(250,244,232,.42)';

  const TAU = Math.PI * 2;
  const SCENE_W = 1200;
  const SCENE_H = 675;
  const M = 70;                 // 1 米 = 70 场景像素
  const OX = 60;
  const OY = 57;
  const X = (m) => OX + m * M;
  const Y = (m) => OY + m * M;
  const R = (x, y, w, h) => [X(x), Y(y), w * M, h * M];
  const HOUSE = { x: OX, y: OY, w: 12 * M, h: 8 * M };
  const BALC = { x: X(12.07), y: Y(3.9), w: 1.2 * M, h: 4.1 * M };
  const BEACH = [992, 18, 78, 657];
  const SEA = [1070, 0, 130, 675];

  /* ── 房间（沿用后端 room id，顺序不参与任何逻辑，只决定绘制先后） ── */
  const ROOMS = {
    entry: {
      name: '走廊', icon: '🚪', area: '8.5 m²', floor: 'stone',
      rects: [R(0.14, 3.9, 1.86, 3.96), R(0.14, 6.3, 5.86, 1.56)],
      label: [333, 556],
    },
    kitchen: {
      name: '厨房', icon: '🍳', area: '9.6 m²', floor: 'tile',
      rects: [R(2.0, 3.9, 4.0, 2.4)],
      label: [281, 462],
    },
    bathroom: {
      name: '卫生间', icon: '🛁', area: '9.0 m²', floor: 'tile',
      rects: [R(4.2, 0.14, 2.4, 3.76)],
      label: [438, 232],
    },
    bedroom: {
      name: '她的房间', icon: '🛏', area: '15.3 m²', floor: 'wood',
      rects: [R(0.14, 0.14, 4.06, 3.76)],
      label: [215, 246],
    },
    living: {
      name: '客厅', icon: '🛋', area: '43 m²', floor: 'wood',
      rects: [R(6.0, 3.9, 5.86, 3.96), R(6.6, 0.14, 5.26, 3.76)],
      label: [726, 520],
    },
    balcony: {
      name: '阳台', icon: '🌿', area: '4.8 m²', floor: 'deck',
      rects: [[BALC.x, BALC.y, BALC.w, BALC.h]],
      label: [931, 366],
    },
    beach: {
      name: '沙滩', icon: '🏖', area: '屋外', floor: 'sand', outdoor: true,
      rects: [[BEACH[0], BEACH[1], BEACH[2], BEACH[3]]],
      label: [1022, 606],
    },
    shallows: {
      name: '浅海', icon: '🌊', area: '屋外', floor: 'water', outdoor: true,
      rects: [[SEA[0], SEA[1], SEA[2], SEA[3]]],
      label: [1135, 606],
    },
  };
  const ROOM_ORDER = ['entry', 'kitchen', 'bathroom', 'bedroom', 'living', 'balcony', 'beach', 'shallows'];
  const HIT_ORDER = ['bedroom', 'bathroom', 'kitchen', 'entry', 'living', 'balcony', 'beach', 'shallows'];

  /* ── 站位：不寻路，每个动作落在一个预置点上（§3） ── */
  const SPOTS = {
    bedroom: {
      sleep: [256, 150], lie: [246, 176], read: [252, 158], phone: [262, 172],
      sit: [268, 262], stretch: [200, 268], wardrobe: [150, 236], door: [150, 300],
      desk: [270, 262], floor: [206, 286],
    },
    bathroom: {
      bath: [436, 104], brush: [470, 220], mirror: [470, 232], hum: [462, 250],
      shower: [468, 288], floor: [418, 240],
    },
    kitchen: {
      cook: [402, 360], taste: [414, 362], wash: [296, 358], open_fridge: [428, 462],
      floor: [330, 420],
    },
    living: {
      sit: [668, 382], curl: [672, 384], nap: [676, 386], sofa: [668, 382],
      stand: [848, 300], dance: [690, 520], stretch: [712, 532], floor: [620, 500],
      dining: [742, 208], daybed: [836, 140], books: [560, 170],
    },
    entry: {
      stand: [140, 560], arrive: [140, 560], leave: [150, 646], change_shoes: [380, 516],
      door: [130, 592], floor: [300, 560],
    },
    balcony: {
      sit: [910, 356], watch: [912, 356], dry_hair: [912, 356], lean: [952, 470],
      stretch: [930, 470], floor: [930, 470],
    },
    beach: {
      walk: [1024, 420], run: [1024, 432], collect: [1022, 512], build: [1022, 522],
      sit: [1024, 500], floor: [1022, 470],
    },
    shallows: {
      swim: [1132, 470], float: [1132, 460], splash: [1132, 478], dive: [1130, 486],
      tail: [1134, 466], floor: [1132, 470],
    },
  };

  /* ── 五段光照（真实时钟驱动） ── */
  const PHASES = {
    dawn: {
      key: 'dawn', label: '清晨', lamp: 0.45,
      mul: 'rgba(255,176,132,.26)', haze: 'rgba(255,150,88,.10)',
      sun: { dx: -0.58, dy: 0.81, len: 170, color: '255,178,110', alpha: 0.30 },
      shadow: 20, pool: 0.30, dim: 0, room: 0.035,
    },
    day: {
      key: 'day', label: '白天', lamp: 0,
      mul: 'rgba(250,246,238,.02)', haze: 'rgba(255,244,222,.10)',
      sun: { dx: -0.2, dy: 0.98, len: 90, color: '240,247,255', alpha: 0.24 },
      shadow: 7, pool: 0.30, dim: 0, lift: 0.10, room: 0.075,
    },
    dusk: {
      key: 'dusk', label: '黄昏', lamp: 0.55,
      mul: 'rgba(255,142,92,.30)', haze: 'rgba(255,120,60,.12)',
      sun: { dx: -0.86, dy: 0.51, len: 195, color: '255,148,84', alpha: 0.34 },
      shadow: 22, pool: 0.34, dim: 0, room: 0.04,
    },
    night: {
      key: 'night', label: '夜晚', lamp: 1,
      mul: 'rgba(86,116,180,.42)', haze: 'rgba(50,80,140,.05)',
      sun: { dx: -0.5, dy: 0.87, len: 90, color: '132,162,222', alpha: 0.07 },
      shadow: 4, pool: 0.07, dim: 'rgba(4,9,20,.10)',
    },
    deep: {
      key: 'deep', label: '深夜', lamp: 0.30,
      mul: 'rgba(32,54,106,.46)', haze: 'rgba(20,36,74,.04)',
      sun: { dx: -0.4, dy: 0.92, len: 70, color: '112,142,212', alpha: 0.05 },
      shadow: 3, pool: 0.05, dim: 'rgba(2,5,13,.18)',
    },
  };

  function minutesOf(clock) {
    const m = String(clock == null ? '' : clock).match(/(\d{1,2}):(\d{2})/);
    if (!m) return 0;
    return ((Number(m[1]) % 24) * 60 + Number(m[2])) % 1440;
  }

  function phaseOf(clock) {
    const t = typeof clock === 'number' ? ((clock % 1440) + 1440) % 1440 : minutesOf(clock);
    let key = 'deep';
    if (t >= 300 && t < 450) key = 'dawn';
    else if (t >= 450 && t < 990) key = 'day';
    else if (t >= 990 && t < 1110) key = 'dusk';
    else if (t >= 1110 && t < 1410) key = 'night';
    return Object.assign({ minutes: t }, PHASES[key]);
  }

  /* ── 墙（米制）。t=0.14 外墙 / 0.12 内墙；门洞 0.9、厨房两个开口 1.8 ── */
  const WALLS_M = [
    // 外墙
    [-0.07, -0.07, 1.37, 0.14],
    [3.0, -0.07, 1.7, 0.14],
    [6.0, -0.07, 6.07, 0.14],
    [11.93, -0.07, 0.14, 1.07],
    [11.93, 2.9, 0.14, 2.3],
    [11.93, 7.2, 0.14, 0.87],
    [-0.07, 7.93, 0.77, 0.14],
    [1.7, 7.93, 6.3, 0.14],
    [9.8, 7.93, 2.27, 0.14],
    [-0.07, -0.07, 0.14, 8.14],
    // 内墙
    [4.14, 0.14, 0.12, 2.76],
    [0.14, 3.84, 0.86, 0.12],
    [1.9, 3.84, 4.7, 0.12],
    [1.94, 3.9, 0.12, 0.6],
    [1.94, 5.4, 0.12, 0.9],
    [2.0, 6.24, 0.8, 0.12],
    [4.6, 6.24, 1.4, 0.12],
    [5.94, 3.9, 0.12, 0.3],
    [5.94, 6.0, 0.12, 0.3],
    [6.54, 0.14, 0.12, 3.76],
  ];

  const WINDOWS = [
    { wall: 'N', a: 1.3, b: 3.0, room: 'bedroom' },
    { wall: 'N', a: 4.7, b: 6.0, room: 'bathroom' },
    { wall: 'E', a: 1.0, b: 2.9, room: 'living' },
    { wall: 'S', a: 8.0, b: 9.8, room: 'living' },
  ];
  const DOORS = [
    { wall: 'S', a: 0.7, b: 1.7, kind: 'entry' },
    { wall: 'H', y: 3.9, a: 1.0, b: 1.9, kind: 'room', hinge: 'a' },
    { wall: 'V', x: 4.2, a: 2.9, b: 3.8, kind: 'room', hinge: 'b' },
    { wall: 'V', x: 2.0, a: 4.5, b: 5.4, kind: 'open' },
    { wall: 'H', y: 6.3, a: 2.8, b: 4.6, kind: 'open' },
    { wall: 'V', x: 6.0, a: 4.2, b: 6.0, kind: 'open' },
    { wall: 'V', x: 12, a: 5.2, b: 7.2, kind: 'slider' },
  ];

  /* 灯：位置写死在场景里，亮度由时段 × 她睡没睡决定 */
  const LAMPS = [
    { x: 78, y: 392, r: 64, a: 0.36 },   // 走廊壁灯
    { x: 78, y: 566, r: 64, a: 0.36 },
    { x: 330, y: 548, r: 78, a: 0.22 },  // 走廊顶灯
    { x: 300, y: 392, r: 66, a: 0.30 },  // 厨房台面
    { x: 436, y: 392, r: 60, a: 0.30 },
    { x: 566, y: 352, r: 96, a: 0.46 },  // 客厅落地灯
    { x: 700, y: 208, r: 82, a: 0.38 },  // 餐区吊灯
    { x: 318, y: 96, r: 70, a: 0.42 },   // 床头灯
    { x: 305, y: 306, r: 48, a: 0.24 },  // 书桌灯
    { x: 500, y: 210, r: 60, a: 0.38 },  // 卫生间镜灯
    { x: 940, y: 588, r: 48, a: 0.26 },  // 阳台小灯
  ];

  /* ══════════════════════════ 笔刷引擎（沿用上一轮） ══════════════════════════ */
  const TIP_PX = 48;
  const TIP_ANGLES = 6;
  const TIP_VARIANTS = 2;
  const tipCache = new Map();

  function rnd(seed) {
    const x = Math.sin(seed * 127.1 + 311.7) * 43758.5453;
    return x - Math.floor(x);
  }
  function clamp(v, a, b) { return v < a ? a : (v > b ? b : v); }
  function lerp(a, b, t) { return a + (b - a) * t; }
  function norm(x, y) {
    const l = Math.hypot(x, y) || 1;
    return [x / l, y / l];
  }

  function parseColor(str) {
    const s = String(str || '').trim();
    if (s[0] === '#') {
      let hex = s.slice(1);
      if (hex.length === 3) hex = hex.split('').map((h) => h + h).join('');
      const v = parseInt(hex, 16);
      return { rgb: ((v >> 16) & 255) + ',' + ((v >> 8) & 255) + ',' + (v & 255), a: 1 };
    }
    const m = s.match(/rgba?\(([^)]+)\)/);
    if (!m) return { rgb: '246,240,228', a: 1 };
    const p = m[1].split(',').map((v) => parseFloat(v));
    return { rgb: (p[0] | 0) + ',' + (p[1] | 0) + ',' + (p[2] | 0), a: p.length > 3 ? p[3] : 1 };
  }

  function makeTip(rgb, angle, variant) {
    const S = TIP_PX;
    const c = document.createElement('canvas');
    c.width = c.height = S;
    const g = c.getContext('2d');
    const seed = variant * 31.7 + angle * 7.13 + 3.1;
    const L = S * 0.44;
    const Hh = S * 0.27;
    g.save();
    g.translate(S / 2, S / 2);
    g.rotate(angle);
    g.save();
    g.scale(L, Hh);
    const body = g.createRadialGradient(0, 0, 0.1, 0, 0, 1);
    body.addColorStop(0, 'rgba(' + rgb + ',.95)');
    body.addColorStop(0.5, 'rgba(' + rgb + ',.88)');
    body.addColorStop(0.78, 'rgba(' + rgb + ',.60)');
    body.addColorStop(1, 'rgba(' + rgb + ',0)');
    g.fillStyle = body;
    g.beginPath();
    g.arc(0, 0, 1, 0, TAU);
    g.fill();
    g.restore();
    g.lineCap = 'round';
    for (let i = 0; i < 56; i++) {
      const across = (rnd(seed + i * 5.31) - 0.5) * 1.7 * Hh;
      const start = -L + rnd(seed + i * 2.77) * L * 0.8;
      const len = L * (0.35 + rnd(seed + i * 9.13) * 0.9);
      const bend = (rnd(seed + i * 4.19) - 0.5) * 2.6;
      g.strokeStyle = 'rgba(' + rgb + ',' + (0.05 + rnd(seed + i * 6.7) * 0.22).toFixed(3) + ')';
      g.lineWidth = 0.5 + rnd(seed + i * 3.33) * 1.7;
      g.beginPath();
      g.moveTo(start, across);
      g.quadraticCurveTo(start + len * 0.5, across + bend, start + len, across + bend * 0.4);
      g.stroke();
    }
    g.restore();
    g.globalCompositeOperation = 'destination-in';
    g.save();
    g.translate(S / 2, S / 2);
    g.rotate(angle);
    g.scale(1, Hh / L);
    const rg = g.createRadialGradient(0, 0, S * 0.05, 0, 0, L * 1.02);
    rg.addColorStop(0, 'rgba(0,0,0,1)');
    rg.addColorStop(0.55, 'rgba(0,0,0,1)');
    rg.addColorStop(0.82, 'rgba(0,0,0,.72)');
    rg.addColorStop(0.94, 'rgba(0,0,0,.3)');
    rg.addColorStop(1, 'rgba(0,0,0,0)');
    g.fillStyle = rg;
    g.beginPath();
    g.arc(0, 0, L * 1.02, 0, TAU);
    g.fill();
    g.restore();
    g.globalCompositeOperation = 'destination-out';
    for (let i = 0; i < 26; i++) {
      const u = rnd(seed + i * 11.7);
      const v = (rnd(seed + i * 13.1) - 0.5) * 2;
      const x = S / 2 + Math.cos(angle) * u * L - Math.sin(angle) * v * Hh;
      const y = S / 2 + Math.sin(angle) * u * L + Math.cos(angle) * v * Hh;
      const r = 0.5 + rnd(seed + i * 17.3) * 1.9;
      g.fillStyle = 'rgba(0,0,0,' + (0.12 + rnd(seed + i * 19.1) * 0.5).toFixed(2) + ')';
      g.beginPath();
      g.arc(x, y, r, 0, TAU);
      g.fill();
    }
    g.globalCompositeOperation = 'source-over';
    return c;
  }

  function tipAt(rgb, ai, variant) {
    const key = rgb + '|' + ai + '|' + variant;
    let t = tipCache.get(key);
    if (!t) {
      t = makeTip(rgb, (ai / TIP_ANGLES) * Math.PI, variant);
      tipCache.set(key, t);
    }
    return t;
  }

  function walk(pts, seed, wob, rough, closed) {
    const out = [];
    const n = pts.length;
    if (n < 2) return out;
    const seg = closed ? n : n - 1;
    const phase = rnd(seed + 0.7) * TAU;
    const k = 0.32 + rnd(seed + 1.3) * 0.5;
    for (let i = 0; i < seg; i++) {
      const a = pts[i];
      const b = pts[(i + 1) % n];
      const dx = b[0] - a[0];
      const dy = b[1] - a[1];
      const len = Math.hypot(dx, dy) || 0.001;
      const steps = Math.max(1, Math.ceil(len / 7));
      const nx = -dy / len;
      const ny = dx / len;
      for (let s = 0; s < steps; s++) {
        const t = s / steps;
        const d = Math.sin(phase + (i + t) * k) * wob + (rnd(seed + i * 3.71 + s * 1.33) - 0.5) * rough;
        out.push([a[0] + dx * t + nx * d, a[1] + dy * t + ny * d]);
      }
    }
    if (closed) out.push([out[0][0], out[0][1]]);
    else out.push([pts[n - 1][0], pts[n - 1][1]]);
    return out;
  }

  function roundPoints(x, y, w, h, rad) {
    const r = Math.min(rad || 0, Math.min(w, h) / 2);
    if (r < 0.2) return [[x, y], [x + w, y], [x + w, y + h], [x, y + h]];
    const out = [];
    const push = (cx, cy, a0, a1) => {
      for (let i = 0; i <= 3; i++) {
        const a = a0 + (a1 - a0) * (i / 3);
        out.push([cx + Math.cos(a) * r, cy + Math.sin(a) * r]);
      }
    };
    push(x + w - r, y + r, -Math.PI / 2, 0);
    push(x + w - r, y + h - r, 0, Math.PI / 2);
    push(x + r, y + h - r, Math.PI / 2, Math.PI);
    push(x + r, y + r, Math.PI, Math.PI * 1.5);
    return out;
  }

  /* 纸的齿：确定性噪声（同一台机器每次刷新都一样，§14「刷新十次一致」） */
  function whiteTile(size) {
    const c = document.createElement('canvas');
    c.width = c.height = size;
    const g = c.getContext('2d');
    const img = g.createImageData(size, size);
    for (let i = 0; i < img.data.length; i += 4) {
      const v = (rnd(i * 0.017 + 1.7) * 255) | 0;
      img.data[i] = img.data[i + 1] = img.data[i + 2] = v;
      img.data[i + 3] = 255;
    }
    g.putImageData(img, 0, 0);
    return c;
  }

  function noiseTile(size, amp, dwell) {
    const c = document.createElement('canvas');
    c.width = c.height = size;
    const g = c.getContext('2d');
    const img = g.createImageData(size, size);
    for (let y = 0; y < size; y++) {
      for (let x = 0; x < size; x++) {
        let n = Math.sin((TAU * 2 * x) / size + 1.1) * Math.sin((TAU * 3 * y) / size + 0.4);
        n += Math.sin((TAU * 5 * x) / size + 2.3) * Math.sin((TAU * 4 * y) / size + 1.7) * 0.6;
        n += Math.sin((TAU * 9 * x) / size + 0.7) * Math.sin((TAU * 7 * y) / size + 2.9) * 0.35;
        n += (rnd(x * 0.37 + y * 1.13) - 0.5) * 0.6;
        const v = clamp(128 + n * amp, 0, 255) | 0;
        const i = (y * size + x) * 4;
        img.data[i] = img.data[i + 1] = img.data[i + 2] = v;
        img.data[i + 3] = dwell;
      }
    }
    g.putImageData(img, 0, 0);
    return c;
  }

  class HouseGod {
    constructor() {
      this.canvas = null;
      this.ctx = null;
      this.dpr = 1;
      this.w = 0;
      this.h = 0;
      this.data = { rooms: [], places: [], state: null };
      this.cam = { x: 0, y: 0, zoom: 1 };
      this.target = null;
      this.mode = 'home';
      this.focusId = '';
      this.hover = '';
      this.mounted = false;
      this.running = false;
      this.fitted = false;
      this.dust = [];
      this.t = 0;
      this.bakeMs = 0;
      this.layer = null;
      this.layerKey = '';
      this.last = 0;
      this.clock = '';
      this.forcedClock = '';
      this.ph = PHASES.day;
      this.asleep = false;
      this.onPick = null;
      this.onEnter = null;
      this.onExit = null;
      this.drag = null;
      this.paperSoft = null;
      this.paperMid = null;
      this.grainTile = null;
    }

    /* ───────────────────────────── 挂载 / 视口 ───────────────────────────── */
    mount(data) {
      if (data) this.data = data;
      if (this.mounted) { this.setData(data); return this; }
      this.canvas = document.getElementById('godCanvas');
      if (!this.canvas) return this;
      this.ctx = this.canvas.getContext('2d');
      try {
        const q = new URLSearchParams(global.location.search || '');
        this.forcedClock = q.get('t') || '';
      } catch (_) { this.forcedClock = ''; }
      this.seedDust();
      this.resize();
      if (global.ResizeObserver) {
        this.observer = new ResizeObserver(() => this.resize());
        this.observer.observe(this.canvas.parentElement || this.canvas);
      }
      this.bind();
      this.mounted = true;
      this.start();
      return this;
    }

    seedDust() {
      this.dust = [];
      for (let i = 0; i < 46; i++) {
        this.dust.push({
          x: HOUSE.x + rnd(i + 1) * HOUSE.w,
          y: HOUSE.y + rnd(i + 31) * HOUSE.h,
          r: 0.5 + rnd(i + 61) * 1.3,
          sp: 3 + rnd(i + 91) * 9,
          ph: rnd(i + 121) * TAU,
        });
      }
    }

    bind() {
      const el = this.canvas;
      el.addEventListener('pointerdown', (e) => {
        const p = this.toScene(e);
        this.drag = { sx: e.clientX, sy: e.clientY, moved: false, p };
        el.setPointerCapture && el.setPointerCapture(e.pointerId);
      });
      el.addEventListener('pointermove', (e) => {
        if (this.drag) {
          if (Math.abs(e.clientX - this.drag.sx) + Math.abs(e.clientY - this.drag.sy) > 7) this.drag.moved = true;
          return;
        }
        const hit = this.hitRoom(this.toScene(e));
        if (hit !== this.hover) {
          this.hover = hit;
          el.style.cursor = hit ? 'pointer' : 'default';
        }
      });
      const end = () => {
        if (!this.drag) return;
        const moved = this.drag.moved;
        const p = this.drag.p;
        this.drag = null;
        if (moved) return;
        const hit = this.hitRoom(p);
        if (this.mode === 'room') {
          if (!hit || hit !== this.focusId) this.exit();
          return;
        }
        if (hit) this.focus(hit); else this.reset();
        if (this.onPick) this.onPick(hit || '');
      };
      el.addEventListener('pointerup', end);
      el.addEventListener('pointercancel', () => { this.drag = null; });
      el.addEventListener('pointerleave', () => { this.hover = ''; this.drag = null; });
      global.addEventListener('keydown', (e) => {
        if (e.key === 'Escape' && this.mode === 'room') this.exit();
      });
    }

    toScene(e) {
      const r = this.canvas.getBoundingClientRect();
      return {
        x: this.cam.x + (e.clientX - r.left) / this.cam.zoom,
        y: this.cam.y + (e.clientY - r.top) / this.cam.zoom,
      };
    }

    resize() {
      if (!this.canvas) return;
      const rect = this.canvas.getBoundingClientRect();
      if (!rect.width || !rect.height) return;
      this.dpr = Math.min(2, global.devicePixelRatio || 1);
      this.w = Math.max(240, Math.round(rect.width));
      this.h = Math.max(150, Math.round(rect.height));
      this.canvas.width = Math.round(this.w * this.dpr);
      this.canvas.height = Math.round(this.h * this.dpr);
      this.ctx.setTransform(this.dpr, 0, 0, this.dpr, 0, 0);
      this.fitted = true;
      this.bakeStatic(true);
      if (this.mode === 'room' && this.focusId) this.target = this.roomTarget(this.focusId);
      else if (this.mode === 'focus' && this.focusId) this.target = this.peekTarget(this.focusId);
      else { this.cam = this.homeView(); this.target = null; }
    }

    homeView() {
      const z = Math.min(this.w / SCENE_W, this.h / SCENE_H);
      return { zoom: z, x: (SCENE_W - this.w / z) / 2, y: (SCENE_H - this.h / z) / 2 };
    }

    boundsOf(id) {
      const r = ROOMS[id];
      if (!r) return null;
      let x0 = Infinity; let y0 = Infinity; let x1 = -Infinity; let y1 = -Infinity;
      r.rects.forEach(([x, y, w, h]) => {
        x0 = Math.min(x0, x); y0 = Math.min(y0, y);
        x1 = Math.max(x1, x + w); y1 = Math.max(y1, y + h);
      });
      return { x: x0, y: y0, w: x1 - x0, h: y1 - y0 };
    }

    peekTarget(id) {
      const b = this.boundsOf(id);
      const home = this.homeView();
      if (!b) return home;
      const pad = 44;
      const z = clamp(Math.min((this.w - pad * 2) / b.w, (this.h - pad * 2) / b.h), home.zoom * 1.15, home.zoom * 2.15);
      return {
        zoom: z,
        x: b.x + b.w / 2 - (this.w / z) / 2,
        y: b.y + b.h / 2 - (this.h / z) / 2,
      };
    }

    roomTarget(id) {
      const b = this.boundsOf(id);
      const home = this.homeView();
      if (!b) return home;
      const pad = 26;
      const z = clamp(Math.min((this.w - pad * 2) / b.w, (this.h - pad * 2) / b.h), home.zoom * 1.2, 2.7);
      return {
        zoom: z,
        x: b.x + b.w / 2 - (this.w / z) / 2,
        y: b.y + b.h / 2 - (this.h / z) / 2,
      };
    }

    /* ───────────────────────────── 状态 / 时间 ───────────────────────────── */
    setData(data) {
      if (!data) return;
      this.data = data;
      const st = data.state || null;
      this.asleep = !!(st && (st.pose === 'sleep' || st.pose === 'nap' || /睡着|倒头就睡/.test(String(st.activity || ''))));
      this.setClock(st && st.clock);
    }

    setClock(clock) {
      const s = this.forcedClock || clock || '';
      if (!s || s === this.clock) return;
      this.clock = s;
      const ph = phaseOf(s);
      if (ph.key !== this.ph.key) {
        this.ph = ph;
        this.bakeStatic(true);
      }
    }

    phase() { return phaseOf(this.forcedClock || this.clock || '12:00'); }

    start() {
      if (this.running) return;
      this.running = true;
      this.last = performance.now();
      const loop = (now) => {
        if (!this.running) return;
        const dt = Math.min(0.05, (now - this.last) / 1000);
        this.last = now;
        this.t += dt;
        this.step(dt);
        this.draw();
        global.requestAnimationFrame(loop);
      };
      global.requestAnimationFrame(loop);
    }

    stop() { this.running = false; }
    show(on) { if (on) { this.mounted || this.mount(this.data); this.start(); } else this.stop(); }

    step(dt) {
      if (this.target) {
        const k = 1 - Math.pow(0.0015, dt * 5.2);
        this.cam.zoom = lerp(this.cam.zoom, this.target.zoom, k);
        this.cam.x = lerp(this.cam.x, this.target.x, k);
        this.cam.y = lerp(this.cam.y, this.target.y, k);
        if (Math.abs(this.cam.zoom - this.target.zoom) < 0.002 &&
            Math.abs(this.cam.x - this.target.x) < 0.6 &&
            Math.abs(this.cam.y - this.target.y) < 0.6) {
          this.cam = Object.assign({}, this.target);
          this.target = null;
        }
      }
      for (const d of this.dust) {
        d.y -= d.sp * dt;
        d.x += Math.sin(this.t * 0.5 + d.ph) * 3.2 * dt;
        if (d.y < HOUSE.y) { d.y = HOUSE.y + HOUSE.h; d.x = HOUSE.x + rnd(d.x + this.t) * HOUSE.w; }
      }
    }

    /* ───────────────────────────── 相机 ───────────────────────────── */
    focus(id) {
      if (!ROOMS[id]) { this.reset(); return; }
      this.focusId = id;
      this.mode = 'focus';
      this.target = this.peekTarget(id);
    }

    enter(id) {
      if (!ROOMS[id]) return;
      this.focusId = id;
      this.mode = 'room';
      this.target = this.roomTarget(id);
      if (this.onEnter) this.onEnter(id);
    }

    exit() {
      this.mode = 'home';
      this.focusId = '';
      this.target = this.homeView();
      if (this.onExit) this.onExit();
    }

    reset() {
      this.mode = 'home';
      this.focusId = '';
      this.target = this.homeView();
    }

    goHome() {
      const wasRoom = this.mode === 'room';
      this.mode = 'home';
      this.focusId = '';
      this.target = this.homeView();
      if (wasRoom && this.onExit) this.onExit();
    }

    hitRoom(p) {
      for (const id of HIT_ORDER) {
        const r = ROOMS[id];
        if (!r) continue;
        for (const [x, y, w, h] of r.rects) {
          if (p.x >= x && p.x <= x + w && p.y >= y && p.y <= y + h) return id;
        }
      }
      return '';
    }

    /* ───────────────────────────── 烘焙 ───────────────────────────── */
    layerQuality() {
      return clamp(Math.max(1.25, this.dpr), 1.25, 1.7);
    }

    bakeStatic(force) {
      const ph = this.phase();
      const q = this.layerQuality();
      const key = ph.key + '|' + q.toFixed(2);
      if (!force && this.layer && this.layerKey === key) return;
      const t0 = (global.performance ? global.performance.now() : Date.now());
      const c = document.createElement('canvas');
      c.width = Math.round(SCENE_W * q);
      c.height = Math.round(SCENE_H * q);
      const g = c.getContext('2d');
      g.setTransform(q, 0, 0, q, 0, 0);
      this.ph = ph;
      this.drawStatic(g);
      this.layer = c;
      this.layerKey = key;
      this.bakeMs = Math.round((global.performance ? global.performance.now() : Date.now()) - t0);
    }

    /* ───────────────────────────── 每帧 ───────────────────────────── */
    draw() {
      const ctx = this.ctx;
      if (!ctx) return;
      const { w, h } = this;
      ctx.setTransform(this.dpr, 0, 0, this.dpr, 0, 0);
      ctx.clearRect(0, 0, w, h);
      const bg = ctx.createLinearGradient(0, 0, 0, h);
      bg.addColorStop(0, '#080b10');
      bg.addColorStop(0.55, '#0a0f14');
      bg.addColorStop(1, '#06090d');
      ctx.fillStyle = bg;
      ctx.fillRect(0, 0, w, h);

      ctx.save();
      ctx.scale(this.cam.zoom, this.cam.zoom);
      ctx.translate(-this.cam.x, -this.cam.y);
      if (this.layer) {
        ctx.imageSmoothingEnabled = true;
        if ('imageSmoothingQuality' in ctx) ctx.imageSmoothingQuality = 'high';
        ctx.drawImage(this.layer, 0, 0, SCENE_W, SCENE_H);
      }
      this.drawLive(ctx);
      ctx.restore();

      this.drawVignette(ctx);
      this.drawNoise(ctx);
    }

    /* ════════════════════════ 静态场景 ════════════════════════ */
    drawStatic(g) {
      try {
        this._step = 'outside'; this.drawOutside(g);
        this._step = 'slab'; this.drawSlab(g);
        this._step = 'floors'; this.drawFloors(g);
        this._step = 'pools'; this.drawSunPools(g);
        this._step = 'furniture'; this.drawRoomFurniture(g);
        this._step = 'walls'; this.drawWalls(g);
        this._step = 'openings'; this.drawOpenings(g);
        this._step = 'balcony'; this.drawBalcony(g);
        this._step = 'grade'; this.drawGrade(g);
        this._step = 'glass'; this.drawGlass(g);
        this._step = 'grain'; this.drawGrain(g);
      } catch (e) {
        throw new Error('bake[' + this._step + ']: ' + e.message);
      }
    }

    /* ── 室外：地坪、沙滩、海、木栈道 ── */
    drawOutside(ctx) {
      const ph = this.ph;
      // 地坪
      const g0 = ctx.createLinearGradient(0, 0, SCENE_W, SCENE_H);
      g0.addColorStop(0, '#33312c');
      g0.addColorStop(0.5, '#2b2a26');
      g0.addColorStop(1, '#242422');
      ctx.fillStyle = g0;
      ctx.fillRect(-80, -80, SCENE_W + 160, SCENE_H + 160);

      // 西侧窄花园（采光井）
      this.fillRough(ctx, [[-40, -40], [58, -40], [58, 700], [-40, 700]], '#2c2a23', 11, 1.4);
      for (let i = 0; i < 9; i++) {
        const y = 30 + i * 72;
        this.line(ctx, [[10, y], [52, y + 6]], { color: 'rgba(232,222,196,.10)', width: 1, seed: 12 + i, halo: 0 });
      }
      // 入户平台 + 台阶
      this.fillRough(ctx, [[74, 620], [210, 620], [222, 664], [62, 664]], '#4a4238', 31, 1.1);
      this.line(ctx, [[74, 620], [210, 620]], { color: 'rgba(250,244,232,.30)', width: 1.6, seed: 32 });
      for (let i = 0; i < 2; i++) {
        this.line(ctx, [[80, 636 + i * 12], [204, 636 + i * 12]], { color: 'rgba(30,24,18,.45)', width: 1.4, seed: 33 + i });
      }
      // 从门口到海滩的石板小径
      for (let i = 0; i < 13; i++) {
        const x = 250 + i * 54;
        const y = 650 + Math.sin(i * 0.7) * 4;
        this.solid(ctx, x, y, 30, 14, 6, 'rgba(96,92,82,.55)', 'rgba(250,244,232,.10)', 50 + i);
      }

      // 沙滩
      const sand = ctx.createLinearGradient(BEACH[0], 0, BEACH[0] + BEACH[2], 0);
      sand.addColorStop(0, '#a08a5e');
      sand.addColorStop(0.62, '#b39a6a');
      sand.addColorStop(0.86, '#8d7a54');
      sand.addColorStop(1, '#5a5442');
      ctx.fillStyle = sand;
      ctx.fillRect(BEACH[0], BEACH[1], BEACH[2], BEACH[3]);

      // 沙滩干/湿的分界
      const wet = ctx.createLinearGradient(1032, 0, 1070, 0);
      wet.addColorStop(0, 'rgba(58,72,74,0)');
      wet.addColorStop(1, 'rgba(58,72,74,.42)');
      ctx.fillStyle = wet;
      ctx.fillRect(1032, 0, 38, SCENE_H);

      // 沙滩纹理：一道一道的浪痕
      for (let i = 0; i < 18; i++) {
        const x = 996 + rnd(i + 3) * 40;
        this.line(ctx, [[x, 20], [x + 3, 200 + rnd(i) * 400], [x - 2, 675]], {
          color: 'rgba(60,50,32,.10)', width: 1, seed: 60 + i, halo: 0,
        });
      }
      // 脚印
      for (let i = 0; i < 7; i++) {
        const y = 470 + i * 18;
        ctx.fillStyle = 'rgba(58,46,28,.30)';
        ctx.beginPath();
        ctx.ellipse(1006 + (i % 2) * 9, y, 3.2, 5, (i % 2 ? 0.2 : -0.2), 0, TAU);
        ctx.fill();
      }
      // 贝壳
      [[1012, 250], [1030, 404], [1004, 330], [1026, 566]].forEach(([x, y], i) => {
        ctx.fillStyle = 'rgba(246,238,220,.62)';
        ctx.beginPath();
        ctx.arc(x, y, 2.6, 0, TAU);
        ctx.fill();
        this.line(ctx, [[x - 3, y], [x + 3, y]], { color: 'rgba(120,100,72,.5)', width: 1, seed: 70 + i, halo: 0 });
      });
      // 小黄帽
      this.solid(ctx, 1004, 360, 22, 22, 10, '#c8a24e', 'rgba(255,240,200,.5)', 76);
      // 草
      [[1000, 120], [1006, 300], [998, 540], [1018, 70]].forEach(([x, y], i) => {
        for (let k = 0; k < 4; k++) {
          const a = -1.5 + k * 0.34;
          const len = 9 + rnd(i * 7 + k) * 9;
          this.line(ctx, [[x + k * 2, y], [x + k * 2 + Math.cos(a) * len, y + Math.sin(a) * len]], {
            color: 'rgba(210,206,160,.42)', width: 1, seed: 80 + i * 4 + k, halo: 0,
          });
        }
      });

      // 海
      const sea = ctx.createLinearGradient(SEA[0], 0, SCENE_W, 0);
      sea.addColorStop(0, '#4b96a8');
      sea.addColorStop(0.35, '#3a7d91');
      sea.addColorStop(1, '#245569');
      ctx.fillStyle = sea;
      ctx.fillRect(SEA[0], SEA[1], SEA[2], SEA[3]);
      // 岸线泡沫
      const foam = [];
      for (let y = 0; y <= 675; y += 8) foam.push([1070 + Math.sin(y * 0.055) * 3.5, y]);
      this.line(ctx, foam, { color: 'rgba(240,250,252,.55)', width: 2.2, seed: 101, taper: 0.2 });
      for (let k = 0; k < 3; k++) {
        const pts = [];
        for (let y = 0; y <= 675; y += 10) pts.push([1074 + k * 13 + Math.sin(y * 0.04 + k * 2) * 4, y]);
        this.line(ctx, pts, { color: 'rgba(240,250,252,.20)', width: 1.2, seed: 102 + k, taper: 0.4 });
      }
      // 浪：竖着的一道道，远一点更淡
      for (let i = 0; i < 12; i++) {
        const x0 = 1082 + i * 10;
        const pts = [];
        for (let y = 0; y <= 675; y += 18) {
          pts.push([x0 + Math.sin(y * 0.03 + i * 1.7) * (3 + i * 0.3), y]);
        }
        this.line(ctx, pts, {
          color: 'rgba(226,244,250,' + (0.10 + (11 - i) * 0.012).toFixed(3) + ')',
          width: 1.1, seed: 110 + i, dry: 0.2, halo: 0,
        });
      }
      // 两条小船的剪影
      [[1150, 140], [1172, 430]].forEach(([x, y], i) => {
        this.fillRough(ctx, [[x - 11, y], [x + 11, y], [x + 7, y + 5], [x - 7, y + 5]], 'rgba(246,240,228,.5)', 120 + i, 0.6);
      });
    }

    /* ── 楼板投影：房子比地坪高，切面上投一道影 ── */
    drawSlab(ctx) {
      const ph = this.ph;
      const off = ph.shadow * 0.7;
      ctx.save();
      if ('filter' in ctx) ctx.filter = 'blur(12px)';
      ctx.fillStyle = 'rgba(10,12,14,.42)';
      ctx.fillRect(HOUSE.x + ph.sun.dx * off, HOUSE.y + ph.sun.dy * off, HOUSE.w, HOUSE.h);
      ctx.restore();
      this.fillRough(ctx, [
        [HOUSE.x - 6, HOUSE.y - 6], [HOUSE.x + HOUSE.w + 6, HOUSE.y - 6],
        [HOUSE.x + HOUSE.w + 6, HOUSE.y + HOUSE.h + 6], [HOUSE.x - 6, HOUSE.y + HOUSE.h + 6],
      ], '#2b2723', 130, 2.2);
    }

    /* ── 地板 ── */
    drawFloors(ctx) {
      ROOM_ORDER.forEach((id) => {
        const r = ROOMS[id];
        if (r.outdoor) return;
        r.rects.forEach((rect, i) => this.drawFloor(ctx, id, rect, i));
      });
    }

    drawFloor(ctx, id, rect, idx) {
      const [x, y, w, h] = rect;
      const kind = ROOMS[id].floor;
      const seed = 140 + x * 0.03 + y * 0.07;
      let base = '#7a5b3c';
      let lineA = 'rgba(30,20,12,.30)';
      let gap = 18;
      if (kind === 'tile') { base = '#687276'; lineA = 'rgba(20,26,30,.28)'; gap = 24; }
      else if (kind === 'stone') { base = '#635a52'; lineA = 'rgba(24,18,16,.30)'; gap = 34; }
      else if (kind === 'deck') { base = '#7a5a3a'; lineA = 'rgba(30,20,12,.34)'; gap = 9; }
      this.fillRough(ctx, [[x, y], [x + w, y], [x + w, y + h], [x, y + h]], base, seed, 1.1);
      this.wash(ctx, x, y, w, h, seed + 3, '255,236,208', 0.045);
      this.wash(ctx, x, y, w, h, seed + 9, '40,26,16', 0.05);

      ctx.save();
      ctx.beginPath();
      ctx.rect(x, y, w, h);
      ctx.clip();
      if (kind === 'wood' || kind === 'deck') {
        const vertical = kind === 'deck';
        if (vertical) {
          for (let xx = x + gap; xx < x + w; xx += gap) {
            this.line(ctx, [[xx, y], [xx, y + h]], { color: lineA, width: 1, seed: seed + xx, halo: 0, wob: 0.5 });
          }
        } else {
          for (let yy = y + gap; yy < y + h; yy += gap) {
            this.line(ctx, [[x, yy], [x + w, yy]], { color: lineA, width: 1, seed: seed + yy, halo: 0, wob: 0.5 });
            this.line(ctx, [[x, yy - 6], [x + w, yy - 6]], { color: 'rgba(255,240,214,.05)', width: 1, seed: seed + yy + 1, halo: 0 });
          }
        }
      } else {
        for (let yy = y + gap; yy < y + h; yy += gap) {
          this.line(ctx, [[x, yy], [x + w, yy]], { color: lineA, width: 1, seed: seed + yy, halo: 0 });
        }
        for (let xx = x + gap; xx < x + w; xx += gap) {
          this.line(ctx, [[xx, y], [xx, y + h]], { color: lineA, width: 1, seed: seed + xx + 5, halo: 0 });
        }
      }
      ctx.restore();
      // 墙根一圈接触阴影
      const contact = ctx.createLinearGradient(0, y, 0, y + 26);
      contact.addColorStop(0, 'rgba(18,12,8,.34)');
      contact.addColorStop(1, 'rgba(18,12,8,0)');
      ctx.fillStyle = contact;
      ctx.fillRect(x, y, w, 26);
    }

    /* ── 窗光斑：从窗洞往屋里推的一块软光 ── */
    drawSunPools(ctx) {
      const ph = this.ph;
      if (!ph.sun || ph.sun.alpha <= 0.001) return;
      WINDOWS.concat(DOORS.filter((d) => d.kind === 'slider')).forEach((win, i) => {
        const room = ROOMS[win.room];
        if (!room) return;
        const normals = { N: [0, 1], S: [0, -1], E: [-1, 0], W: [1, 0] };
        const n = normals[win.wall] || [0, 1];
        const dv = win.sun ? [0, 1] : [n[0] * 0.85 + ph.sun.dx * 0.55, n[1] * 0.85 + ph.sun.dy * 0.55];
        const d = norm(dv[0], dv[1]);
        const len = ph.sun.len * (win.kind === 'slider' ? 1.45 : 1) * (win.wall === 'E' ? 1.1 : 1);
        const along = win.wall === 'N' || win.wall === 'S'
          ? [X(win.a), Y(win.wall === 'N' ? 0 : 8)] : [X(win.wall === 'E' ? 12 : 0), Y(win.a)];
        const span = (win.b - win.a) * M;
        const pa = [along[0] - (win.wall === 'N' || win.wall === 'S' ? 0 : 0), along[1]];
        // 近端/远端四边形
        const nx1 = win.wall === 'N' || win.wall === 'S' ? 0 : (win.wall === 'E' ? -6 : 6);
        const ny1 = win.wall === 'N' ? 6 : (win.wall === 'S' ? -6 : 0);
        let p1; let p2; let p3; let p4;
        if (win.wall === 'N' || win.wall === 'S') {
          p1 = [X(win.a), Y(win.wall === 'N' ? 0.07 : 7.93)];
          p2 = [X(win.b), p1[1]];
          p3 = [p2[0] + d[0] * len, p2[1] + d[1] * len];
          p4 = [p1[0] + d[0] * len, p1[1] + d[1] * len];
        } else {
          p1 = [X(win.wall === 'E' ? 11.93 : 0.07), Y(win.a)];
          p2 = [p1[0], Y(win.b)];
          p3 = [p2[0] + d[0] * len, p2[1] + d[1] * len];
          p4 = [p1[0] + d[0] * len, p1[1] + d[1] * len];
        }
        ctx.save();
        ctx.beginPath();
        room.rects.forEach(([x, y, w, h]) => ctx.rect(x, y, w, h));
        ctx.clip();
        ctx.globalCompositeOperation = 'lighter';
        const g = ctx.createLinearGradient(p1[0], p1[1], p4[0], p4[1]);
        g.addColorStop(0, 'rgba(' + ph.sun.color + ',' + (ph.pool * 0.9).toFixed(3) + ')');
        g.addColorStop(0.45, 'rgba(' + ph.sun.color + ',' + (ph.pool * 0.5).toFixed(3) + ')');
        g.addColorStop(1, 'rgba(' + ph.sun.color + ',0)');
        ctx.fillStyle = g;
        ctx.beginPath();
        ctx.moveTo(p1[0], p1[1]);
        ctx.lineTo(p2[0], p2[1]);
        ctx.lineTo(p3[0], p3[1]);
        ctx.lineTo(p4[0], p4[1]);
        ctx.closePath();
        ctx.fill();
        // 窗台上一道更亮的光
        const mid = [(p1[0] + p2[0]) / 2, (p1[1] + p2[1]) / 2];
        const halo = ctx.createRadialGradient(mid[0], mid[1], 2, mid[0], mid[1], span * 0.9 + 30);
        halo.addColorStop(0, 'rgba(' + ph.sun.color + ',' + (ph.pool * 0.55).toFixed(3) + ')');
        halo.addColorStop(1, 'rgba(' + ph.sun.color + ',0)');
        ctx.fillStyle = halo;
        ctx.fillRect(mid[0] - span - 40, mid[1] - span - 40, span * 2 + 80, span * 2 + 80);
        ctx.restore();
        void i; void nx1; void ny1; void pa;
      });
    }

    /* ── 全部家具：每间先投一张影子（一次模糊），再画 ── */
    drawRoomFurniture(ctx) {
      this.furnishBedroom(ctx);
      this.furnishBathroom(ctx);
      this.furnishKitchen(ctx);
      this.furnishLiving(ctx);
      this.furnishEntry(ctx);
    }

    shadowPath(ctx, parts, seed) {
      const ph = this.ph;
      const len = this.ph.shadow;
      ctx.save();
      if ('filter' in ctx) ctx.filter = 'blur(' + (3 + this.ph.shadow * 0.28).toFixed(1) + 'px)';
      ctx.fillStyle = 'rgba(20,14,10,' + (0.20 + this.ph.pool * 0.35).toFixed(3) + ')';
      const p = new Path2D();
      parts.forEach(([x, y, w, h]) => {
        p.rect(x + ph.sun.dx * len, y + ph.sun.dy * len, w, h);
      });
      ctx.fill(p);
      ctx.restore();
      void seed;
    }

    box(ctx, x, y, w, h, o) {
      const opt = o || {};
      this.solid(ctx, x, y, w, h, opt.r == null ? 3 : opt.r, opt.fill || '#3f3126', opt.rim || 'rgba(250,244,232,.30)', opt.seed);
    }

    rug(ctx, x, y, w, h, color, seed) {
      this.fillRough(ctx, [[x, y], [x + w, y], [x + w, y + h], [x, y + h]], color, seed, 1.8);
      this.line(ctx, [[x + 5, y + 5], [x + w - 5, y + 5], [x + w - 5, y + h - 5], [x + 5, y + h - 5]], {
        color: 'rgba(250,240,222,.18)', width: 1.1, seed: seed + 2, closed: true, halo: 0,
      });
    }

    plant(ctx, x, y, s) {
      const k = s || 1;
      this.solid(ctx, x - 9 * k, y - 12 * k, 18 * k, 20 * k, 3, '#4a3829', 'rgba(250,244,232,.28)', x * 0.03);
      for (let i = 0; i < 6; i++) {
        const a = -1.9 + i * 0.34;
        const len = (13 + rnd(i + x) * 9) * k;
        this.line(ctx, [
          [x, y - 12 * k],
          [x + Math.cos(a) * len * 0.55, y - 12 * k + Math.sin(a) * len * 0.7],
          [x + Math.cos(a) * len, y - 12 * k + Math.sin(a) * len],
        ], { color: 'rgba(150,176,136,.55)', width: 1.5, seed: 660 + i + x * 0.01, taper: 0.7 });
      }
    }

    furnishBedroom(ctx) {
      const bed = [193, 71, 112, 140];
      const parts = [
        bed,
        [168, 74, 25, 40], [305, 74, 30, 40],
        [74, 92, 42, 190],
        [214, 286, 100, 38], [249, 256, 34, 30],
      ];
      this.shadowPath(ctx, parts, 700);
      this.rug(ctx, 144, 162, 203, 148, 'rgba(116,76,64,.42)', 701);
      // 衣柜
      this.box(ctx, 74, 92, 42, 190, { fill: '#33281f', rim: 'rgba(250,244,232,.32)', seed: 702 });
      this.line(ctx, [[95, 98], [95, 276]], { color: 'rgba(250,244,232,.18)', width: 1, seed: 703 });
      this.line(ctx, [[88, 110], [88, 130]], { color: 'rgba(250,244,232,.5)', width: 1.6, seed: 704 });
      this.line(ctx, [[102, 110], [102, 130]], { color: 'rgba(250,244,232,.5)', width: 1.6, seed: 705 });
      // 床
      this.box(ctx, bed[0], bed[1], bed[2], bed[3], { fill: '#31261f', rim: 'rgba(250,244,232,.38)', seed: 710 });
      this.line(ctx, [[195, 86], [303, 86]], { color: 'rgba(250,244,232,.22)', width: 1, seed: 711 });
      // 被子
      this.fillRough(ctx, [[198, 128], [300, 128], [304, 202], [194, 202]], '#7b6552', 712, 1.4);
      this.line(ctx, [[198, 128], [300, 128]], { color: 'rgba(250,244,232,.26)', width: 1.4, seed: 713 });
      this.line(ctx, [[199, 176], [300, 176]], { color: 'rgba(40,28,20,.30)', width: 1, seed: 714 });
      // 枕头
      this.solid(ctx, 205, 90, 40, 26, 9, '#d8cbb6', 'rgba(255,250,240,.5)', 715);
      this.solid(ctx, 253, 90, 40, 26, 9, '#d8cbb6', 'rgba(255,250,240,.5)', 716);
      // 床头柜 / 台灯座
      this.box(ctx, 168, 74, 25, 40, { fill: '#3b2d22', seed: 720 });
      this.box(ctx, 305, 74, 30, 40, { fill: '#3b2d22', seed: 721 });
      this.solid(ctx, 312, 88, 16, 16, 7, '#c8a24e', 'rgba(255,244,214,.55)', 722);
      // 书桌 + 椅子 + 台灯
      this.box(ctx, 214, 286, 100, 38, { fill: '#3b2d22', seed: 730 });
      this.line(ctx, [[218, 292], [310, 292]], { color: 'rgba(250,244,232,.16)', width: 1, seed: 731 });
      this.solid(ctx, 246, 254, 36, 30, 8, '#4a3829', 'rgba(250,244,232,.30)', 732);
      this.line(ctx, [[249, 250], [279, 250]], { color: 'rgba(250,244,232,.24)', width: 1.4, seed: 733 });
      this.solid(ctx, 298, 296, 12, 12, 5, '#c8a24e', 'rgba(255,244,214,.5)', 734);
      this.solid(ctx, 232, 296, 30, 20, 2, '#1d1814', 'rgba(250,244,232,.24)', 735);
      // 地毯上的小垫
      this.solid(ctx, 196, 262, 34, 20, 8, '#8a6b58', 'rgba(250,244,232,.20)', 736);
    }

    furnishBathroom(ctx) {
      const parts = [
        [364, 71, 130, 59], [484, 150, 33, 100], [364, 150, 38, 70], [420, 255, 97, 65],
      ];
      this.shadowPath(ctx, parts, 800);
      // 浴缸
      this.solid(ctx, 364, 71, 130, 59, 18, '#cfd8d6', 'rgba(255,252,246,.55)', 801);
      this.solid(ctx, 373, 78, 112, 45, 14, '#9db4b4', 'rgba(255,255,255,.35)', 802);
      this.line(ctx, [[380, 92], [478, 92]], { color: 'rgba(255,255,255,.30)', width: 1.2, seed: 803 });
      ctx.fillStyle = 'rgba(40,60,64,.5)';
      ctx.beginPath();
      ctx.arc(434, 120, 3, 0, TAU);
      ctx.fill();
      // 洗手台
      this.box(ctx, 484, 150, 33, 100, { fill: '#3a4448', rim: 'rgba(250,244,232,.30)', seed: 810 });
      this.solid(ctx, 488, 176, 24, 34, 10, '#cfd8d6', 'rgba(255,255,255,.4)', 811);
      this.line(ctx, [[510, 160], [510, 242]], { color: 'rgba(190,220,224,.28)', width: 1.2, seed: 812 });
      // 马桶
      this.solid(ctx, 364, 150, 38, 24, 4, '#b9c4c2', 'rgba(255,255,255,.35)', 820);
      this.solid(ctx, 366, 174, 34, 40, 14, '#cfd8d6', 'rgba(255,255,255,.4)', 821);
      // 淋浴房
      this.fillRough(ctx, [[420, 255], [517, 255], [517, 320], [420, 320]], 'rgba(120,150,156,.22)', 830, 1.4);
      this.line(ctx, [[420, 255], [517, 255]], { color: 'rgba(190,230,236,.55)', width: 1.5, seed: 831 });
      this.line(ctx, [[420, 255], [420, 320]], { color: 'rgba(190,230,236,.55)', width: 1.5, seed: 832 });
      this.line(ctx, [[455, 262], [455, 314]], { color: 'rgba(190,230,236,.18)', width: 1, seed: 833 });
      ctx.fillStyle = 'rgba(40,70,76,.55)';
      ctx.beginPath();
      ctx.arc(470, 300, 2.4, 0, TAU);
      ctx.fill();
      // 地垫
      this.rug(ctx, 360, 272, 48, 26, 'rgba(90,120,124,.5)', 840);
    }

    furnishKitchen(ctx) {
      const parts = [[208, 333, 266, 44], [424, 431, 46, 59]];
      this.shadowPath(ctx, parts, 900);
      // 台面
      this.box(ctx, 208, 333, 266, 44, { fill: '#3a3a31', rim: 'rgba(250,244,232,.34)', seed: 901 });
      this.line(ctx, [[210, 344], [472, 344]], { color: 'rgba(250,244,232,.10)', width: 1, seed: 902 });
      // 水槽
      this.inkRect(ctx, 268, 340, 52, 28, 'rgba(230,240,244,.45)', 1.4, 903);
      this.solid(ctx, 280, 346, 28, 16, 5, '#7f8f8f', 'rgba(255,255,255,.3)', 904);
      this.line(ctx, [[294, 340], [294, 332], [282, 332]], { color: 'rgba(230,240,244,.45)', width: 1.4, seed: 905 });
      // 灶台：一块深色面板 + 四眼
      this.solid(ctx, 370, 339, 54, 32, 4, '#1a1a1a', 'rgba(250,238,214,.22)', 906);
      [[380, 348], [414, 348], [380, 362], [414, 362]].forEach(([x, y], i) => {
        this.line(ctx, (() => {
          const pts = [];
          for (let k = 0; k <= 12; k++) {
            const a = (k / 12) * TAU;
            pts.push([x + Math.cos(a) * 4.6, y + Math.sin(a) * 4.6]);
          }
          return pts;
        })(), { color: 'rgba(250,238,214,.45)', width: 1.2, seed: 910 + i });
      });
      // 台面上的锅
      this.solid(ctx, 430, 344, 26, 22, 10, '#3c3a34', 'rgba(250,244,232,.30)', 910);
      // 冰箱
      this.box(ctx, 424, 431, 46, 59, { fill: '#414a4d', rim: 'rgba(250,244,232,.4)', seed: 920 });
      this.line(ctx, [[426, 460], [468, 460]], { color: 'rgba(250,244,232,.22)', width: 1, seed: 921 });
      this.line(ctx, [[462, 466], [462, 486]], { color: 'rgba(250,244,232,.55)', width: 1.6, seed: 922 });
      // 吊柜（虚线：在头顶）
      this.line(ctx, [[212, 338], [470, 338]], { color: 'rgba(250,244,232,.12)', width: 1, seed: 923, dry: 0.45 });
      // 小地垫
      this.rug(ctx, 300, 386, 120, 26, 'rgba(96,88,72,.4)', 930);
    }

    furnishLiving(ctx) {
      const parts = [
        [592, 337, 147, 66], [620, 414, 91, 46], [634, 585, 140, 17],
        [760, 420, 45, 55], [683, 169, 119, 77],
        [532, 81, 39, 182], [774, 81, 91, 112],
      ];
      this.shadowPath(ctx, parts, 1000);
      // 大地毯
      this.rug(ctx, 571, 396, 238, 161, 'rgba(122,78,68,.38)', 1001);
      // 沙发（靠背 + 坐垫 + 扶手）
      this.box(ctx, 592, 337, 147, 26, { fill: '#3b2f28', rim: 'rgba(250,244,232,.34)', seed: 1002 });
      this.box(ctx, 592, 361, 147, 42, { fill: '#5d4a3e', rim: 'rgba(250,244,232,.28)', seed: 1003 });
      this.box(ctx, 592, 337, 13, 66, { fill: '#332821', seed: 1004 });
      this.box(ctx, 726, 337, 13, 66, { fill: '#332821', seed: 1005 });
      this.line(ctx, [[641, 363], [641, 401]], { color: 'rgba(40,28,20,.35)', width: 1, seed: 1006 });
      this.line(ctx, [[690, 363], [690, 401]], { color: 'rgba(40,28,20,.35)', width: 1, seed: 1007 });
      // 抱枕
      this.solid(ctx, 604, 356, 22, 18, 7, '#b98f7a', 'rgba(255,244,232,.3)', 1008);
      this.solid(ctx, 712, 358, 20, 16, 7, '#b98f7a', 'rgba(255,244,232,.3)', 1009);
      // 茶几 + 书 + 杯子
      this.box(ctx, 620, 414, 91, 46, { fill: '#423326', rim: 'rgba(250,244,232,.32)', seed: 1010 });
      this.solid(ctx, 632, 424, 26, 20, 2, '#a88a6a', 'rgba(255,250,240,.3)', 1011);
      this.line(ctx, [[636, 430], [654, 430]], { color: 'rgba(60,40,26,.4)', width: 1, seed: 1012 });
      this.solid(ctx, 682, 434, 14, 14, 6, '#cfd8d6', 'rgba(255,255,255,.4)', 1013);
      // 电视柜 + 电视
      this.box(ctx, 634, 585, 140, 17, { fill: '#3a2c22', seed: 1020 });
      this.fillRough(ctx, [[648, 596], [760, 596], [756, 603], [652, 603]], 'rgba(16,18,22,.85)', 1021, 0.6);
      // 扶手椅
      this.solid(ctx, 760, 420, 45, 55, 12, '#4a3b30', 'rgba(250,244,232,.30)', 1030);
      this.line(ctx, [[766, 428], [799, 428]], { color: 'rgba(250,244,232,.16)', width: 1, seed: 1031 });
      // 落地灯座
      this.line(ctx, [[566, 352], [566, 386]], { color: 'rgba(250,244,232,.30)', width: 1.6, seed: 1040 });
      this.solid(ctx, 558, 386, 16, 10, 4, '#3a2c22', 'rgba(250,244,232,.3)', 1041);
      this.solid(ctx, 552, 334, 28, 18, 6, '#c8a24e', 'rgba(255,244,214,.5)', 1042);
      // 植物
      this.plant(ctx, 862, 582, 1.2);
      // 餐区：长桌 + 4 椅
      this.box(ctx, 683, 169, 119, 77, { fill: '#4a3829', rim: 'rgba(250,244,232,.36)', seed: 1050 });
      this.line(ctx, [[690, 177], [795, 177]], { color: 'rgba(255,246,232,.10)', width: 1, seed: 1051 });
      [[700, 140], [768, 140], [700, 252], [768, 252]].forEach(([x, y], i) => {
        this.solid(ctx, x, y, 30, 24, 6, '#423326', 'rgba(250,244,232,.26)', 1052 + i);
      });
      // 桌上的一盏小灯/花瓶
      this.solid(ctx, 740, 196, 12, 12, 5, '#c8a24e', 'rgba(255,244,214,.5)', 1060);
      // 书架
      this.box(ctx, 532, 81, 39, 182, { fill: '#3a2e24', rim: 'rgba(250,244,232,.3)', seed: 1070 });
      for (let i = 0; i < 5; i++) {
        this.line(ctx, [[534, 112 + i * 30], [569, 112 + i * 30]], { color: 'rgba(250,244,232,.16)', width: 1, seed: 1071 + i });
      }
      for (let i = 0; i < 9; i++) {
        const x = 536 + (i % 5) * 6;
        const y = 100 + Math.floor(i / 5) * 30;
        this.line(ctx, [[x, y], [x, y + 16]], { color: 'rgba(' + (150 + i * 7) + ',' + (120 + i * 5) + ',96,.55)', width: 2.2, seed: 1080 + i });
      }
      // 飘窗坐垫
      this.box(ctx, 774, 81, 91, 112, { fill: '#4a3829', rim: 'rgba(250,244,232,.32)', seed: 1090 });
      this.solid(ctx, 784, 92, 70, 40, 10, '#7a5a4c', 'rgba(250,244,232,.24)', 1091);
      this.solid(ctx, 784, 140, 70, 34, 10, '#7a5a4c', 'rgba(250,244,232,.20)', 1092);
      // 桌上散着的书
      this.solid(ctx, 776, 190, 26, 18, 2, '#8a6b58', 'rgba(255,250,240,.2)', 1093);
    }

    furnishEntry(ctx) {
      const parts = [[220, 500, 108, 30], [340, 500, 82, 34], [460, 586, 24, 24]];
      this.shadowPath(ctx, parts, 1100);
      // 长条地毯
      this.rug(ctx, 236, 548, 230, 38, 'rgba(112,62,62,.52)', 1101);
      this.rug(ctx, 86, 356, 78, 150, 'rgba(96,70,64,.40)', 1102);
      // 鞋柜
      this.box(ctx, 220, 500, 108, 30, { fill: '#2e241d', rim: 'rgba(250,244,232,.32)', seed: 1110 });
      this.line(ctx, [[240, 504], [240, 526]], { color: 'rgba(250,244,232,.16)', width: 1, seed: 1111 });
      // 换鞋凳
      this.box(ctx, 340, 500, 82, 34, { fill: '#4a3829', rim: 'rgba(250,244,232,.28)', seed: 1120 });
      this.line(ctx, [[348, 506], [414, 506]], { color: 'rgba(250,244,232,.14)', width: 1, seed: 1121 });
      // 门口的垫子
      this.solid(ctx, 100, 590, 96, 22, 4, '#4a3f34', 'rgba(250,244,232,.22)', 1130);
      // 衣帽钩
      this.line(ctx, [[74, 520], [74, 530]], { color: 'rgba(250,244,232,.3)', width: 1.4, seed: 1131 });
      this.plant(ctx, 470, 590, 0.9);
      // 挂画：贴在北墙上的两道细线
      this.line(ctx, [[248, 500], [298, 500]], { color: 'rgba(210,170,120,.4)', width: 3, seed: 1140 });
      this.line(ctx, [[314, 500], [356, 500]], { color: 'rgba(150,180,190,.35)', width: 3, seed: 1141 });
    }

    drawWalls(ctx) {
      WALLS_M.forEach(([mx, my, mw, mh], i) => {
        const x = X(mx); const y = Y(my); const w = mw * M; const h = mh * M;
        this.fillRough(ctx, [[x, y], [x + w, y], [x + w, y + h], [x, y + h]], WALL, 1200 + i * 3.1, 0.9);
        this.hatch(ctx, [[x, y], [x + w, y], [x + w, y + h], [x, y + h]], {
          gap: 7, angle: -Math.PI / 4, color: 'rgba(250,244,232,.10)', width: 0.9, seed: 1210 + i,
        });
        const horiz = w > h;
        if (horiz) {
          this.line(ctx, [[x, y + 0.6], [x + w, y + 0.6]], { color: WALL_EDGE, width: 1.2, seed: 1220 + i, halo: 0 });
          this.line(ctx, [[x, y + h - 0.6], [x + w, y + h - 0.6]], { color: 'rgba(20,16,14,.55)', width: 1, seed: 1230 + i, halo: 0 });
        } else {
          this.line(ctx, [[x + 0.6, y], [x + 0.6, y + h]], { color: WALL_EDGE, width: 1.2, seed: 1220 + i, halo: 0 });
          this.line(ctx, [[x + w - 0.6, y], [x + w - 0.6, y + h]], { color: 'rgba(20,16,14,.55)', width: 1, seed: 1230 + i, halo: 0 });
        }
      });
      // 外墙轮廓：整张图最重的一根线
      this.inkRect(ctx, HOUSE.x, HOUSE.y, HOUSE.w, HOUSE.h, 'rgba(250,244,232,.62)', 2.8, 1240);
    }

    drawOpenings(ctx) {
      // 窗：墙洞里的一层玻璃 + 窗台
      WINDOWS.forEach((win, i) => {
        const glass = [];
        if (win.wall === 'N' || win.wall === 'S') {
          const y = Y(win.wall === 'N' ? 0 : 8);
          this.fillRough(ctx, [[X(win.a), y - 5], [X(win.b), y - 5], [X(win.b), y + 5], [X(win.a), y + 5]], 'rgba(150,196,206,.5)', 1300 + i, 0.5);
          glass.push([X(win.a), y - 2.5], [X(win.b), y - 2.5]);
          this.line(ctx, glass, { color: 'rgba(220,244,250,.75)', width: 1.4, seed: 1310 + i });
          this.line(ctx, [[X(win.a), y + 2.5], [X(win.b), y + 2.5]], { color: 'rgba(220,244,250,.4)', width: 1, seed: 1311 + i });
          const mid = X((win.a + win.b) / 2);
          this.line(ctx, [[mid, y - 5], [mid, y + 5]], { color: 'rgba(220,244,250,.5)', width: 1.2, seed: 1312 + i });
        } else {
          const x = X(win.wall === 'E' ? 12 : 0);
          this.fillRough(ctx, [[x - 5, Y(win.a)], [x + 5, Y(win.a)], [x + 5, Y(win.b)], [x - 5, Y(win.b)]], 'rgba(150,196,206,.5)', 1300 + i, 0.5);
          this.line(ctx, [[x - 2.5, Y(win.a)], [x - 2.5, Y(win.b)]], { color: 'rgba(220,244,250,.75)', width: 1.4, seed: 1310 + i });
          this.line(ctx, [[x + 2.5, Y(win.a)], [x + 2.5, Y(win.b)]], { color: 'rgba(220,244,250,.4)', width: 1, seed: 1311 + i });
          const mid = Y((win.a + win.b) / 2);
          this.line(ctx, [[x - 5, mid], [x + 5, mid]], { color: 'rgba(220,244,250,.5)', width: 1.2, seed: 1312 + i });
        }
      });
      // 门
      DOORS.forEach((d, i) => {
        const seed = 1400 + i * 5;
        if (d.kind === 'slider') {
          const x = X(12);
          this.fillRough(ctx, [[x - 5, Y(d.a)], [x + 5, Y(d.a)], [x + 5, Y(d.b)], [x - 5, Y(d.b)]], 'rgba(140,180,190,.35)', seed, 0.5);
          for (let k = 0; k < 3; k++) {
            this.line(ctx, [[x - 4, Y(d.a) + 8 + k * 4], [x - 4, Y(d.b) - 8 - k * 4]], {
              color: 'rgba(220,244,250,' + (0.5 - k * 0.12).toFixed(2) + ')', width: 1.2, seed: seed + k,
            });
          }
          this.line(ctx, [[x + 4, Y(d.a)], [x + 4, Y(d.b)]], { color: 'rgba(250,244,232,.55)', width: 2, seed: seed + 4 });
          return;
        }
        if (d.kind === 'open') {
          // 没有门扇的门洞：只画门槛
          if (d.wall === 'H') {
            this.line(ctx, [[X(d.a), Y(d.y) - 3], [X(d.b), Y(d.y) + 3]], { color: 'rgba(250,244,232,.24)', width: 1.2, seed });
          } else {
            this.line(ctx, [[X(d.x) - 3, Y(d.a)], [X(d.x) + 3, Y(d.b)]], { color: 'rgba(250,244,232,.24)', width: 1.2, seed });
          }
          return;
        }
        // 有门扇的门：门槛 + 打开的门扇 + 一道弧
        if (d.wall === 'H') {
          const y = Y(d.y);
          const hinge = X(d.hinge === 'b' ? d.b : d.a);
          const len = (d.b - d.a) * M;
          this.line(ctx, [[X(d.a), y], [X(d.b), y]], { color: 'rgba(250,244,232,.20)', width: 1, seed });
          const dir = d.hinge === 'b' ? -1 : 1;
          this.line(ctx, [[hinge, y], [hinge, y - len]], { color: 'rgba(150,120,90,.8)', width: 4, seed: seed + 1 });
          this.line(ctx, [[hinge, y], [hinge + dir * len * 0.72, y - len * 0.7]], { color: 'rgba(250,244,232,.16)', width: 1, seed: seed + 2, dry: 0.35 });
        } else {
          const x = X(d.x);
          const hinge = Y(d.hinge === 'b' ? d.b : d.a);
          const len = (d.b - d.a) * M;
          this.line(ctx, [[x, Y(d.a)], [x, Y(d.b)]], { color: 'rgba(250,244,232,.20)', width: 1, seed });
          this.line(ctx, [[x, hinge], [x + len, hinge]], { color: 'rgba(150,120,90,.8)', width: 4, seed: seed + 1 });
          this.line(ctx, [[x, hinge], [x + len * 0.7, hinge - len * 0.72]], { color: 'rgba(250,244,232,.16)', width: 1, seed: seed + 2, dry: 0.35 });
        }
      });
    }

    drawBalcony(ctx) {
      const b = BALC;
      // 甲板
      this.fillRough(ctx, [[b.x, b.y], [b.x + b.w, b.y], [b.x + b.w, b.y + b.h], [b.x, b.y + b.h]], '#6a5036', 1500, 1.2);
      for (let y = b.y + 9; y < b.y + b.h; y += 9) {
        this.line(ctx, [[b.x + 2, y], [b.x + b.w - 2, y]], { color: 'rgba(36,24,14,.28)', width: 1, seed: 1501 + y, halo: 0 });
      }
      // 栏杆
      const rx = b.x + b.w - 7;
      this.line(ctx, [[rx, b.y], [rx, b.y + b.h]], { color: 'rgba(250,244,232,.62)', width: 2.4, seed: 1510 });
      this.line(ctx, [[b.x, b.y + b.h - 7], [b.x + b.w, b.y + b.h - 7]], { color: 'rgba(250,244,232,.62)', width: 2.4, seed: 1511 });
      for (let y = b.y + 8; y < b.y + b.h - 6; y += 11) {
        this.line(ctx, [[rx - 5, y], [rx + 1, y]], { color: 'rgba(250,244,232,.30)', width: 1, seed: 1520 + y });
      }
      // 两把椅子 + 小桌
      [[b.x + 8, 340, 32, 30], [b.x + 8, 480, 32, 30]].forEach(([x, y, w, h], i) => {
        this.solid(ctx, x, y, w, h, 7, '#4a3829', 'rgba(250,244,232,.34)', 1530 + i);
        this.line(ctx, [[x + 4, y + h - 6], [x + 4, y + h + 8]], { color: 'rgba(250,244,232,.28)', width: 1.4, seed: 1532 + i });
        this.line(ctx, [[x + w - 4, y + h - 6], [x + w - 4, y + h + 8]], { color: 'rgba(250,244,232,.28)', width: 1.4, seed: 1534 + i });
      });
      this.solid(ctx, b.x + 10, 408, 32, 30, 5, '#423326', 'rgba(250,244,232,.3)', 1540);
      this.solid(ctx, b.x + 18, 416, 12, 12, 5, '#c8a24e', 'rgba(255,244,214,.5)', 1541);
      this.plant(ctx, b.x + 52, b.y + b.h - 12, 0.9);
      this.plant(ctx, b.x + 14, b.y + b.h - 10, 0.75);
    }

    /* ── 时段调色：整张图先 multiply 再补一层光 ── */
    drawGrade(ctx) {
      const ph = this.ph;
      ctx.save();
      ctx.globalCompositeOperation = 'multiply';
      ctx.fillStyle = ph.mul;
      ctx.fillRect(0, 0, SCENE_W, SCENE_H);
      if (ph.lift) {
        ctx.globalCompositeOperation = 'lighter';
        ctx.fillStyle = 'rgba(255,242,220,' + ph.lift.toFixed(2) + ')';
        ctx.fillRect(0, 0, SCENE_W, SCENE_H);
      }
      if (ph.room) {
        // 屋里比屋外再亮一点：白天开窗时室内不该像地窖
        ctx.save();
        ctx.beginPath();
        ctx.rect(HOUSE.x, HOUSE.y, HOUSE.w, HOUSE.h);
        ctx.clip();
        ctx.globalCompositeOperation = 'lighter';
        ctx.fillStyle = 'rgba(255,246,230,' + ph.room.toFixed(3) + ')';
        ctx.fillRect(HOUSE.x, HOUSE.y, HOUSE.w, HOUSE.h);
        ctx.restore();
      }
      ctx.globalCompositeOperation = 'lighter';
      // 从海那一侧压过来的天光
      const hz = ctx.createLinearGradient(SCENE_W, 0, SCENE_W * 0.45, SCENE_H);
      hz.addColorStop(0, ph.haze);
      hz.addColorStop(1, 'rgba(0,0,0,0)');
      ctx.fillStyle = hz;
      ctx.fillRect(0, 0, SCENE_W, SCENE_H);
      ctx.restore();
      if (ph.dim) {
        ctx.save();
        ctx.globalCompositeOperation = 'source-over';
        ctx.fillStyle = ph.dim;
        ctx.fillRect(0, 0, SCENE_W, SCENE_H);
        ctx.restore();
      }
    }

    /* ── 窗玻璃的光：在调色之后，保证时段一变窗就"亮/暗" ── */
    drawGlass(ctx) {
      const ph = this.ph;
      WINDOWS.concat(DOORS.filter((d) => d.kind === 'slider')).forEach((win, i) => {
        ctx.save();
        ctx.globalCompositeOperation = 'lighter';
        const a = ph.key === 'day' ? 0.35 : ph.key === 'dawn' ? 0.30 : ph.key === 'dusk' ? 0.34 : ph.key === 'night' ? 0.22 : 0.12;
        if (win.wall === 'N' || win.wall === 'S') {
          const y = Y(win.wall === 'N' ? 0 : 8);
          const g = ctx.createLinearGradient(0, y - 10, 0, y + 26);
          g.addColorStop(0, 'rgba(' + ph.sun.color + ',' + a.toFixed(2) + ')');
          g.addColorStop(1, 'rgba(' + ph.sun.color + ',0)');
          ctx.fillStyle = g;
          ctx.fillRect(X(win.a), y - 10, X(win.b) - X(win.a), 36);
        } else {
          const x = X(win.wall === 'E' ? 12 : 0);
          const g = ctx.createLinearGradient(x - (win.wall === 'E' ? 26 : -26), 0, x, 0);
          g.addColorStop(0, 'rgba(' + ph.sun.color + ',0)');
          g.addColorStop(1, 'rgba(' + ph.sun.color + ',' + a.toFixed(2) + ')');
          ctx.fillStyle = g;
          ctx.fillRect(x - (win.wall === 'E' ? 26 : 0), Y(win.a), 26, Y(win.b) - Y(win.a));
        }
        ctx.restore();
        void i;
      });
    }

    drawGrain(ctx) {
      if (!this.paperSoft) this.paperSoft = noiseTile(128, 24, 255);
      if (!this.paperMid) this.paperMid = noiseTile(37, 18, 255);
      ctx.save();
      ctx.globalCompositeOperation = 'multiply';
      ctx.globalAlpha = 0.11;
      ctx.fillStyle = ctx.createPattern(this.paperSoft, 'repeat');
      ctx.fillRect(0, 0, SCENE_W, SCENE_H);
      ctx.globalAlpha = 0.08;
      ctx.fillStyle = ctx.createPattern(this.paperMid, 'repeat');
      ctx.fillRect(0, 0, SCENE_W, SCENE_H);
      ctx.restore();
    }

    /* ════════════════════════ 动态层 ════════════════════════ */
    drawLive(ctx) {
      this.drawSeaGlints(ctx);
      this.drawLamps(ctx);
      this.drawHer(ctx);
      this.drawSelection(ctx);
      this.drawMist(ctx);
      this.drawDust(ctx);
      this.drawLabels(ctx);
      this.drawFocusFx(ctx);
    }

    lampLevel() {
      if (this.asleep) return 0;
      const ph = this.phase();
      return ph.lamp;
    }

    drawLamps(ctx) {
      const level = this.lampLevel();
      if (level <= 0.01) return;
      ctx.save();
      ctx.globalCompositeOperation = 'lighter';
      LAMPS.forEach((l, i) => {
        const flick = 0.93 + 0.07 * Math.sin(this.t * (1.4 + i * 0.17) + i * 2.1);
        const a = l.a * level * flick;
        const g = ctx.createRadialGradient(l.x, l.y, 1, l.x, l.y, l.r);
        g.addColorStop(0, 'rgba(255,206,146,' + (a * 1.1).toFixed(3) + ')');
        g.addColorStop(0.42, 'rgba(255,190,124,' + (a * 0.34).toFixed(3) + ')');
        g.addColorStop(1, 'rgba(255,180,110,0)');
        ctx.fillStyle = g;
        ctx.beginPath();
        ctx.arc(l.x, l.y, l.r, 0, TAU);
        ctx.fill();
        // 地上的一小滩
        ctx.save();
        ctx.translate(l.x, l.y + 6);
        ctx.scale(1.35, 0.7);
        const p = ctx.createRadialGradient(0, 0, 1, 0, 0, l.r * 0.85);
        p.addColorStop(0, 'rgba(255,200,140,' + (a * 0.42).toFixed(3) + ')');
        p.addColorStop(1, 'rgba(255,180,110,0)');
        ctx.fillStyle = p;
        ctx.beginPath();
        ctx.arc(0, 0, l.r * 0.85, 0, TAU);
        ctx.fill();
        ctx.restore();
      });
      ctx.restore();
    }

    drawSeaGlints(ctx) {
      ctx.save();
      ctx.globalCompositeOperation = 'lighter';
      for (let i = 0; i < 7; i++) {
        const ph = this.t * 0.45 + i * 1.9;
        const x = 1078 + ((this.t * (7 + i * 2) + i * 70) % 116);
        const y = 40 + ((i * 97 + this.t * 9) % 600);
        const a = 0.10 + 0.10 * (0.5 + 0.5 * Math.sin(ph * 1.3));
        ctx.strokeStyle = 'rgba(226,246,252,' + a.toFixed(3) + ')';
        ctx.lineWidth = 1.4;
        ctx.beginPath();
        ctx.moveTo(x, y);
        ctx.lineTo(x + 9 + Math.sin(ph) * 3, y + 1.5);
        ctx.stroke();
      }
      // 岸边的泡沫在涌
      for (let k = 0; k < 2; k++) {
        const ph = this.t * 0.7 + k * 2.4;
        ctx.strokeStyle = 'rgba(240,250,252,' + (0.10 + 0.06 * (0.5 + 0.5 * Math.sin(ph))).toFixed(3) + ')';
        ctx.lineWidth = 1.6;
        ctx.beginPath();
        for (let y = 0; y <= 675; y += 14) {
          const x = 1062 + Math.sin(y * 0.04 + ph) * 4 - k * 9;
          if (y === 0) ctx.moveTo(x, y); else ctx.lineTo(x, y);
        }
        ctx.stroke();
      }
      ctx.restore();
    }

    herSpot(st) {
      const rid = st.room;
      const pose = st.pose || '';
      if (rid && SPOTS[rid]) {
        const sp = SPOTS[rid];
        if (sp[pose]) return sp[pose];
        return sp.floor || sp.sofa || sp.door || SPOTS.entry.door;
      }
      // 出门去别的 8 个地点：站在门口外的小路上（避开左下角图例）
      return [470, 648];
    }

    drawHer(ctx) {
      const st = this.data.state;
      if (!st) return;
      const at = this.herSpot(st);
      const zoom = this.cam.zoom;
      const sc = clamp(Math.sqrt(0.62 / zoom), 1, 1.45);
      const bob = Math.sin(this.t * 1.5) * 1.1;
      const x = at[0];
      const y = at[1] + bob;
      const lie = /^(sleep|lie|nap)$/.test(st.pose || '');
      const swim = st.room === 'shallows' || st.room === 'beach';
      const glow = 0.62 + 0.18 * Math.sin(this.t * 2.1);

      ctx.save();
      // 光晕
      ctx.globalCompositeOperation = 'lighter';
      const g = ctx.createRadialGradient(x, y - 10, 1, x, y - 10, 60 * sc);
      g.addColorStop(0, 'rgba(214,236,255,' + (0.20 * glow).toFixed(3) + ')');
      g.addColorStop(0.42, 'rgba(214,236,255,' + (0.06 * glow).toFixed(3) + ')');
      g.addColorStop(1, 'rgba(214,236,255,0)');
      ctx.fillStyle = g;
      ctx.beginPath();
      ctx.arc(x, y - 10, 60 * sc, 0, TAU);
      ctx.fill();
      ctx.restore();

      // 脚下的光环（她在动的时候会轻轻呼吸）
      const rr = 18 + Math.sin(this.t * 2.1) * 2;
      ctx.save();
      ctx.strokeStyle = 'rgba(226,240,255,' + (0.26 * glow).toFixed(3) + ')';
      ctx.lineWidth = 1.4;
      ctx.beginPath();
      ctx.ellipse(x, y + 2, rr * sc, rr * 0.32 * sc, 0, 0, TAU);
      ctx.stroke();
      ctx.restore();

      // 影子
      ctx.fillStyle = 'rgba(0,0,0,.34)';
      ctx.beginPath();
      ctx.ellipse(x + 2 * sc, y + 3 * sc, 12 * sc, 3.2 * sc, 0, 0, TAU);
      ctx.fill();

      const white = '#eef6ff';
      ctx.save();
      ctx.translate(x, y);
      ctx.scale(sc, sc);
      ctx.lineCap = 'round';
      ctx.strokeStyle = 'rgba(18,26,34,.55)';
      ctx.fillStyle = white;
      if (lie) {
        // 躺着：一条横过来的小人 + 被子鼓包
        ctx.beginPath();
        ctx.ellipse(0, -2, 20, 7, -0.12, 0, TAU);
        ctx.fill();
        ctx.beginPath();
        ctx.ellipse(-15, -4, 6.4, 5.6, 0, 0, TAU);
        ctx.fill();
        ctx.strokeStyle = 'rgba(18,26,34,.4)';
        ctx.lineWidth = 1.4;
        ctx.beginPath();
        ctx.arc(-15, -4, 6.4, 0, TAU);
        ctx.stroke();
        // 尾巴
        ctx.strokeStyle = white;
        ctx.lineWidth = 3;
        ctx.beginPath();
        ctx.moveTo(16, -2);
        ctx.bezierCurveTo(26, -6, 30, -14, 24, -18);
        ctx.stroke();
      } else {
        // 头
        ctx.beginPath();
        ctx.arc(0, -20, 7, 0, TAU);
        ctx.fill();
        ctx.strokeStyle = 'rgba(18,26,34,.5)';
        ctx.lineWidth = 1.2;
        ctx.stroke();
        // 头发两缕
        ctx.strokeStyle = white;
        ctx.lineWidth = 1.9;
        ctx.beginPath();
        ctx.moveTo(-5, -24);
        ctx.quadraticCurveTo(-11, -29, -9, -35);
        ctx.moveTo(5, -24);
        ctx.quadraticCurveTo(10, -30, 8, -35);
        ctx.stroke();
        // 肩/身体
        ctx.fillStyle = white;
        ctx.beginPath();
        ctx.moveTo(-7.5, -12);
        ctx.quadraticCurveTo(-10, -2, -8, 5);
        ctx.quadraticCurveTo(0, 8, 8, 5);
        ctx.quadraticCurveTo(10, -2, 7.5, -12);
        ctx.closePath();
        ctx.fill();
        ctx.strokeStyle = 'rgba(18,26,34,.45)';
        ctx.lineWidth = 1.1;
        ctx.stroke();
        // 尾巴
        ctx.strokeStyle = white;
        ctx.lineWidth = 3;
        ctx.beginPath();
        ctx.moveTo(6, -6);
        ctx.bezierCurveTo(16, -9, 20, -18, 15, -25);
        ctx.stroke();
        if (swim) {
          ctx.strokeStyle = 'rgba(230,248,255,.45)';
          ctx.lineWidth = 1.2;
          ctx.beginPath();
          ctx.arc(0, 4, 15, 0.15 * Math.PI, 0.85 * Math.PI);
          ctx.stroke();
        }
      }
      ctx.restore();

      // 睡着了的小 z
      if (lie) {
        ctx.save();
        ctx.font = '600 13px "PingFang SC","Microsoft YaHei",sans-serif';
        ctx.fillStyle = 'rgba(226,240,255,' + (0.35 + 0.15 * Math.sin(this.t * 1.6)).toFixed(3) + ')';
        ctx.fillText('z', x + 16 * sc, y - 16 * sc - (this.t * 6 % 12));
        ctx.font = '600 10px "PingFang SC","Microsoft YaHei",sans-serif';
        ctx.fillText('z', x + 23 * sc, y - 24 * sc - (this.t * 6 % 12));
        ctx.restore();
      }
    }

    drawSelection(ctx) {
      if (this.mode === 'room' && this.focusId) {
        const r = ROOMS[this.focusId];
        ctx.save();
        ctx.fillStyle = 'rgba(6,9,13,.56)';
        ctx.beginPath();
        ctx.rect(-200, -200, SCENE_W + 400, SCENE_H + 400);
        r.rects.forEach(([x, y, w, h]) => ctx.rect(x, y, w, h));
        ctx.fill('evenodd');
        ctx.restore();
        r.rects.forEach(([x, y, w, h]) => {
          this.inkRect(ctx, x, y, w, h, 'rgba(255,224,180,.55)', 1.8, 1900 + x * 0.01);
        });
        return;
      }
      const id = this.focusId || this.hover;
      if (!id) return;
      const r = ROOMS[id];
      if (!r) return;
      const active = this.focusId === id;
      ctx.save();
      ctx.fillStyle = active ? 'rgba(255,236,206,.09)' : 'rgba(255,240,214,.045)';
      r.rects.forEach(([x, y, w, h]) => ctx.fillRect(x, y, w, h));
      ctx.restore();
      r.rects.forEach(([x, y, w, h]) => {
        this.inkRect(ctx, x, y, w, h, active ? 'rgba(255,226,180,.66)' : 'rgba(250,244,232,.34)', active ? 2.2 : 1.5, 1950 + x * 0.01);
      });
    }

    drawMist(ctx) {
      if (this.ph.key !== 'dawn') return;
      for (let i = 0; i < 2; i++) {
        const y = 560 + i * 52;
        const g = ctx.createLinearGradient(0, y, 0, y + 80);
        g.addColorStop(0, 'rgba(230,220,204,0)');
        g.addColorStop(0.5, 'rgba(230,220,204,0.055)');
        g.addColorStop(1, 'rgba(230,220,204,0)');
        ctx.fillStyle = g;
        const dx = Math.sin(this.t * 0.1 + i) * 30;
        ctx.fillRect(dx - 30, y, SCENE_W + 60, 80);
      }
    }

    drawDust(ctx) {
      ctx.save();
      ctx.fillStyle = 'rgba(255,246,226,.7)';
      this.dust.forEach((d) => {
        ctx.globalAlpha = 0.10 + 0.18 * (0.5 + 0.5 * Math.sin(this.t * 1.2 + d.ph));
        ctx.beginPath();
        ctx.arc(d.x, d.y, d.r, 0, TAU);
        ctx.fill();
      });
      ctx.restore();
    }

    drawLabels(ctx) {
      const zoom = this.cam.zoom;
      const fs = clamp(11 / zoom, 16, 30);
      ctx.save();
      ctx.textBaseline = 'middle';
      ctx.textAlign = 'center';
      ctx.font = '600 ' + fs.toFixed(1) + 'px "PingFang SC","Microsoft YaHei",sans-serif';
      if ('letterSpacing' in ctx) ctx.letterSpacing = (fs * 0.12).toFixed(1) + 'px';
      ROOM_ORDER.forEach((id) => {
        if (this.mode === 'room' && id !== this.focusId) return;
        const r = ROOMS[id];
        if (!r) return;
        const active = this.focusId === id;
        const here = this.data.state && this.data.state.room === id;
        const outdoor = !!r.outdoor;
        const alpha = this.mode === 'room' ? 0.96 : active ? 1 : here ? 0.98 : outdoor ? 0.72 : 0.9;
        ctx.shadowColor = 'rgba(8,10,12,.9)';
        ctx.shadowBlur = 6;
        ctx.fillStyle = outdoor
          ? 'rgba(255,250,238,' + (alpha * 0.9).toFixed(3) + ')'
          : 'rgba(255,248,232,' + alpha.toFixed(3) + ')';
        ctx.fillText(r.name, r.label[0], r.label[1]);
        if (here && !outdoor && this.mode !== 'room') {
          const tw = ctx.measureText(r.name).width;
          ctx.shadowBlur = 0;
          ctx.strokeStyle = 'rgba(255,206,146,.8)';
          ctx.lineWidth = 1.4;
          ctx.beginPath();
          ctx.moveTo(r.label[0] - tw / 2 - 4, r.label[1] + fs * 0.72);
          ctx.lineTo(r.label[0] + tw / 2 + 4, r.label[1] + fs * 0.72);
          ctx.stroke();
        }
      });
      ctx.restore();
    }

    drawFocusFx(ctx) {
      if (this.mode !== 'room' || !this.focusId) return;
      const st = this.data.state;
      if (!st) return;
      const id = this.focusId;
      const ph = this.ph;
      ctx.save();
      if (id === 'kitchen' && (st.pose === 'cook' || st.pose === 'taste')) {
        for (let i = 0; i < 3; i++) {
          const x = 430 + i * 9;
          const t = (this.t * 0.5 + i * 0.7) % 1;
          ctx.strokeStyle = 'rgba(255,244,230,' + (0.22 * (1 - t)).toFixed(3) + ')';
          ctx.lineWidth = 2.2;
          ctx.beginPath();
          ctx.moveTo(x, 340 - t * 34);
          ctx.quadraticCurveTo(x + 6, 328 - t * 34, x, 318 - t * 34);
          ctx.stroke();
        }
      } else if (id === 'bathroom' && st.pose === 'bath') {
        for (let i = 0; i < 3; i++) {
          const x = 400 + i * 34;
          const t = (this.t * 0.35 + i * 0.6) % 1;
          ctx.strokeStyle = 'rgba(255,250,244,' + (0.18 * (1 - t)).toFixed(3) + ')';
          ctx.lineWidth = 2;
          ctx.beginPath();
          ctx.moveTo(x, 120 - t * 40);
          ctx.quadraticCurveTo(x + 7, 108 - t * 40, x, 96 - t * 40);
          ctx.stroke();
        }
      } else if (id === 'balcony' && st.pose === 'lean') {
        for (let i = 0; i < 3; i++) {
          const y = 440 + i * 22;
          ctx.strokeStyle = 'rgba(230,246,255,.16)';
          ctx.lineWidth = 1.2;
          ctx.beginPath();
          ctx.moveTo(930 + Math.sin(this.t + i) * 6, y);
          ctx.quadraticCurveTo(950, y - 5, 968, y);
          ctx.stroke();
        }
      } else if (id === 'bedroom' && (st.pose === 'sleep' || st.pose === 'read' || st.pose === 'phone')) {
        // 床头灯已经由 lamps 处理；这里只加一点被窝的起伏
        ctx.strokeStyle = 'rgba(255,244,230,' + (0.14 + 0.04 * Math.sin(this.t * 1.4)).toFixed(3) + ')';
        ctx.lineWidth = 1.4;
        ctx.beginPath();
        ctx.moveTo(200, 196);
        ctx.quadraticCurveTo(250, 190 + Math.sin(this.t * 1.4) * 2, 300, 196);
        ctx.stroke();
      }
      void ph;
      ctx.restore();
    }

    /* ── 画布级氛围 ── */
    drawVignette(ctx) {
      const g = ctx.createRadialGradient(this.w / 2, this.h / 2, Math.min(this.w, this.h) * 0.26,
        this.w / 2, this.h / 2, Math.max(this.w, this.h) * 0.78);
      g.addColorStop(0, 'rgba(0,0,0,0)');
      g.addColorStop(0.72, 'rgba(0,0,0,.16)');
      g.addColorStop(1, 'rgba(0,0,0,.42)');
      ctx.fillStyle = g;
      ctx.fillRect(0, 0, this.w, this.h);
    }

    drawNoise(ctx) {
      if (!this.grainTile) this.grainTile = whiteTile(128);
      if (!this.grainPat) this.grainPat = ctx.createPattern(this.grainTile, 'repeat');
      if (!this.grainPat) return;
      ctx.save();
      ctx.globalCompositeOperation = 'lighter';
      ctx.globalAlpha = 0.030;
      ctx.fillStyle = this.grainPat;
      ctx.fillRect(0, 0, this.w, this.h);
      ctx.globalCompositeOperation = 'multiply';
      ctx.globalAlpha = 0.028;
      ctx.fillStyle = this.grainPat;
      ctx.fillRect(0, 0, this.w, this.h);
      ctx.restore();
    }

    /* ════════════════════════ 笔刷工具 ════════════════════════ */
    brush(ctx, pts, opt) {
      const o = opt || {};
      const col = parseColor(o.color);
      const w = o.width == null ? 1.8 : o.width;
      const alpha = clamp((o.alpha == null ? 1 : o.alpha) * col.a, 0, 1);
      if (alpha < 0.004 || w <= 0.05 || !pts || pts.length < 2) return;
      const seed = o.seed || 1;
      const taper = o.taper == null ? 0.42 : o.taper;
      const fade = o.fade == null ? 0.28 : o.fade;
      const path = walk(pts, seed, o.wob == null ? 1.15 : o.wob, o.rough == null ? 0.85 : o.rough, o.closed);
      if (path.length < 2) return;
      const D = w * 2.0;
      const step = Math.max(0.4, D * 0.23);
      if (o.halo !== false) {
        ctx.save();
        ctx.globalAlpha = clamp(alpha * (o.halo == null ? 0.16 : o.halo), 0, 1);
        ctx.strokeStyle = 'rgba(' + col.rgb + ',1)';
        ctx.lineWidth = w * 2.5;
        ctx.lineCap = 'round';
        ctx.lineJoin = 'round';
        ctx.beginPath();
        for (let i = 0; i < pts.length; i++) {
          if (i) ctx.lineTo(pts[i][0], pts[i][1]); else ctx.moveTo(pts[i][0], pts[i][1]);
        }
        ctx.stroke();
        ctx.restore();
      }
      let total = 0;
      for (let i = 1; i < path.length; i++) total += Math.hypot(path[i][0] - path[i - 1][0], path[i][1] - path[i - 1][1]) || 0;
      if (total < 0.001) return;
      let dist = 0;
      for (let i = 0; i < path.length - 1; i++) {
        const a = path[i];
        const b = path[i + 1];
        const dx = b[0] - a[0];
        const dy = b[1] - a[1];
        const len = Math.hypot(dx, dy);
        if (len < 0.0001) continue;
        const ang = Math.atan2(dy, dx);
        let ai = Math.round((ang / Math.PI) * TIP_ANGLES) % TIP_ANGLES;
        if (ai < 0) ai += TIP_ANGLES;
        const tipA = tipAt(col.rgb, ai, 0);
        const tipB = tipAt(col.rgb, ai, 1);
        const cnt = Math.max(1, Math.ceil(len / step));
        for (let k = 0; k < cnt; k++) {
          const t = (k + 0.5) / cnt;
          const u = (dist + len * t) / total;
          let pr = 1;
          if (taper > 0) {
            const e = Math.min(1, Math.min(u, 1 - u) / 0.085);
            pr = 1 - taper * (1 - e * e * (3 - 2 * e));
            pr *= 0.88 + 0.12 * Math.sin(Math.PI * u);
          }
          const r1 = rnd(seed + i * 4.13 + k * 1.77);
          if (o.dry && r1 < o.dry) continue;
          const size = D * pr * (0.85 + rnd(seed + i * 2.31 + k * 3.19) * 0.32);
          const tip = r1 < 0.5 ? tipA : tipB;
          const fv = fade > 0 ? 1 - fade * (0.5 + 0.5 * Math.sin(u * 7.5 + seed * 1.3)) : 1;
          ctx.globalAlpha = clamp(alpha * fv * (0.5 + rnd(seed + i * 5.97 + k * 2.71) * 0.55), 0, 1);
          ctx.drawImage(tip, a[0] + dx * t - size / 2, a[1] + dy * t - size / 2, size, size);
        }
        dist += len;
      }
      ctx.globalAlpha = 1;
    }

    scratch(ctx, pts, opt) {
      const o = opt || {};
      if (!pts || pts.length < 2) return;
      const col = parseColor(o.color);
      const w = o.width == null ? 1.1 : o.width;
      const alpha = clamp((o.alpha == null ? 1 : o.alpha) * col.a, 0, 1);
      if (alpha < 0.004) return;
      const seed = o.seed || 1;
      const fade = o.fade == null ? 0.3 : o.fade;
      const path = walk(pts, seed, o.wob == null ? 1 : o.wob, o.rough == null ? 0.8 : o.rough, o.closed);
      if (path.length < 2) return;
      ctx.save();
      ctx.strokeStyle = 'rgba(' + col.rgb + ',1)';
      ctx.lineCap = 'round';
      ctx.lineJoin = 'round';
      for (let pass = 0; pass < 2; pass++) {
        const chunk = Math.max(3, Math.round(path.length / 4));
        for (let s = 0; s < path.length - 1; s += chunk) {
          const end = Math.min(path.length - 1, s + chunk);
          const u = s / (path.length - 1);
          ctx.globalAlpha = clamp(
            alpha * (pass ? 0.42 : 0.86) * (1 - fade * (0.5 + 0.5 * Math.sin(u * 9.1 + seed * 1.7))),
            0, 1);
          ctx.lineWidth = w * (pass ? 0.62 : 1);
          ctx.beginPath();
          for (let i = s; i <= end; i++) {
            const jx = (rnd(seed + i * 1.91 + pass * 7.7) - 0.5) * 0.95;
            const jy = (rnd(seed + i * 2.73 + pass * 3.3) - 0.5) * 0.95;
            if (i === s) ctx.moveTo(path[i][0] + jx, path[i][1] + jy);
            else ctx.lineTo(path[i][0] + jx, path[i][1] + jy);
          }
          ctx.stroke();
        }
      }
      ctx.restore();
    }

    line(ctx, pts, opt) {
      const o = opt || {};
      if ((o.width == null ? 1.5 : o.width) < 1.45) return this.scratch(ctx, pts, o);
      return this.brush(ctx, pts, o);
    }

    inkRect(ctx, x, y, w, h, color, width, seed) {
      const s = seed == null ? x * 0.013 + y * 0.027 : seed;
      const o = 1.5 + rnd(s + 0.5) * 2.6;
      const q = { color, width };
      this.line(ctx, [[x - o, y + 0.3], [x + w + o * 0.6, y - 0.4]], Object.assign({ seed: s }, q));
      this.line(ctx, [[x + w - 0.3, y - o * 0.6], [x + w + 0.4, y + h + o]], Object.assign({ seed: s + 3.1 }, q));
      this.line(ctx, [[x + w + o * 0.7, y + h + 0.3], [x - o, y + h - 0.3]], Object.assign({ seed: s + 6.3 }, q));
      this.line(ctx, [[x + 0.3, y + h + o * 0.8], [x - 0.3, y - o]], Object.assign({ seed: s + 9.7 }, q));
    }

    fillRough(ctx, pts, color, seed, amp) {
      if (!pts || pts.length < 3) return;
      const path = walk(pts, seed || 1, amp == null ? 1.1 : amp, 0.7, true);
      ctx.beginPath();
      for (let i = 0; i < path.length; i++) {
        if (i) ctx.lineTo(path[i][0], path[i][1]); else ctx.moveTo(path[i][0], path[i][1]);
      }
      ctx.closePath();
      ctx.fillStyle = color;
      ctx.fill();
    }

    wash(ctx, x, y, w, h, seed, rgb, alpha) {
      ctx.save();
      ctx.beginPath();
      ctx.rect(x, y, w, h);
      ctx.clip();
      for (let i = 0; i < 4; i++) {
        const cx = x + rnd(seed + i * 3.7) * w;
        const cy = y + rnd(seed + i * 5.1) * h;
        const rr = (0.3 + rnd(seed + i * 7.3) * 0.55) * Math.max(w, h);
        const g = ctx.createRadialGradient(cx, cy, 0, cx, cy, rr);
        g.addColorStop(0, 'rgba(' + rgb + ',' + alpha.toFixed(3) + ')');
        g.addColorStop(1, 'rgba(' + rgb + ',0)');
        ctx.fillStyle = g;
        ctx.fillRect(x, y, w, h);
      }
      ctx.restore();
    }

    hatch(ctx, pts, opt) {
      const o = opt || {};
      if (!pts || pts.length < 3) return;
      const gap = o.gap == null ? 7 : o.gap;
      const ang = o.angle == null ? -Math.PI / 4 : o.angle;
      let minX = Infinity; let minY = Infinity; let maxX = -Infinity; let maxY = -Infinity;
      pts.forEach((p) => {
        minX = Math.min(minX, p[0]); minY = Math.min(minY, p[1]);
        maxX = Math.max(maxX, p[0]); maxY = Math.max(maxY, p[1]);
      });
      const cx = (minX + maxX) / 2;
      const cy = (minY + maxY) / 2;
      const r = Math.hypot(maxX - minX, maxY - minY) / 2 + gap;
      const dx = Math.cos(ang);
      const dy = Math.sin(ang);
      const nx = -dy;
      const ny = dx;
      ctx.save();
      ctx.beginPath();
      pts.forEach((p, i) => (i ? ctx.lineTo(p[0], p[1]) : ctx.moveTo(p[0], p[1])));
      ctx.closePath();
      ctx.clip();
      const count = Math.ceil((r * 2) / gap);
      for (let i = 0; i <= count; i++) {
        const off = -r + i * gap;
        const bx = cx + nx * off;
        const by = cy + ny * off;
        this.line(ctx, [[bx - dx * r, by - dy * r], [bx + dx * r, by + dy * r]], {
          color: o.color || 'rgba(246,240,228,.10)',
          width: o.width == null ? 1.15 : o.width,
          seed: (o.seed || 1) + i * 1.7,
          fade: 0.55,
          halo: 0,
        });
      }
      ctx.restore();
    }

    solid(ctx, x, y, w, h, rad, fill, rim, seed) {
      const s = seed == null ? x * 0.021 + y * 0.037 : seed;
      this.fillRough(ctx, roundPoints(x, y, w, h, rad), fill, s, 1.4);
      if (rim) {
        this.line(ctx, [[x + 2, y + 0.6], [x + w - 2, y + 0.8]], { color: rim, width: 1.6, seed: s + 1.7, halo: 0 });
      }
    }

    /* 给 studio / 验收用 */
    stats() {
      return {
        bakeMs: this.bakeMs,
        phase: this.ph.key,
        phaseLabel: this.ph.label,
        zoom: Number(this.cam.zoom.toFixed(3)),
        mode: this.mode,
        mounted: this.mounted,
        layer: !!this.layer,
        focus: this.focusId,
        asleep: this.asleep,
        lamps: this.lampLevel(),
      };
    }

    roomCenter(id) {
      const b = this.boundsOf(id);
      if (!b) return null;
      return [b.x + b.w / 2, b.y + b.h / 2];
    }

    roomInfo(id) {
      const r = ROOMS[id];
      if (!r) return null;
      return { id, name: r.name, icon: r.icon, area: r.area, outdoor: !!r.outdoor };
    }

    /* 给第一人称借笔刷：只读暴露绑定好的画法，不改俯视绘制 */
    brushApi() {
      return {
        line: this.line.bind(this),
        brush: this.brush.bind(this),
        scratch: this.scratch.bind(this),
        fillRough: this.fillRough.bind(this),
        inkRect: this.inkRect.bind(this),
        wash: this.wash.bind(this),
        hatch: this.hatch.bind(this),
        solid: this.solid.bind(this),
        palette: { INK, WALL, WALL_EDGE },
      };
    }
  }

  const inst = new HouseGod();
  global.HouseGod = inst;
  global.HousePhase = { of: phaseOf, minutes: minutesOf, list: PHASES };
  /* 第一人称 / 调试用：米制布局与笔刷（不改俯视绘制） */
  global.HouseLayout = {
    ROOMS, ROOM_ORDER, WALLS_M, WINDOWS, DOORS, SPOTS, LAMPS, BALC, HOUSE, M, OX, OY, X, Y,
    phases: PHASES, phaseOf, minutesOf, brush: () => inst.brushApi(),
  };
}(window));
