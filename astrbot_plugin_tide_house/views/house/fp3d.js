/* 大平层 · 第一人称探房（2026-11-17 第五轮）
 *
 * 设计文档 §8 第 2 种镜头：站在房间里看，每间几个固定观察点（门口 / 窗边 / 角落），
 * 门洞上有 chip 去隔壁；不做自由行走、不做拖拽旋转、不做滚轮/双指缩放。
 *
 * 实现：
 *   · 1 单位 = 1 米；眼高 1.55，层高 2.8，水平 FOV 70°
 *   · 相机 yaw：0 = 朝北(-z)，90 = 朝东(+x)，180 = 朝南，270 = 朝西
 *   · 静态层：按「房间 × 观察点 × 时段」烘一张离屏画布（墙 / 地板 / 家具 / 窗光 / 纸纹）
 *   · 动态层：她、灯、尘埃、窗光微动，requestAnimationFrame；切走/通话时停
 *   · 所有随机量用 rnd(seed)，刷新十次一致
 *
 * 对外：window.HouseFP
 *   mount(data) / setData(data) / setClock('21:30') / setVisible(bool)
 *   enter(roomId, pointIndex) / exit() / pointAt(i) / doorTo(roomId)
 *   points() / doors() / info() / stats()
 *   onChange(kind, detail) 由 studio.js 接：kind = 'enter' | 'point' | 'door' | 'exit'
 *   onTopDown(roomId) 由 studio.js 接：切回俯视独占
 */
(function (global) {
  'use strict';

  const EYE = 1.55;
  const CEIL = 2.8;
  const FOV = (78 * Math.PI) / 180;
  const NEAR = 0.06;
  const TAU = Math.PI * 2;

  const LAYOUT = global.HouseLayout || null;
  const LM = LAYOUT ? LAYOUT.M : 70;
  const LOX = LAYOUT ? LAYOUT.OX : 60;
  const LOY = LAYOUT ? LAYOUT.OY : 57;
  const toM = (px, py) => [(px - LOX) / LM, (py - LOY) / LM];

  /* ────────────────────────────── 房间壳 ────────────────────────────── */
  const ROOMS = {
    bedroom: {
      name: '她的房间', icon: '🛏', area: '4.06 × 3.76 米',
      parts: [[0.14, 4.20, 0.14, 3.90]], floor: 'wood', wall: '#efe7d9', trim: '#d9cdb9',
    },
    bathroom: {
      name: '卫生间', icon: '🛁', area: '2.40 × 3.76 米',
      parts: [[4.20, 6.60, 0.14, 3.90]], floor: 'tile', wall: '#e8f0f0', trim: '#c8d8d8',
    },
    kitchen: {
      name: '厨房', icon: '🍳', area: '4.00 × 2.40 米',
      parts: [[2.00, 6.00, 3.90, 6.30]], floor: 'tile', wall: '#e9eee7', trim: '#c9d5c9',
    },
    entry: {
      name: '走廊', icon: '🚪', area: 'L 形 · 走廊',
      parts: [[0.14, 2.00, 3.90, 7.86], [2.00, 6.00, 6.30, 7.86]], floor: 'stone', wall: '#eee8dd', trim: '#d3cab8',
    },
    living: {
      name: '客厅', icon: '🛋', area: 'L 形 · 南厅 + 餐区',
      parts: [[6.00, 11.86, 3.90, 7.86], [6.60, 11.86, 0.14, 3.90]], floor: 'wood', wall: '#efe8da', trim: '#d8cdb9',
    },
    balcony: {
      name: '阳台', icon: '🌿', area: '1.20 × 4.10 米',
      parts: [[12.07, 13.27, 3.90, 8.00]], floor: 'deck', wall: '#e7e0d2', trim: '#cbbfa9', outdoor: true,
    },
  };

  /* 观察点：每间 2~4 个，都是固定机位；默认第一个 */
  const POINTS = {
    bedroom: [
      { x: 1.90, z: 3.60, yaw: 10, pitch: 5, label: '门口' },
      { x: 2.45, z: 2.75, yaw: 0, pitch: 7, label: '床尾' },
      { x: 0.95, z: 3.55, yaw: 35, pitch: 6, label: '衣柜角' },
    ],
    bathroom: [
      { x: 4.78, z: 3.42, yaw: 0, pitch: 8, label: '门口' },
      { x: 5.95, z: 2.45, yaw: 300, pitch: 6, label: '台盆边' },
    ],
    kitchen: [
      { x: 2.55, z: 5.05, yaw: 90, pitch: 7, label: '走廊门' },
      { x: 5.55, z: 5.05, yaw: 270, pitch: 7, label: '客厅口' },
      { x: 3.70, z: 5.85, yaw: 0, pitch: 6, label: '备餐台' },
    ],
    living: [
      { x: 6.30, z: 7.00, yaw: 45, pitch: 7, label: '走廊口' },
      { x: 11.25, z: 6.00, yaw: 270, pitch: 6, label: '阳台边' },
      { x: 6.35, z: 4.50, yaw: 115, pitch: 6, label: '厨房口' },
      { x: 7.70, z: 3.45, yaw: 10, pitch: 7, label: '餐区' },
    ],
    entry: [
      { x: 1.45, z: 7.00, yaw: 0, pitch: 7, label: '门口' },
      { x: 1.50, z: 6.20, yaw: 90, pitch: 6, label: '拐角' },
      { x: 5.50, z: 7.10, yaw: 90, pitch: 6, label: '客厅端' },
    ],
    balcony: [
      { x: 12.20, z: 6.20, yaw: 92, pitch: 8, label: '推拉门' },
      { x: 12.80, z: 4.20, yaw: 160, pitch: 7, label: '北端' },
    ],
  };

  /* 门洞 chip：点了就切到隔壁房间的默认观察点；exit = 回全屋 */
  const DOORS = {
    bedroom: [
      { to: 'entry', label: '→ 走廊' },
      { to: 'bathroom', label: '→ 卫生间' },
    ],
    bathroom: [{ to: 'bedroom', label: '→ 她的房间' }],
    kitchen: [
      { to: 'entry', label: '→ 走廊' },
      { to: 'living', label: '→ 客厅' },
    ],
    living: [
      { to: 'entry', label: '→ 走廊' },
      { to: 'kitchen', label: '→ 厨房' },
      { to: 'balcony', label: '→ 阳台' },
    ],
    entry: [
      { exit: true, label: '→ 全屋' },
      { to: 'bedroom', label: '→ 她的房间' },
      { to: 'kitchen', label: '→ 厨房' },
      { to: 'living', label: '→ 客厅' },
    ],
    balcony: [{ to: 'living', label: '→ 客厅' }],
  };

  /* ────────────────────────────── 墙 / 门洞 / 窗 ────────────────────────────── */
  const win = (a, b) => ({ a, b, y0: 0.85, y1: 2.15, kind: 'window' });
  const door = (a, b, y1) => ({ a, b, y0: 0, y1: y1 == null ? 2.0 : y1, kind: 'door' });
  const slider = (a, b) => ({ a, b, y0: 0, y1: 2.15, kind: 'slider' });

  const WALLS = [
    // 外墙
    { axis: 'x', at: 0.07, from: -0.07, to: 12.00, t: 0.14, opens: [win(1.3, 3.0), win(4.7, 6.0)] },
    { axis: 'x', at: 7.93, from: -0.07, to: 12.07, t: 0.14, opens: [door(0.7, 1.7), win(8.0, 9.8)] },
    { axis: 'z', at: 0.07, from: -0.07, to: 8.07, t: 0.14, opens: [] },
    { axis: 'z', at: 11.93, from: -0.07, to: 8.07, t: 0.14, opens: [win(1.0, 2.9), slider(5.2, 7.2)] },
    // 内墙
    { axis: 'z', at: 4.20, from: 0.14, to: 3.90, t: 0.12, opens: [door(2.9, 3.8)] },
    { axis: 'x', at: 3.90, from: 0.14, to: 2.00, t: 0.12, opens: [door(1.0, 1.9)] },
    { axis: 'x', at: 3.90, from: 2.00, to: 6.66, t: 0.12, opens: [] },
    { axis: 'z', at: 2.00, from: 3.90, to: 6.30, t: 0.12, opens: [door(4.5, 5.4)] },
    { axis: 'x', at: 6.30, from: 2.00, to: 6.00, t: 0.12, opens: [door(2.8, 4.6)] },
    { axis: 'z', at: 6.00, from: 3.90, to: 6.30, t: 0.12, opens: [door(4.2, 6.0)] },
    { axis: 'z', at: 6.60, from: 0.14, to: 3.90, t: 0.12, opens: [] },
    { axis: 'x', at: 3.90, from: 5.94, to: 6.66, t: 0.12, opens: [] },
    // 阳台两端
    { axis: 'x', at: 3.90, from: 12.07, to: 13.27, t: 0.14, opens: [] },
    { axis: 'x', at: 8.00, from: 12.07, to: 13.27, t: 0.14, opens: [] },
  ];

  /* ────────────────────────────── 材质 ────────────────────────────── */
  const C = {
    wall: '#efe7d9', wallDark: '#e2d8c6', trim: '#d8ccb6',
    wood: '#a2764c', woodDark: '#7c5733', woodLight: '#bd9064',
    white: '#f7f3ea', linen: '#ece3d2', cream: '#f2ecdf',
    fabric: '#b9c9cf', fabric2: '#a6b8c0', blue: '#a9d6e8',
    dark: '#3b3a3a', metal: '#b7bcc0', steel: '#9aa1a6',
    stone: '#d3ccbe', tileFloor: '#dfe6e6', grout: '#b9c3c4',
    glass: '#cfe8ef', water: '#a9dbe8', green: '#6f9a68', leaf: '#84ad76',
    art: '#c9a06a', tv: '#23282e', lamp: '#ffe0ae',
  };

  /* 家具：[room, x, z, w, d, y0, y1, color, kind?]（x/z 是西南角，w 沿 x，d 沿 z） */
  const FURN = [
    // 卧室：床贴北墙、衣柜贴西墙、书桌贴南墙
    ['bedroom', 1.90, 0.20, 1.60, 0.08, 0.00, 1.00, C.woodDark, 'headboard'],
    ['bedroom', 1.90, 0.28, 1.60, 1.92, 0.00, 0.35, C.wood],
    ['bedroom', 1.94, 0.32, 1.52, 1.84, 0.35, 0.55, C.linen],
    ['bedroom', 1.94, 1.12, 1.52, 1.02, 0.55, 0.64, C.blue],
    ['bedroom', 2.02, 0.38, 0.56, 0.32, 0.55, 0.71, C.cream],
    ['bedroom', 2.84, 0.38, 0.56, 0.32, 0.55, 0.71, C.cream],
    ['bedroom', 3.58, 0.26, 0.42, 0.46, 0.00, 0.55, C.wood],
    ['bedroom', 3.70, 0.36, 0.18, 0.18, 0.55, 0.80, C.lamp],
    ['bedroom', 0.14, 0.75, 0.60, 1.25, 0.00, 2.10, C.woodDark],
    ['bedroom', 0.14, 2.00, 0.60, 0.95, 0.00, 2.10, C.wood],
    ['bedroom', 0.745, 0.85, 0.02, 0.05, 1.05, 1.25, C.metal],
    ['bedroom', 0.745, 2.30, 0.02, 0.05, 1.05, 1.25, C.metal],
    ['bedroom', 2.60, 3.24, 1.40, 0.60, 0.72, 0.78, C.wood],
    ['bedroom', 2.62, 3.26, 0.06, 0.06, 0.00, 0.72, C.woodDark],
    ['bedroom', 3.92, 3.26, 0.06, 0.06, 0.00, 0.72, C.woodDark],
    ['bedroom', 2.62, 3.78, 0.06, 0.06, 0.00, 0.72, C.woodDark],
    ['bedroom', 3.92, 3.78, 0.06, 0.06, 0.00, 0.72, C.woodDark],
    ['bedroom', 3.02, 2.54, 0.48, 0.48, 0.42, 0.47, C.fabric],
    ['bedroom', 3.02, 2.54, 0.48, 0.07, 0.47, 0.92, C.fabric2],
    ['bedroom', 3.05, 2.70, 0.05, 0.05, 0.00, 0.42, C.woodDark],
    ['bedroom', 3.42, 2.70, 0.05, 0.05, 0.00, 0.42, C.woodDark],
    ['bedroom', 1.12, 0.15, 0.18, 0.09, 0.04, 2.38, '#efe2cf', 'curtain'],
    ['bedroom', 3.00, 0.15, 0.18, 0.09, 0.04, 2.38, '#e9dcc8', 'curtain'],
    ['bedroom', 3.45, 3.815, 0.50, 0.03, 1.45, 1.95, C.art, 'art'],
    ['bedroom', 3.62, 3.02, 0.34, 0.34, 0.00, 0.34, C.woodDark],
    ['bedroom', 3.52, 2.92, 0.54, 0.54, 0.34, 1.16, C.green, 'plant'],
    ['bedroom', 1.35, 2.75, 0.60, 0.30, 0.00, 0.30, C.fabric, 'pouf'],

    // 卫生间
    ['bathroom', 4.35, 0.20, 1.85, 0.85, 0.00, 0.24, C.white, 'tub'],
    ['bathroom', 4.35, 0.20, 1.85, 0.08, 0.24, 0.60, C.white],
    ['bathroom', 4.35, 0.97, 1.85, 0.08, 0.24, 0.60, C.white],
    ['bathroom', 4.35, 0.28, 0.08, 0.69, 0.24, 0.60, C.white],
    ['bathroom', 6.12, 0.28, 0.08, 0.69, 0.24, 0.60, C.white],
    ['bathroom', 4.43, 0.36, 1.69, 0.61, 0.28, 0.34, C.water],
    ['bathroom', 6.14, 1.30, 0.42, 1.40, 0.00, 0.82, C.woodDark],
    ['bathroom', 6.12, 1.28, 0.46, 1.44, 0.82, 0.87, C.stone],
    ['bathroom', 6.17, 1.60, 0.34, 0.52, 0.87, 0.92, C.white],
    ['bathroom', 6.24, 1.46, 0.06, 0.06, 0.92, 1.16, C.metal],
    ['bathroom', 6.58, 1.35, 0.03, 1.10, 1.15, 2.25, '#c8dee5'],
    ['bathroom', 4.33, 1.35, 0.20, 0.75, 0.35, 1.00, C.white],
    ['bathroom', 4.53, 1.35, 0.50, 0.75, 0.00, 0.42, C.white],
    ['bathroom', 4.53, 1.38, 0.44, 0.69, 0.42, 0.47, C.cream],
    ['bathroom', 5.25, 2.85, 1.25, 0.90, 0.00, 0.06, C.stone],
    ['bathroom', 5.25, 2.85, 0.03, 0.90, 0.06, 2.00, C.glass, 'glass'],
    ['bathroom', 5.25, 2.85, 1.25, 0.03, 0.06, 2.00, C.glass, 'glass'],
    ['bathroom', 5.38, 2.92, 0.05, 0.05, 1.95, 2.10, C.metal],

    // 厨房
    ['kitchen', 2.15, 3.94, 3.80, 0.60, 0.00, 0.86, C.woodDark],
    ['kitchen', 2.13, 3.92, 3.84, 0.64, 0.86, 0.92, C.stone],
    ['kitchen', 2.25, 3.94, 3.55, 0.34, 1.42, 2.20, C.wood],
    ['kitchen', 5.25, 5.35, 0.62, 0.85, 0.00, 1.82, C.white],
    ['kitchen', 5.30, 5.84, 0.04, 0.05, 0.95, 1.55, C.metal],
    ['kitchen', 3.30, 3.98, 0.60, 0.50, 0.92, 0.96, C.dark],
    ['kitchen', 3.40, 4.10, 0.16, 0.16, 0.96, 0.99, C.steel],
    ['kitchen', 3.64, 4.10, 0.16, 0.16, 0.96, 0.99, C.steel],
    ['kitchen', 2.45, 4.00, 0.58, 0.46, 0.92, 0.99, C.steel],
    ['kitchen', 2.68, 4.01, 0.05, 0.05, 0.99, 1.20, C.metal],
    ['kitchen', 4.65, 5.30, 0.75, 0.72, 0.00, 0.90, C.wood],
    ['kitchen', 4.90, 5.52, 0.20, 0.20, 0.90, 1.12, C.metal],
    ['kitchen', 2.30, 4.02, 0.05, 0.05, 0.92, 1.05, C.metal],

    // 走廊
    ['entry', 0.14, 4.20, 0.43, 1.40, 0.00, 1.00, C.wood],
    ['entry', 0.16, 6.05, 0.45, 1.05, 0.00, 0.45, C.fabric],
    ['entry', 0.16, 6.10, 0.06, 0.06, 0.00, 0.45, C.woodDark],
    ['entry', 0.16, 6.99, 0.06, 0.06, 0.00, 0.45, C.woodDark],
    ['entry', 0.145, 5.95, 0.02, 0.62, 1.30, 2.20, C.art, 'art'],
    ['entry', 4.85, 6.45, 0.45, 0.42, 0.00, 0.55, C.woodLight],

    // 客厅（南厅）
    ['living', 7.60, 4.20, 2.10, 0.95, 0.00, 0.42, C.fabric],
    ['living', 7.60, 4.20, 2.10, 0.22, 0.42, 0.88, C.fabric2],
    ['living', 7.60, 4.20, 0.22, 0.95, 0.42, 0.64, C.fabric2],
    ['living', 9.48, 4.20, 0.22, 0.95, 0.42, 0.64, C.fabric2],
    ['living', 7.86, 4.52, 0.72, 0.52, 0.42, 0.55, C.cream],
    ['living', 8.70, 4.52, 0.72, 0.52, 0.42, 0.55, C.cream],
    ['living', 8.10, 5.50, 1.30, 0.65, 0.38, 0.45, C.wood],
    ['living', 8.14, 5.54, 0.06, 0.06, 0.00, 0.38, C.woodDark],
    ['living', 9.30, 5.54, 0.06, 0.06, 0.00, 0.38, C.woodDark],
    ['living', 8.14, 6.05, 0.06, 0.06, 0.00, 0.38, C.woodDark],
    ['living', 9.30, 6.05, 0.06, 0.06, 0.00, 0.38, C.woodDark],
    ['living', 7.80, 7.58, 2.00, 0.24, 0.00, 0.50, C.woodDark],
    ['living', 8.20, 7.80, 1.20, 0.06, 1.02, 1.72, C.tv],
    ['living', 10.35, 4.60, 0.65, 0.80, 0.15, 0.45, C.fabric],
    ['living', 10.35, 4.60, 0.65, 0.15, 0.45, 0.88, C.fabric2],
    ['living', 10.38, 4.72, 0.06, 0.06, 0.00, 0.15, C.woodDark],
    ['living', 10.91, 4.72, 0.06, 0.06, 0.00, 0.15, C.woodDark],

    // 客厅（北翼餐区）
    ['living', 8.70, 1.55, 1.70, 1.10, 0.72, 0.78, C.wood],
    ['living', 8.74, 1.59, 0.07, 0.07, 0.00, 0.72, C.woodDark],
    ['living', 10.29, 1.59, 0.07, 0.07, 0.00, 0.72, C.woodDark],
    ['living', 8.74, 2.51, 0.07, 0.07, 0.00, 0.72, C.woodDark],
    ['living', 10.29, 2.51, 0.07, 0.07, 0.00, 0.72, C.woodDark],
    ['living', 8.40, 1.02, 0.45, 0.45, 0.42, 0.47, C.cream],
    ['living', 8.40, 1.02, 0.45, 0.07, 0.47, 0.90, C.cream],
    ['living', 9.55, 1.02, 0.45, 0.45, 0.42, 0.47, C.cream],
    ['living', 9.55, 1.02, 0.45, 0.07, 0.47, 0.90, C.cream],
    ['living', 8.40, 2.76, 0.45, 0.45, 0.42, 0.47, C.cream],
    ['living', 8.40, 3.14, 0.45, 0.07, 0.47, 0.90, C.cream],
    ['living', 9.55, 2.76, 0.45, 0.45, 0.42, 0.47, C.cream],
    ['living', 9.55, 3.14, 0.45, 0.07, 0.47, 0.90, C.cream],
    ['living', 6.66, 0.60, 0.55, 2.60, 0.00, 2.00, C.woodDark],
    ['living', 6.70, 0.66, 0.02, 2.48, 0.38, 0.41, C.woodLight],
    ['living', 6.70, 0.66, 0.02, 2.48, 0.78, 0.81, C.woodLight],
    ['living', 6.70, 0.66, 0.02, 2.48, 1.18, 1.21, C.woodLight],
    ['living', 6.70, 0.66, 0.02, 2.48, 1.58, 1.61, C.woodLight],
    ['living', 6.72, 0.70, 0.10, 0.16, 0.81, 1.16, '#b06a5a'],
    ['living', 6.72, 0.90, 0.10, 0.14, 0.81, 1.16, '#5a7fa8'],
    ['living', 6.72, 1.12, 0.10, 0.18, 0.81, 1.16, '#c9a15c'],
    ['living', 6.72, 1.38, 0.10, 0.15, 0.81, 1.16, '#7f9d6a'],
    ['living', 6.72, 1.62, 0.10, 0.17, 0.81, 1.16, '#a8708f'],
    ['living', 6.72, 1.88, 0.10, 0.16, 0.81, 1.16, '#8a7ab0'],
    ['living', 10.95, 0.55, 0.06, 0.06, 0.00, 1.52, C.dark],
    ['living', 10.82, 0.42, 0.32, 0.32, 1.50, 1.72, C.lamp],

    // 阳台
    ['balcony', 12.55, 4.55, 0.45, 0.45, 0.32, 0.40, C.woodLight],
    ['balcony', 12.55, 4.55, 0.45, 0.07, 0.72, 1.02, C.woodLight],
    ['balcony', 12.57, 4.57, 0.05, 0.05, 0.00, 0.32, C.woodDark],
    ['balcony', 12.88, 4.57, 0.05, 0.05, 0.00, 0.32, C.woodDark],
    ['balcony', 12.55, 6.60, 0.45, 0.45, 0.32, 0.40, C.woodLight],
    ['balcony', 12.55, 6.60, 0.45, 0.07, 0.72, 1.02, C.woodLight],
    ['balcony', 12.57, 6.62, 0.05, 0.05, 0.00, 0.32, C.woodDark],
    ['balcony', 12.88, 6.62, 0.05, 0.05, 0.00, 0.32, C.woodDark],
    ['balcony', 12.50, 5.35, 0.50, 0.50, 0.54, 0.60, C.wood],
    ['balcony', 12.55, 5.40, 0.06, 0.06, 0.00, 0.54, C.woodDark],
    ['balcony', 12.88, 5.40, 0.06, 0.06, 0.00, 0.54, C.woodDark],
    ['balcony', 12.20, 7.55, 0.30, 0.30, 0.00, 0.40, C.woodDark],
    ['balcony', 12.08, 7.42, 0.52, 0.52, 0.40, 1.30, C.green, 'plant'],
    ['balcony', 12.20, 3.98, 0.30, 0.30, 0.00, 0.40, C.woodDark],
    ['balcony', 12.08, 3.88, 0.52, 0.52, 0.40, 1.30, C.leaf, 'plant'],
  ];

  /* 顶层贴片：浴缸水面、浴垫。画在家具之后，避免被大面片盖住 */
  const DECALS = [
    { room: 'bathroom', pts: [[4.43, 0.565, 0.36], [6.05, 0.565, 0.36], [6.05, 0.565, 0.97], [4.43, 0.565, 0.97]], color: '#a9dbe8', alpha: 0.95 },
    { room: 'bathroom', pts: [[5.25, 0.012, 1.15], [6.05, 0.012, 1.15], [6.05, 0.012, 1.85], [5.25, 0.012, 1.85]], color: '#dbe9ec', alpha: 0.9 },
  ];

  /* 地板上的软装（贴地画的四边形） */
  const RUGS = [
    { room: 'living', x0: 7.35, x1: 10.15, z0: 4.75, z1: 6.55, color: '#b9c8ca' },
    { room: 'living', x0: 8.20, x1: 10.10, z0: 1.15, z1: 3.05, color: '#cfc3ae' },
    { room: 'bedroom', x0: 1.10, x1: 2.85, z0: 2.30, z1: 3.25, color: '#cbb9a1' },
  ];

  /* 她站在哪：沿用俯视的 SPOTS（px → 米）；姿态决定高度/朝向 */
  const HER_SPOT_FALLBACK = {
    bedroom: { sleep: [2.74, 1.33], lie: [2.74, 1.33], sit: [2.74, 1.33], read: [3.00, 2.93], phone: [2.74, 1.33], desk: [3.00, 2.93] },
    bathroom: { bath: [5.37, 0.67], brush: [5.86, 2.33], mirror: [5.86, 2.33] },
    kitchen: { cook: [4.89, 4.33], sink: [3.37, 4.30] },
    living: { sit: [8.69, 4.64], curl: [8.69, 4.64], nap: [8.69, 4.64], dining: [9.74, 2.16] },
    entry: { stand: [1.14, 7.19] },
    balcony: { sit: [12.14, 4.27], lean: [12.74, 5.90] },
  };

  const SIT_POSES = /^(sit|curl|read|phone|brush|mirror|watch|eat|drink|taste|hum|dance|stretch|lean|change_shoes|dry_hair|collect|build|swim|float|splash|dive|tail|hop|run)$/;
  const LIE_POSES = /^(sleep|lie|nap|bath)$/;

  function postureOf(pose, room) {
    if (LIE_POSES.test(pose || '')) return 'lie';
    if (SIT_POSES.test(pose || '')) return 'sit';
    return 'stand';
  }

  /* ────────────────────────────── 光照 / 天色 ────────────────────────────── */
  const PHASE_FALLBACK = {
    dawn: { mul: '255,176,132', exposure: 0.94, tint: 0.16, sky: ['#f7cdae', '#ffe2c2', '#7fa6b6'], sun: '255,196,138', lamp: 0.45, beam: 0.16 },
    day: { mul: '250,246,238', exposure: 1.0, tint: 0.05, sky: ['#c8e6f2', '#eef8fb', '#5f9fb4'], sun: '245,250,255', lamp: 0, beam: 0.11 },
    dusk: { mul: '255,142,92', exposure: 0.9, tint: 0.2, sky: ['#f2a878', '#ffd0a2', '#7d8fa8'], sun: '255,172,110', lamp: 0.55, beam: 0.2 },
    night: { mul: '86,116,180', exposure: 0.62, tint: 0.24, sky: ['#0d1728', '#223756', '#122a44'], sun: '176,198,255', lamp: 1, beam: 0.05, stars: true },
    deep: { mul: '32,54,106', exposure: 0.46, tint: 0.3, sky: ['#070b14', '#101a2c', '#0a1726'], sun: '160,186,235', lamp: 0.3, beam: 0.03, stars: true },
  };

  function phaseOf(clock) {
    if (global.HousePhase && global.HousePhase.of) {
      const p = global.HousePhase.of(clock);
      const base = PHASE_FALLBACK[p.key] || PHASE_FALLBACK.day;
      return Object.assign({}, p, {
        exposure: base.exposure, tint: base.tint, sky: base.sky,
        sunRgb: base.sun, beam: base.beam, lampBase: base.lamp,
        stars: !!base.stars,
      });
    }
    return Object.assign({ key: 'day', label: '白天', minutes: 720, lamp: 0 }, PHASE_FALLBACK.day);
  }

  /* ────────────────────────────── 工具 ────────────────────────────── */
  function rnd(seed) {
    const x = Math.sin(seed * 127.1 + 311.7) * 43758.5453;
    return x - Math.floor(x);
  }
  function clamp(v, a, b) { return v < a ? a : (v > b ? b : v); }

  function hexRgb(hex) {
    const s = String(hex || '#808080').replace('#', '');
    const full = s.length === 3 ? s.split('').map((c) => c + c).join('') : s;
    const n = parseInt(full, 16);
    if (!isFinite(n)) return [128, 128, 128];
    return [(n >> 16) & 255, (n >> 8) & 255, n & 255];
  }
  function mixRgb(rgb, tint, t) {
    return [
      Math.round(rgb[0] * (1 - t) + tint[0] * t),
      Math.round(rgb[1] * (1 - t) + tint[1] * t),
      Math.round(rgb[2] * (1 - t) + tint[2] * t),
    ];
  }
  function rgbStr(rgb, a) {
    return 'rgba(' + rgb[0] + ',' + rgb[1] + ',' + rgb[2] + ',' + (a == null ? 1 : a) + ')';
  }
  function shade(color, f, exp, tint, tintAmt) {
    const base = mixRgb(hexRgb(color), tint, tintAmt == null ? 0.06 : tintAmt);
    return [
      clamp(Math.round(base[0] * f * exp), 0, 255),
      clamp(Math.round(base[1] * f * exp), 0, 255),
      clamp(Math.round(base[2] * f * exp), 0, 255),
    ];
  }

  const LIGHT = (function () {
    const v = [-0.42, 0.84, -0.34];
    const l = Math.hypot(v[0], v[1], v[2]);
    return [v[0] / l, v[1] / l, v[2] / l];
  })();

  function box(x0, x1, z0, z1, y0, y1, color, kind) {
    return { x0: Math.min(x0, x1), x1: Math.max(x0, x1), z0: Math.min(z0, z1), z1: Math.max(z0, z1), y0, y1, color, kind: kind || '' };
  }
  function boxXZ(x, z, w, d, y0, y1, color, kind) {
    return box(x, x + w, z, z + d, y0, y1, color, kind);
  }

  /* ────────────────────────────── 场景 ────────────────────────────── */
  const SCENE = { floors: [], ceilings: [], boxes: [], rugs: [], decals: [], lamps: [], windows: [], spots: {} };

  function wallSegments(w) {
    const cuts = [w.from, w.to];
    (w.opens || []).forEach((o) => {
      cuts.push(clamp(o.a, w.from, w.to));
      cuts.push(clamp(o.b, w.from, w.to));
    });
    const uniq = Array.from(new Set(cuts.map((v) => Math.round(v * 1000) / 1000))).sort((a, b) => a - b);
    const out = [];
    for (let i = 0; i < uniq.length - 1; i++) {
      const a = uniq[i];
      const b = uniq[i + 1];
      if (b - a < 0.004) continue;
      const mid = (a + b) / 2;
      const open = (w.opens || []).find((o) => mid > o.a + 0.002 && mid < o.b - 0.002);
      if (!open) {
        out.push(seg(w, a, b, 0, CEIL));
        continue;
      }
      if (open.y0 > 0.01) out.push(seg(w, a, b, 0, open.y0));
      if (open.y1 < CEIL - 0.01) out.push(seg(w, a, b, open.y1, CEIL));
    }
    return out;
  }

  function seg(w, a, b, y0, y1) {
    const half = w.t / 2;
    if (w.axis === 'x') return box(a, b, w.at - half, w.at + half, y0, y1, C.wall);
    return box(w.at - half, w.at + half, a, b, y0, y1, C.wall);
  }

  function openingDressing(w, o) {
    const half = w.t / 2;
    const post = 0.055;
    const mk = (a, b, y0, y1, color, kind) => {
      if (w.axis === 'x') return box(a, b, w.at - half - 0.012, w.at + half + 0.012, y0, y1, color, kind);
      return box(w.at - half - 0.012, w.at + half + 0.012, a, b, y0, y1, color, kind);
    };
    const out = [];
    out.push(mk(o.a, o.a + post, 0, o.y1, C.trim, 'frame'));
    out.push(mk(o.b - post, o.b, 0, o.y1, C.trim, 'frame'));
    out.push(mk(o.a, o.b, o.y1, o.y1 + 0.055, C.trim, 'frame'));
    if (o.kind === 'window') {
      out.push(mk(o.a, o.b, o.y0 - 0.04, o.y0, C.trim, 'sill'));
      out.push(mk((o.a + o.b) / 2 - 0.022, (o.a + o.b) / 2 + 0.022, o.y0, o.y1, C.trim, 'mullion'));
    } else if (o.kind === 'slider') {
    }
    return out;
  }

  function buildFloor(part, kind, room) {
    const out = [];
    const [x0, x1, z0, z1] = part;
    const w = x1 - x0;
    const d = z1 - z0;
    if (kind === 'wood' || kind === 'deck') {
      const pw = kind === 'deck' ? 0.1 : 0.17;
      const n = Math.max(1, Math.round(w / pw));
      const step = w / n;
      for (let i = 0; i < n; i++) {
        const a = x0 + i * step;
        const b = a + step;
        const tone = rnd(i * 3.1 + x0 * 7.7 + z0 * 1.3);
        const base = kind === 'deck' ? '#9a7a52' : (tone > 0.55 ? '#a2764c' : (tone > 0.25 ? '#966d46' : '#8a6340'));
        out.push({ pts: [[a, 0, z0], [b, 0, z0], [b, 0, z1], [a, 0, z1]], color: base });
        out.push({ pts: [[b - 0.006, 0.001, z0], [b, 0.001, z0], [b, 0.001, z1], [b - 0.006, 0.001, z1]], color: '#6b4a2c' });
      }
    } else if (kind === 'tile') {
      out.push({ pts: [[x0, 0, z0], [x1, 0, z0], [x1, 0, z1], [x0, 0, z1]], color: C.grout });
      const gap = 0.012;
      const size = 0.42;
      const nx = Math.max(1, Math.round(w / size));
      const nz = Math.max(1, Math.round(d / size));
      const sx = w / nx;
      const sz = d / nz;
      for (let ix = 0; ix < nx; ix++) {
        for (let iz = 0; iz < nz; iz++) {
          const a = x0 + ix * sx + gap / 2;
          const b = a + sx - gap;
          const c = z0 + iz * sz + gap / 2;
          const e = c + sz - gap;
          const t = rnd(ix * 5.3 + iz * 2.7 + x0 + z0);
          const base = t > 0.66 ? '#e6ecec' : (t > 0.33 ? '#dde5e4' : '#d5dedd');
          out.push({ pts: [[a, 0.001, c], [b, 0.001, c], [b, 0.001, e], [a, 0.001, e]], color: base });
        }
      }
    } else {
      out.push({ pts: [[x0, 0, z0], [x1, 0, z0], [x1, 0, z1], [x0, 0, z1]], color: '#bfb7a7' });
      const nx = Math.max(1, Math.round(w / 0.62));
      const nz = Math.max(1, Math.round(d / 0.62));
      const sx = w / nx;
      const sz = d / nz;
      for (let ix = 0; ix < nx; ix++) {
        for (let iz = 0; iz < nz; iz++) {
          const a = x0 + ix * sx + 0.012;
          const b = a + sx - 0.024;
          const c = z0 + iz * sz + 0.012;
          const e = c + sz - 0.024;
          const t = rnd(ix * 4.1 + iz * 6.3 + z0);
          const base = t > 0.55 ? '#d4ccbd' : (t > 0.25 ? '#ccc3b3' : '#c4bbaa');
          out.push({ pts: [[a, 0.001, c], [b, 0.001, c], [b, 0.001, e], [a, 0.001, e]], color: base });
        }
      }
    }
    return out;
  }

  function buildScene() {
    const floors = [];
    const ceilings = [];
    const boxes = [];
    const rugs = [];
    const decals = DECALS.slice();
    const lamps = [];
    const windows = [];
    const spots = {};

    // 地板 / 天花板
    Object.keys(ROOMS).forEach((id) => {
      const r = ROOMS[id];
      r.parts.forEach((part) => {
        buildFloor(part, r.floor, id).forEach((q) => floors.push(q));
        ceilings.push({ pts: [[part[0], CEIL, part[2]], [part[1], CEIL, part[2]], [part[1], CEIL, part[3]], [part[0], CEIL, part[3]]], color: '#f4efe5' });
        // 顶上一道浅梁，别让天花板太空
        ceilings.push({ pts: [[part[0] + 0.4, CEIL - 0.09, part[2] + 0.4], [part[1] - 0.4, CEIL - 0.09, part[2] + 0.4], [part[1] - 0.4, CEIL - 0.09, part[2] + 0.52], [part[0] + 0.4, CEIL - 0.09, part[2] + 0.52]], color: '#e6dfd1' });
      });
    });

    // 墙 + 门窗
    WALLS.forEach((w) => {
      wallSegments(w).forEach((b) => {
        boxes.push(b);
        // 踢脚线 / 顶部压条：只给贴地的整墙段加，别跨门洞
        if (b.y0 <= 0.001 && b.y1 >= CEIL - 0.001) {
          const trim = C.trim;
          if (w.axis === 'x') {
            boxes.push(box(b.x0, b.x1, b.z0 - 0.022, b.z0, 0, 0.085, trim, 'base'));
            boxes.push(box(b.x0, b.x1, b.z1, b.z1 + 0.022, 0, 0.085, trim, 'base'));
            boxes.push(box(b.x0, b.x1, b.z0 - 0.016, b.z0, 2.71, 2.78, trim, 'cove'));
            boxes.push(box(b.x0, b.x1, b.z1, b.z1 + 0.016, 2.71, 2.78, trim, 'cove'));
          } else {
            boxes.push(box(b.x0 - 0.022, b.x0, b.z0, b.z1, 0, 0.085, trim, 'base'));
            boxes.push(box(b.x1, b.x1 + 0.022, b.z0, b.z1, 0, 0.085, trim, 'base'));
            boxes.push(box(b.x0 - 0.016, b.x0, b.z0, b.z1, 2.71, 2.78, trim, 'cove'));
            boxes.push(box(b.x1, b.x1 + 0.016, b.z0, b.z1, 2.71, 2.78, trim, 'cove'));
          }
        }
      });
      (w.opens || []).forEach((o) => openingDressing(w, o).forEach((b) => boxes.push(b)));
    });

    // 阳台栏杆
    for (let z = 3.96; z < 8.0; z += 0.56) {
      boxes.push(box(13.20, 13.26, z, z + 0.05, 0, 1.05, C.woodDark, 'railing'));
    }
    boxes.push(box(13.17, 13.28, 3.90, 8.00, 1.03, 1.10, C.woodDark, 'railing'));
    boxes.push(box(13.17, 13.28, 3.90, 8.00, 0.05, 0.12, C.woodDark, 'railing'));

    // 家具
    FURN.forEach((f) => {
      boxes.push(boxXZ(f[1], f[2], f[3], f[4], f[5], f[6], f[7], f[8]));
    });

    // 地毯
    RUGS.forEach((r) => rugs.push({ pts: [[r.x0, 0.004, r.z0], [r.x1, 0.004, r.z0], [r.x1, 0.004, r.z1], [r.x0, 0.004, r.z1]], color: r.color, alpha: 0.85 }));

    // 窗（窗光斑 + 窗外视野）
    const WIN = (LAYOUT && LAYOUT.WINDOWS) || [];
    WIN.forEach((w) => {
      const room = w.room;
      if (!room || !POINTS[room]) return;
      windows.push(w);
    });

    // 灯
    const LP = (LAYOUT && LAYOUT.LAMPS) || [];
    LP.forEach((l) => {
      const m = toM(l.x, l.y);
      let roomId = '';
      Object.keys(ROOMS).forEach((id) => {
        ROOMS[id].parts.forEach((p) => {
          if (m[0] >= p[0] - 0.25 && m[0] <= p[1] + 0.25 && m[1] >= p[2] - 0.25 && m[1] <= p[3] + 0.25) roomId = id;
        });
      });
      if (roomId) lamps.push({ x: m[0], z: m[1], a: l.a || 0.3, r: l.r || 70, room: roomId });
    });

    // 她的站位
    Object.keys(ROOMS).forEach((id) => {
      spots[id] = {};
      const src = (LAYOUT && LAYOUT.SPOTS && LAYOUT.SPOTS[id]) || null;
      if (src) {
        Object.keys(src).forEach((pose) => {
          spots[id][pose] = toM(src[pose][0], src[pose][1]);
        });
      }
      Object.keys(HER_SPOT_FALLBACK[id] || {}).forEach((pose) => {
        if (!spots[id][pose]) spots[id][pose] = HER_SPOT_FALLBACK[id][pose].slice();
      });
    });

    return { floors, ceilings, boxes, rugs, decals, lamps, windows, spots };
  }

  /* ────────────────────────────── 渲染器 ────────────────────────────── */
  class HouseFP {
    constructor() {
      this.canvas = null;
      this.ctx = null;
      this.w = 0;
      this.h = 0;
      this.dpr = 1;
      this.data = null;
      this.state = null;
      this.room = '';
      this.point = 0;
      this.active = false;
      this.visible = false;
      this.running = false;
      this.mounted = false;
      this.t = 0;
      this.last = 0;
      this.clock = '';
      this.ph = phaseOf('12:00');
      this.asleep = false;
      this.layer = null;
      this.layerKey = '';
      this.cache = new Map();
      this.bakeMs = 0;
      this.her = 'away';
      this.herPos = null;
      this.fadeAt = 0;
      this.dust = [];
      this.grain = null;
      this.vignette = null;
      this.onChange = null;
      this.onTopDown = null;
      /* 第一人称里「她」的呈现：false = 手绘小人（兜底），true = Live2D 叠加层 */
      this.live2dHer = false;
      /* 每帧把她的屏幕投影发给外面（app.js 用它摆 Live2D） */
      this.onFrame = null;
      this.frame = null;
      this.resizeTimer = 0;
    }

    /* ---------------- 挂载 / 生命周期 ---------------- */
    mount(data) {
      if (data) this.data = data;
      if (this.mounted) { this.setData(data); return this; }
      this.canvas = document.getElementById('fpCanvas');
      if (!this.canvas) return this;
      this.ctx = this.canvas.getContext('2d');
      this.seedDust();
      this.mounted = true;
      this.resize();
      if (global.addEventListener) {
        global.addEventListener('resize', () => {
          clearTimeout(this.resizeTimer);
          this.resizeTimer = setTimeout(() => this.resize(), 160);
        });
      }
      return this;
    }

    seedDust() {
      this.dust = [];
      for (let i = 0; i < 26; i++) {
        this.dust.push({
          x: rnd(i + 1.7) * 1.6 - 0.3,
          y: 0.3 + rnd(i + 21.3) * 2.0,
          z: 0.6 + rnd(i + 41.1) * 3.6,
          sp: 0.03 + rnd(i + 61.9) * 0.05,
          ph: rnd(i + 81.7) * TAU,
        });
      }
    }

    setData(data) {
      if (!data) return;
      this.data = data;
      const st = data.state || null;
      this.state = st;
      this.asleep = !!(st && (st.pose === 'sleep' || st.pose === 'nap' || /睡着|倒头就睡/.test(String(st.activity || ''))));
      this.setClock(st && st.clock);
      if (this.active) this.updateHer(true);
    }

    setClock(clock) {
      const s = clock || (this.state && this.state.clock) || '';
      if (!s || s === this.clock) return;
      this.clock = s;
      const ph = phaseOf(s);
      if (ph.key !== this.ph.key) {
        this.ph = ph;
        this.cache.clear();
        if (this.active) {
          this.bake(true);
          this.scheduleIdleBake();
        }
      }
    }

    resize() {
      if (!this.canvas) return;
      const rect = this.canvas.getBoundingClientRect();
      if (!rect.width || !rect.height) return;
      const dpr = clamp(global.devicePixelRatio || 1, 1, 1.4);
      const w = Math.max(240, Math.round(rect.width));
      const h = Math.max(140, Math.round(rect.height));
      if (w === this.w && h === this.h && dpr === this.dpr && this.layer) return;
      this.dpr = dpr;
      this.w = w;
      this.h = h;
      this.canvas.width = Math.round(w * dpr);
      this.canvas.height = Math.round(h * dpr);
      this.ctx.setTransform(dpr, 0, 0, dpr, 0, 0);
      this.cache.clear();
      this.vignette = null;
      if (this.active) this.bake(true);
    }

    setVisible(on) {
      this.visible = !!on;
      if (this.visible && this.active) {
        this.resize();
        this.start();
      } else {
        this.stop();
      }
    }

    pause() { this.stop(); }
    resume() { if (this.visible && this.active) this.start(); }

    show(on) { this.setVisible(on); }

    start() {
      if (this.running) return;
      this.running = true;
      this.last = performance.now();
      const loop = (now) => {
        if (!this.running) return;
        const dt = Math.min(0.05, (now - this.last) / 1000);
        this.last = now;
        this.t += dt;
        this.draw();
        global.requestAnimationFrame(loop);
      };
      global.requestAnimationFrame(loop);
    }

    stop() {
      this.running = false;
    }

    /* ---------------- 进入 / 切点 / 门洞 ---------------- */
    enter(room, point) {
      if (!POINTS[room]) return false;
      const idx = clamp(point || 0, 0, POINTS[room].length - 1);
      this.room = room;
      this.point = idx;
      this.active = true;
      this.visible = true;
      this.fadeAt = performance.now();
      this.updateHer(true);
      this.bake(true);
      this.start();
      this.scheduleIdleBake();
      if (this.onChange) this.onChange('enter', { room, point: idx });
      return true;
    }

    exit() {
      if (!this.active) return;
      this.active = false;
      this.room = '';
      this.stop();
      if (this.onChange) this.onChange('exit', {});
    }

    pointAt(i) {
      if (!this.room) return;
      const idx = clamp(i, 0, POINTS[this.room].length - 1);
      if (idx === this.point) return;
      this.point = idx;
      this.fadeAt = performance.now();
      this.updateHer(true);
      this.bake(true);
      this.scheduleIdleBake();
      if (this.onChange) this.onChange('point', { room: this.room, point: idx });
    }

    doorTo(room) {
      if (!POINTS[room]) return false;
      return this.enter(room, 0);
    }

    points() {
      return this.room ? POINTS[this.room].map((p) => ({ label: p.label })) : [];
    }

    doors() {
      return this.room ? (DOORS[this.room] || []) : [];
    }

    info() {
      const r = ROOMS[this.room] || null;
      const p = r ? POINTS[this.room][this.point] : null;
      return {
        room: this.room,
        name: r ? r.name : '',
        icon: r ? r.icon : '',
        area: r ? r.area : '',
        point: this.point,
        pointLabel: p ? p.label : '',
        total: r ? POINTS[this.room].length : 0,
      };
    }

    stats() {
      return {
        active: this.active,
        room: this.room,
        point: this.point,
        pointLabel: this.info().pointLabel,
        phase: this.ph.key,
        bakeMs: this.bakeMs,
        her: this.her,
        herMode: this.live2dHer ? 'live2d' : 'figure',
        frame: this.frame ? { v: this.frame.visible, h: this.frame.hidden, x: Math.round(this.frame.x), y: Math.round(this.frame.y), hh: Math.round(this.frame.height), pose: this.frame.posture } : null,
        asleep: this.asleep,
        w: this.w,
        h: this.h,
      };
    }

    /* 切「她」的呈现方式；切成 Live2D 时要把她的静态烘焙重做一遍（旧图里画着小人了） */
    setHerMode(on) {
      const want = !!on;
      if (this.live2dHer === want) return;
      this.live2dHer = want;
      this.cache.clear();
      if (this.active) {
        this.bake(true);
        this.scheduleIdleBake();
      }
      if (this.onChange) this.onChange('herMode', { live2d: want });
    }

    camera() {
      const p = POINTS[this.room][this.point];
      const yaw = (p.yaw * Math.PI) / 180;
      const pitch = ((p.pitch || 6) * Math.PI) / 180;
      return { x: p.x, z: p.z, yaw, cos: Math.cos(yaw), sin: Math.sin(yaw), pitch, pcos: Math.cos(pitch), psin: Math.sin(pitch) };
    }

    /* ---------------- 她的位置 / 姿态 / 遮挡 ---------------- */
    updateHer(force) {
      const st = this.state;
      if (!st) { this.her = 'away'; return; }
      if (st.outside || st.room !== this.room) { this.her = 'away'; this.herPos = null; return; }
      const roomSpots = SCENE.spots[this.room] || {};
      const pose = String(st.pose || 'stand');
      const spot = roomSpots[pose] || roomSpots.floor || roomSpots[Object.keys(roomSpots)[0]];
      if (!spot) { this.her = 'away'; return; }
      const posture = postureOf(pose, this.room);
      let sx = spot[0];
      let sz = spot[1];
      // 沙发坐姿挪到坐垫前缘，腿才垂得下来，不然像站在沙发上
      if (this.room === 'living' && posture === 'sit') sz = 5.02;
      let base = 0;
      let height = 1.5;
      let width = 0.52;
      if (posture === 'lie') {
        if (this.room === 'bedroom') { base = 0.66; width = 1.15; height = 0.42; }
        else if (this.room === 'bathroom') { base = 0.38; width = 1.25; height = 0.42; }
        else { base = 0.46; width = 1.1; height = 0.4; }
      } else if (posture === 'sit') {
        base = (this.room === 'living' && /^(sit|curl|read|phone)$/.test(pose)) ? 0.55 : 0;
        height = 1.1;
        width = 0.58;
      }
      const chest = base + height * 0.66;
      const hidden = this.blocked(sx, chest, sz, 0.18);
      this.her = hidden ? 'hidden' : 'here';
      this.herBase = base;
      this.herHeight = height;
      this.herWidth = width;
      this.herPosture = posture;
      this.herPos = [sx, sz];
      if (force) this.herDirty = true;
    }

    blocked(x, y, z, pad) {
      const cam = this.camera();
      const ax = cam.x, ay = EYE, az = cam.z;
      const bx = x, by = y, bz = z;
      const dx = bx - ax, dy = by - ay, dz = bz - az;
      const len = Math.hypot(dx, dy, dz);
      if (len < 0.25) return false;
      const boxes = SCENE.boxes;
      for (let i = 0; i < boxes.length; i++) {
        const b = boxes[i];
        if (b.kind === 'glass' || b.kind === 'rug' || b.kind === 'art') continue;
        let t0 = 0.02 / len;
        let t1 = 1 - pad / len;
        let hit = true;
        const lo = [b.x0, b.y0, b.z0];
        const hi = [b.x1, b.y1, b.z1];
        const p = [ax, ay, az];
        const d = [dx, dy, dz];
        for (let k = 0; k < 3 && hit; k++) {
          if (Math.abs(d[k]) < 1e-7) {
            if (p[k] < lo[k] || p[k] > hi[k]) hit = false;
            continue;
          }
          let ta = (lo[k] - p[k]) / d[k];
          let tb = (hi[k] - p[k]) / d[k];
          if (ta > tb) { const tt = ta; ta = tb; tb = tt; }
          t0 = Math.max(t0, ta);
          t1 = Math.min(t1, tb);
          if (t0 > t1) hit = false;
        }
        if (hit) return true;
      }
      return false;
    }

    /* ---------------- 静态烘焙 ---------------- */
    bake(force) {
      if (!this.active || !this.w) return;
      const cam = this.camera();
      const key = this.room + '|' + this.point + '|' + this.ph.key + '|' + this.w + 'x' + this.h + '|' + this.dpr.toFixed(2);
      if (!force && this.cache.has(key)) {
        this.layer = this.cache.get(key);
        this.layerKey = key;
        return;
      }
      const t0 = performance.now();
      const c = document.createElement('canvas');
      c.width = Math.round(this.w * this.dpr);
      c.height = Math.round(this.h * this.dpr);
      const g = c.getContext('2d');
      g.setTransform(this.dpr, 0, 0, this.dpr, 0, 0);
      this.renderStatic(g, this.w, this.h, cam);
      this.layer = c;
      this.layerKey = key;
      this.bakeMs = Math.round(performance.now() - t0);
      this.cache.set(key, c);
      if (this.cache.size > 12) {
        const first = this.cache.keys().next().value;
        this.cache.delete(first);
      }
    }

    scheduleIdleBake() {
      const room = this.room;
      const total = POINTS[room] ? POINTS[room].length : 0;
      const one = (i) => {
        if (!this.active || this.room !== room || i >= total) return;
        if (i !== this.point) {
          // 预烘别的点：只写缓存，不能把当前点贴图换掉
          const keep = this.point;
          const keepLayer = this.layer;
          const keepKey = this.layerKey;
          this.point = i;
          this.bake(false);
          this.point = keep;
          this.layer = keepLayer;
          this.layerKey = keepKey;
        }
        setTimeout(() => one(i + 1), 90);
      };
      setTimeout(() => one(0), 140);
    }

    renderStatic(g, w, h, cam) {
      const ph = this.ph;
      const F = (w / 2) / Math.tan(FOV / 2);
      const tint = hexRgb(ph.mul);

      this.drawBackdrop(g, w, h, ph, F, cam);

      // 地板
      SCENE.floors.forEach((q) => {
        this.paintPoly(g, cam, w, h, F, q.pts, shade(q.color, 1.0, ph.exposure, tint, ph.tint), null, q.alpha);
      });
      // 地毯
      SCENE.rugs.forEach((q) => {
        if (q.room && !this.roomParts().includes(q.room)) return;
        this.paintPoly(g, cam, w, h, F, q.pts, shade(q.color, 0.98, ph.exposure, tint, ph.tint), null, q.alpha);
      });
      // 窗光斑
      this.drawBeams(g, w, h, cam, F);
      // 天花板
      SCENE.ceilings.forEach((q) => {
        this.paintPoly(g, cam, w, h, F, q.pts, shade(q.color, 0.92, ph.exposure, tint, ph.tint), null, 1);
      });

      // 盒子（墙 / 家具 / 玻璃）
      const items = [];
      const boxes = SCENE.boxes;
      for (let i = 0; i < boxes.length; i++) {
        const b = boxes[i];
        const cx = (b.x0 + b.x1) / 2;
        const cy = (b.y0 + b.y1) / 2;
        const cz = (b.z0 + b.z1) / 2;
        const faces = [
          { n: [0, 0, 1], pts: [[b.x0, b.y0, b.z1], [b.x1, b.y0, b.z1], [b.x1, b.y1, b.z1], [b.x0, b.y1, b.z1]] },
          { n: [0, 0, -1], pts: [[b.x1, b.y0, b.z0], [b.x0, b.y0, b.z0], [b.x0, b.y1, b.z0], [b.x1, b.y1, b.z0]] },
          { n: [1, 0, 0], pts: [[b.x1, b.y0, b.z1], [b.x1, b.y0, b.z0], [b.x1, b.y1, b.z0], [b.x1, b.y1, b.z1]] },
          { n: [-1, 0, 0], pts: [[b.x0, b.y0, b.z0], [b.x0, b.y0, b.z1], [b.x0, b.y1, b.z1], [b.x0, b.y1, b.z0]] },
          { n: [0, 1, 0], pts: [[b.x0, b.y1, b.z1], [b.x1, b.y1, b.z1], [b.x1, b.y1, b.z0], [b.x0, b.y1, b.z0]] },
          { n: [0, -1, 0], pts: [[b.x0, b.y0, b.z0], [b.x1, b.y0, b.z0], [b.x1, b.y0, b.z1], [b.x0, b.y0, b.z1]] },
        ];
        for (let k = 0; k < 6; k++) {
          const f = faces[k];
          const vx = cam.x - cx;
          const vy = EYE - cy;
          const vz = cam.z - cz;
          if (f.n[0] * vx + f.n[1] * vy + f.n[2] * vz <= 0.0001) continue;
          const cp = [
            this.camPt(cam, f.pts[0]),
            this.camPt(cam, f.pts[1]),
            this.camPt(cam, f.pts[2]),
            this.camPt(cam, f.pts[3]),
          ];
          let depth = 0;
          let cnt = 0;
          for (let q = 0; q < 4; q++) { if (cp[q][2] > NEAR) { depth += cp[q][2]; cnt++; } }
          if (!cnt) continue;
          depth /= cnt;
          let shadeF = 0.82;
          if (f.n[1] > 0.5) shadeF = 1.08;
          else if (f.n[1] < -0.5) shadeF = 0.58;
          else shadeF = 0.82 + 0.26 * Math.max(0, f.n[0] * LIGHT[0] + f.n[1] * LIGHT[1] + f.n[2] * LIGHT[2]);
          const glass = b.kind === 'glass' || b.kind === 'mirror';
          const color = glass
            ? (b.kind === 'mirror' ? [188, 214, 222] : [186, 222, 232])
            : shade(b.color, shadeF, ph.exposure, tint, ph.tint);
          items.push({ cp, depth, color, alpha: glass ? (b.kind === 'mirror' ? 0.5 : 0.32) : 1, stroke: b.kind === 'frame' || b.kind === 'sill' || b.kind === 'mullion' ? 'rgba(70,52,34,.35)' : 'rgba(60,45,30,.16)', lw: b.kind === 'frame' ? 1.4 : 1 });
        }
      }

      // 她：躺/坐的时候画在家具之后（不然大床/沙发会把她挡没），站着按深度排
      this.updateHer(false);
      let herItem = null;
      if (this.her !== 'away' && this.herPos) {
        herItem = this.herItem(cam);
        const posture = this.herPosture || 'stand';
        if (herItem && posture === 'stand') items.push(herItem);
      }

      items.sort((a, b) => b.depth - a.depth);
      for (let i = 0; i < items.length; i++) {
        const it = items[i];
        if (it.her) {
          this.drawHer(g, w, h, F, cam, it);
          continue;
        }
        const clipped = this.clipNear(it.cp);
        if (!clipped) continue;
        const screen = clipped.map((p) => [w / 2 + (p[0] / p[2]) * F, h / 2 - (p[1] / p[2]) * F]);
        if (screen.length < 3) continue;
        g.beginPath();
        g.moveTo(screen[0][0], screen[0][1]);
        for (let k = 1; k < screen.length; k++) g.lineTo(screen[k][0], screen[k][1]);
        g.closePath();
        if (it.alpha < 1) {
          g.globalAlpha = it.alpha;
          g.fillStyle = rgbStr(it.color);
          g.fill();
          g.globalAlpha = 1;
        } else {
          g.fillStyle = rgbStr(it.color);
          g.fill();
        }
        if (it.stroke && it.alpha > 0.4) {
          g.strokeStyle = it.stroke;
          g.lineWidth = it.lw;
          g.stroke();
        }
      }
      SCENE.decals.forEach((q) => {
        if (q.room && q.room !== this.room) return;
        this.paintPoly(g, cam, w, h, F, q.pts, shade(q.color, 1.02, ph.exposure, tint, ph.tint), null, q.alpha);
      });
      if (herItem && this.herPosture !== 'stand') {
        this.drawHer(g, w, h, F, cam, herItem);
      }

      this.drawWindowGlow(g, w, h, cam, F);
      this.drawGrain(g, w, h, ph);
    }

    drawWindowGlow(g, w, h, cam, F) {
      const ph = this.ph;
      SCENE.windows.forEach((win) => {
        if (win.room !== this.room) return;
        let p = null;
        if (win.wall === 'N') p = [(win.a + win.b) / 2, 1.5, 0.17];
        else if (win.wall === 'S') p = [(win.a + win.b) / 2, 1.5, 7.83];
        else if (win.wall === 'E') p = [11.83, 1.5, (win.a + win.b) / 2];
        else if (win.wall === 'W') p = [0.17, 1.5, (win.a + win.b) / 2];
        if (!p) return;
        const cp = this.camPt(cam, p);
        if (cp[2] <= 0.3) return;
        const sx = w / 2 + (cp[0] / cp[2]) * F;
        const sy = h / 2 - (cp[1] / cp[2]) * F;
        const r = Math.min(w, h) * 1.05;
        const grd = g.createRadialGradient(sx, sy, 2, sx, sy, r);
        grd.addColorStop(0, 'rgba(' + ph.sunRgb + ',.20)');
        grd.addColorStop(0.45, 'rgba(' + ph.sunRgb + ',.07)');
        grd.addColorStop(1, 'rgba(' + ph.sunRgb + ',0)');
        g.save();
        g.globalCompositeOperation = 'lighter';
        g.fillStyle = grd;
        g.beginPath();
        g.arc(sx, sy, r, 0, TAU);
        g.fill();
        g.restore();
      });
    }

    roomParts() {
      return [this.room];
    }

    camPt(cam, p) {
      const dx = p[0] - cam.x;
      const dz = p[2] - cam.z;
      const cx = dx * cam.cos + dz * cam.sin;
      const cy = p[1] - EYE;
      const cz = dx * cam.sin - dz * cam.cos;
      // 固定的小俯角（不是可拖拽俯仰）：让地板和家具进画，别让画面全是墙
      const y2 = cy * cam.pcos + cz * cam.psin;
      const z2 = cz * cam.pcos - cy * cam.psin;
      return [cx, y2, z2];
    }

    paintPoly(g, cam, w, h, F, pts, color, stroke, alpha) {
      const camPts = pts.map((p) => this.camPt(cam, p));
      const clipped = this.clipNear(camPts);
      if (!clipped) return;
      const screen = clipped.map((p) => [w / 2 + (p[0] / p[2]) * F, h / 2 - (p[1] / p[2]) * F]);
      g.beginPath();
      g.moveTo(screen[0][0], screen[0][1]);
      for (let i = 1; i < screen.length; i++) g.lineTo(screen[i][0], screen[i][1]);
      g.closePath();
      const rgb = Array.isArray(color) ? color : hexRgb(color);
      g.globalAlpha = alpha == null ? 1 : alpha;
      g.fillStyle = rgbStr(rgb);
      g.fill();
      if (stroke) {
        g.strokeStyle = stroke;
        g.lineWidth = 1.1;
        g.stroke();
      }
      g.globalAlpha = 1;
    }

    clipNear(pts) {
      const out = [];
      const n = pts.length;
      for (let i = 0; i < n; i++) {
        const a = pts[i];
        const b = pts[(i + 1) % n];
        const ain = a[2] >= NEAR;
        const bin = b[2] >= NEAR;
        if (ain) out.push(a);
        if (ain !== bin) {
          const t = (NEAR - a[2]) / (b[2] - a[2]);
          out.push([a[0] + (b[0] - a[0]) * t, a[1] + (b[1] - a[1]) * t, NEAR]);
        }
      }
      return out.length >= 3 ? out : null;
    }

    drawBackdrop(g, w, h, ph, F, cam) {
      const pitch = cam && cam.pitch ? Math.tan(cam.pitch) : 0;
      const horizon = clamp(h / 2 - pitch * F, h * 0.08, h * 0.92);
      const sky = g.createLinearGradient(0, 0, 0, horizon);
      sky.addColorStop(0, ph.sky[0]);
      sky.addColorStop(1, ph.sky[1]);
      g.fillStyle = sky;
      g.fillRect(0, 0, w, horizon);

      const sea = g.createLinearGradient(0, horizon, 0, h);
      sea.addColorStop(0, ph.sky[2]);
      sea.addColorStop(1, '#3e6a7c');
      g.fillStyle = sea;
      g.fillRect(0, horizon, w, h - horizon);

      // 海面亮痕
      g.save();
      g.globalCompositeOperation = 'lighter';
      for (let i = 0; i < 18; i++) {
        const y = horizon + 6 + i * (h - horizon) / 22;
        const x = (rnd(i * 3.7) * w) + Math.sin(this.t * 0.4 + i) * 6;
        const len = 16 + rnd(i * 1.9) * 46;
        g.globalAlpha = 0.05 + rnd(i * 2.3) * 0.06;
        g.strokeStyle = rgbStr([210, 236, 245]);
        g.lineWidth = 1;
        g.beginPath();
        g.moveTo(x, y);
        g.lineTo(x + len, y);
        g.stroke();
      }
      g.restore();

      if (ph.stars) {
        g.save();
        for (let i = 0; i < 46; i++) {
          const x = rnd(i * 5.1) * w;
          const y = rnd(i * 7.3) * horizon * 0.85;
          const r = 0.4 + rnd(i * 9.7) * 0.8;
          g.globalAlpha = 0.25 + rnd(i * 11.3) * 0.55;
          g.fillStyle = '#dfe9ff';
          g.beginPath();
          g.arc(x, y, r, 0, TAU);
          g.fill();
        }
        g.restore();
      }
      // 地平线
      const hz = g.createLinearGradient(0, horizon - 12, 0, horizon + 12);
      hz.addColorStop(0, 'rgba(255,255,255,0)');
      hz.addColorStop(0.5, 'rgba(255,246,230,.22)');
      hz.addColorStop(1, 'rgba(255,255,255,0)');
      g.fillStyle = hz;
      g.fillRect(0, horizon - 12, w, 24);
    }

    drawBeams(g, w, h, cam, F) {
      const ph = this.ph;
      const sun = hexRgb('#' + ph.sunRgb.split(',').map((v) => Number(v).toString(16).padStart(2, '0')).join(''));
      const a = ph.beam;
      if (a < 0.01) return;
      SCENE.windows.forEach((win) => {
        if (win.room !== this.room) return;
        const len = win.wall === 'N' || win.wall === 'S' ? 2.3 : 2.1;
        let q = null;
        if (win.wall === 'N') {
          q = [[win.a, 0.008, 0.14], [win.b, 0.008, 0.14], [win.b + 0.35, 0.008, 0.14 + len], [win.a - 0.35, 0.008, 0.14 + len]];
        } else if (win.wall === 'S') {
          q = [[win.b, 0.008, 7.86], [win.a, 0.008, 7.86], [win.a - 0.25, 0.008, 7.86 - len], [win.b + 0.25, 0.008, 7.86 - len]];
        } else if (win.wall === 'E') {
          q = [[11.86, 0.008, win.a], [11.86, 0.008, win.b], [11.86 - len, 0.008, win.b + 0.2], [11.86 - len, 0.008, win.a - 0.2]];
        } else if (win.wall === 'W') {
          q = [[0.14, 0.008, win.b], [0.14, 0.008, win.a], [0.14 + len, 0.008, win.a - 0.2], [0.14 + len, 0.008, win.b + 0.2]];
        }
        if (!q) return;
        g.save();
        g.globalCompositeOperation = 'lighter';
        const camPts = q.map((p) => this.camPt(cam, p));
        const clipped = this.clipNear(camPts);
        if (clipped) {
          const screen = clipped.map((p) => [w / 2 + (p[0] / p[2]) * F, h / 2 - (p[1] / p[2]) * F]);
          g.beginPath();
          g.moveTo(screen[0][0], screen[0][1]);
          for (let i = 1; i < screen.length; i++) g.lineTo(screen[i][0], screen[i][1]);
          g.closePath();
          g.globalAlpha = a;
          g.fillStyle = rgbStr(sun);
          g.fill();
        }
        g.restore();
        g.globalAlpha = 1;
      });
    }

    herItem(cam) {
      const pos = this.herPos;
      if (!pos) return null;
      const cp = this.camPt(cam, [pos[0], this.herBase + this.herHeight * 0.5, pos[1]]);
      if (cp[2] <= NEAR) return null;
      return { her: true, depth: cp[2], x: pos[0], z: pos[1], base: this.herBase || 0, height: this.herHeight || 1.5, width: this.herWidth || 0.52, posture: this.herPosture || 'stand' };
    }

    drawHer(g, w, h, F, cam, it) {
      if (this.her === 'hidden' || this.her === 'away') return;
      // 站/坐交给 Live2D 叠加层；躺/泡澡仍用这里的被子团，睡着不能站着
      if (this.live2dHer && it.posture !== 'lie') return;
      if (it.posture === 'lie') {
        this.drawLie(g, w, h, F, cam, it);
        return;
      }
      const feet = this.camPt(cam, [it.x, it.base, it.z]);
      const head = this.camPt(cam, [it.x, it.base + it.height, it.z]);
      if (feet[2] <= NEAR || head[2] <= NEAR) return;
      const fx = w / 2 + (feet[0] / feet[2]) * F;
      const fy = h / 2 - (feet[1] / feet[2]) * F;
      const hx = w / 2 + (head[0] / head[2]) * F;
      const hy = h / 2 - (head[1] / head[2]) * F;
      const hp = Math.max(14, Math.hypot(hx - fx, hy - fy));
      const widthPx = it.posture === 'lie' ? hp * 2.2 : Math.max(10, hp * (it.width / Math.max(0.4, it.height)));
      drawFigure(g, {
        x: fx, y: fy, h: hp, w: widthPx,
        seat: (this.room === 'living' && it.posture === 'sit') ? 0 : (it.base || 0),
        posture: it.posture, asleep: this.asleep, t: this.t, phase: this.ph.key,
      });
    }

    /* 躺着的她：被子隆起的一团 + 靠窗那端的头（别画成直立的人） */
    drawLie(g, w, h, F, cam, it) {
      const body = this.camPt(cam, [it.x, it.base + 0.12, it.z + 0.06]);
      const head = this.camPt(cam, [it.x, it.base + 0.24, it.z - 0.42]);
      if (body[2] <= NEAR || head[2] <= NEAR) return;
      const bx = w / 2 + (body[0] / body[2]) * F;
      const by = h / 2 - (body[1] / body[2]) * F;
      const hx = w / 2 + (head[0] / head[2]) * F;
      const hy = h / 2 - (head[1] / head[2]) * F;
      const depth = Math.max(0.5, body[2]);
      const rx = clamp((0.56 / depth) * F, 16, w * 0.32);
      const ry = rx * 0.42;
      g.save();
      // 被子：一团圆头
      g.beginPath();
      g.ellipse(bx, by, rx, ry, 0, 0, TAU);
      g.fillStyle = '#eef2f3';
      g.fill();
      g.strokeStyle = 'rgba(58,46,40,.34)';
      g.lineWidth = 1.6;
      g.stroke();
      // 蓝边
      g.beginPath();
      g.ellipse(bx, by + ry * 0.16, rx * 0.82, ry * 0.72, 0, 0.15, Math.PI - 0.15);
      g.strokeStyle = 'rgba(122,178,200,.55)';
      g.lineWidth = Math.max(2, ry * 0.16);
      g.stroke();
      // 呼吸
      g.globalAlpha = 0.16 + 0.08 * Math.sin(this.t * 1.25);
      g.fillStyle = '#ffffff';
      g.beginPath();
      g.ellipse(bx, by - ry * 0.16, rx * 0.86, ry * 0.5, 0, 0, TAU);
      g.fill();
      g.globalAlpha = 1;
      // 头
      const hr = clamp((0.115 / Math.max(0.5, head[2])) * F, 5, 24);
      g.beginPath();
      g.arc(hx, hy, hr, 0, TAU);
      g.fillStyle = '#ffe2d4';
      g.fill();
      g.strokeStyle = 'rgba(198,120,100,.5)';
      g.lineWidth = 1;
      g.stroke();
      // 头发
      g.beginPath();
      g.arc(hx, hy - hr * 0.28, hr * 1.04, Math.PI * 1.02, Math.PI * 1.98);
      g.fillStyle = '#5fb4d6';
      g.fill();
      g.beginPath();
      g.ellipse(hx - hr * 0.92, hy + hr * 0.35, hr * 0.4, hr * 0.75, 0.3, 0, TAU);
      g.fill();
      // 闭眼 + 腮红
      g.strokeStyle = 'rgba(60,48,44,.6)';
      g.lineWidth = Math.max(1, hr * 0.12);
      g.beginPath();
      g.arc(hx, hy + hr * 0.12, hr * 0.42, 0.2, Math.PI - 0.2);
      g.stroke();
      g.fillStyle = 'rgba(240,150,140,.32)';
      g.beginPath();
      g.ellipse(hx - hr * 0.55, hy + hr * 0.5, hr * 0.26, hr * 0.12, 0, 0, TAU);
      g.ellipse(hx + hr * 0.55, hy + hr * 0.5, hr * 0.26, hr * 0.12, 0, 0, TAU);
      g.fill();
      // 泡澡加两团泡泡
      if (this.room === 'bathroom') {
        g.fillStyle = 'rgba(255,255,255,.75)';
        for (let i = 0; i < 5; i++) {
          const a = 0.4 + i * 1.1 + this.t * 0.15;
          g.beginPath();
          g.arc(bx + Math.cos(a) * rx * 0.6, by + Math.sin(a) * ry * 0.7, 2 + (i % 3) * 2.2, 0, TAU);
          g.fill();
        }
      }
      g.restore();
    }

    drawGrain(g, w, h, ph) {
      if (!this.grain) {
        const size = 160;
        const c = document.createElement('canvas');
        c.width = size;
        c.height = size;
        const cg = c.getContext('2d');
        const img = cg.createImageData(size, size);
        for (let i = 0; i < size * size; i++) {
          const v = (rnd(i * 0.017 + 3.1) * 255) | 0;
          img.data[i * 4] = v;
          img.data[i * 4 + 1] = v;
          img.data[i * 4 + 2] = v;
          img.data[i * 4 + 3] = 255;
        }
        cg.putImageData(img, 0, 0);
        this.grain = g.createPattern(c, 'repeat');
      }
      g.save();
      g.globalCompositeOperation = 'multiply';
      g.globalAlpha = 0.035;
      g.fillStyle = this.grain;
      g.fillRect(0, 0, w, h);
      g.globalCompositeOperation = 'lighter';
      g.globalAlpha = 0.022;
      g.fillStyle = this.grain;
      g.fillRect(0, 0, w, h);
      g.restore();
      // 暗角
      if (!this.vignette) {
        const v = g.createRadialGradient(w / 2, h * 0.46, Math.min(w, h) * 0.28, w / 2, h / 2, Math.max(w, h) * 0.72);
        v.addColorStop(0, 'rgba(0,0,0,0)');
        v.addColorStop(1, 'rgba(0,0,0,.34)');
        this.vignette = v;
      }
      g.globalAlpha = 1;
      g.fillStyle = this.vignette;
      g.fillRect(0, 0, w, h);
    }

    /* ---------------- 每帧动态层 ---------------- */
    draw() {
      const ctx = this.ctx;
      if (!ctx || !this.active) return;
      const w = this.w;
      const h = this.h;
      if (!w || !h) return;
      ctx.setTransform(this.dpr, 0, 0, this.dpr, 0, 0);
      ctx.clearRect(0, 0, w, h);
      if (!this.layer) this.bake(true);
      const fade = this.fadeAt ? clamp((performance.now() - this.fadeAt) / 240, 0, 1) : 1;
      ctx.globalAlpha = fade;
      ctx.drawImage(this.layer, 0, 0, w, h);
      ctx.globalAlpha = 1;
      const cam = this.camera();
      const F = (w / 2) / Math.tan(FOV / 2);
      this.updateHer(false);
      this.drawLamps(ctx, w, h, cam, F);
      this.drawDust(ctx, w, h, cam, F);
      if (this.live2dHer) this.drawHerShadow(ctx, w, h, cam, F);
      this.herDirty = false;
      // 每帧告诉她屏幕在哪：app.js 拿去摆 Live2D（站/坐才给 visible）
      if (this.onFrame) {
        this.frame = this.herFrame(w, h, F, cam);
        this.onFrame(this.frame);
      }
    }

    /* Live2D 是叠在画面上的，脚下补一小团接触阴影，别让她像贴纸浮着 */
    drawHerShadow(g, w, h, cam, F) {
      if (this.her !== 'here' || !this.herPos) return;
      if ((this.herPosture || 'stand') !== 'stand') return; // 坐着有家具挡着，不用画
      const feet = this.camPt(cam, [this.herPos[0], (this.herBase || 0) + 0.01, this.herPos[1]]);
      if (feet[2] <= NEAR) return;
      const fx = w / 2 + (feet[0] / feet[2]) * F;
      const fy = h / 2 - (feet[1] / feet[2]) * F;
      const r = clamp((0.26 / Math.max(0.4, feet[2])) * F, 6, w * 0.18);
      g.save();
      const grd = g.createRadialGradient(fx, fy, 1, fx, fy, r);
      grd.addColorStop(0, 'rgba(24,18,14,.34)');
      grd.addColorStop(0.7, 'rgba(24,18,14,.14)');
      grd.addColorStop(1, 'rgba(24,18,14,0)');
      g.fillStyle = grd;
      g.beginPath();
      g.ellipse(fx, fy, r, r * 0.34, 0, 0, TAU);
      g.fill();
      g.restore();
    }

    /* 她的脚底 / 坐垫接触点在屏幕上的位置、屏幕像素每米、是否该显示 */
    herFrame(w, h, F, cam) {
      const out = {
        visible: false, hidden: this.her === 'hidden', away: this.her === 'away',
        posture: this.herPosture || 'stand', phase: this.ph.key, asleep: this.asleep,
        room: this.room, x: 0, y: 0, height: 0, ppm: 0, seat: false,
      };
      if (this.her !== 'here' || !this.herPos) return out;
      if ((this.herPosture || 'stand') === 'lie') return out; // 躺/泡澡保留手绘
      const x = this.herPos[0];
      const z = this.herPos[1];
      const base = this.herBase || 0;
      const feet = this.camPt(cam, [x, base, z]);
      const head = this.camPt(cam, [x, base + (this.herHeight || 1.5), z]);
      const unit = this.camPt(cam, [x, base + 1, z]);
      if (feet[2] <= NEAR || head[2] <= NEAR || unit[2] <= NEAR) return out;
      const fx = w / 2 + (feet[0] / feet[2]) * F;
      const fy = h / 2 - (feet[1] / feet[2]) * F;
      const uy = h / 2 - (unit[1] / unit[2]) * F;
      const ppm = Math.max(4, Math.abs(fy - uy)); // 屏幕上 1 米有多少像素
      const seat = (this.herPosture || 'stand') === 'sit';
      const modelH = ppm * 1.5;                    // 站姿模型的屏幕高（坐姿按同一比例裁到腰）
      const top = fy - modelH * (seat ? 0.54 : 1);
      const halfW = modelH * 0.42;
      // 人完全在画面外就别把叠加层显出来（不然 host 亮着、模型在视口外面）
      out.visible = fy > -modelH * 0.15 && top < h + 20 && fx + halfW > -20 && fx - halfW < w + 20;
      out.x = fx;
      out.y = fy;
      out.ppm = ppm;
      out.height = Math.max(8, Math.abs(fy - uy) * (this.herHeight || 1.5));
      out.seat = seat;
      return out;
    }

    drawLamps(g, w, h, cam, F) {
      const level = this.asleep ? 0 : (this.ph.lamp == null ? this.ph.lampBase : this.ph.lamp);
      if (level <= 0.02) return;
      g.save();
      g.globalCompositeOperation = 'lighter';
      SCENE.lamps.forEach((l, i) => {
        if (l.room !== this.room) return;
        const cp = this.camPt(cam, [l.x, 2.42, l.z]);
        if (cp[2] <= 0.25) return;
        const sx = w / 2 + (cp[0] / cp[2]) * F;
        const sy = h / 2 - (cp[1] / cp[2]) * F;
        const r = Math.min(w, h) * (0.5 + l.a * 0.6) * (1.9 / (cp[2] + 1.2));
        const flick = 0.92 + 0.08 * Math.sin(this.t * (1.3 + i * 0.17) + i * 2.1);
        const a = 0.48 * l.a * level * flick;
        const grd = g.createRadialGradient(sx, sy, 1, sx, sy, r);
        grd.addColorStop(0, 'rgba(255,214,158,' + (a * 0.9).toFixed(3) + ')');
        grd.addColorStop(0.45, 'rgba(255,190,120,' + (a * 0.5).toFixed(3) + ')');
        grd.addColorStop(1, 'rgba(255,170,100,0)');
        g.fillStyle = grd;
        g.beginPath();
        g.arc(sx, sy, r, 0, TAU);
        g.fill();
        // 灯罩本体的一点暖芯
        g.globalAlpha = 0.5 * level;
        g.fillStyle = 'rgba(255,236,200,.85)';
        g.beginPath();
        g.arc(sx, sy, Math.max(1.3, r * 0.035), 0, TAU);
        g.fill();
        g.globalAlpha = 1;
      });
      g.restore();
    }

    drawDust(g, w, h, cam, F) {
      g.save();
      g.globalCompositeOperation = 'lighter';
      for (let i = 0; i < this.dust.length; i++) {
        const d = this.dust[i];
        const y = 0.25 + ((d.y + this.t * d.sp) % 2.4);
        const cp = this.camPt(cam, [d.x + Math.sin(this.t * 0.35 + d.ph) * 0.12, y, d.z]);
        if (cp[2] <= 0.35) continue;
        const sx = w / 2 + (cp[0] / cp[2]) * F;
        const sy = h / 2 - (cp[1] / cp[2]) * F;
        if (sx < -8 || sx > w + 8 || sy < -8 || sy > h + 8) continue;
        const r = clamp(1.4 / cp[2] * 2.2, 0.5, 1.9);
        g.globalAlpha = clamp(0.28 - cp[2] * 0.03, 0.04, 0.26) * (this.ph.key === 'day' ? 0.8 : 0.55);
        g.fillStyle = 'rgba(255,246,226,1)';
        g.beginPath();
        g.arc(sx, sy, r, 0, TAU);
        g.fill();
      }
      g.restore();
    }
  }

  /* ────────────────────────────── 她：2D 立绘 ────────────────────────────── */
  function drawFigure(g, o) {
    const { x, y, w, h, posture, asleep, t, seat } = o;
    const skin = '#ffe2d4';
    const skinShade = '#f0c6b6';
    const hair = '#8fd8f4';
    const hairDark = '#5fb4d6';
    const dress = '#f6f2ea';
    const dressShade = '#dfe8ea';
    const accent = '#7fb3d8';
    const line = 'rgba(48,38,34,.55)';
    const bob = Math.sin(t * 1.5) * h * 0.008;

    g.save();
    g.translate(x, y + bob);
    g.lineJoin = 'round';
    g.lineCap = 'round';

    // 脚下渐隐
    if (posture !== 'lie') {
      const grd = g.createRadialGradient(0, 0, 1, 0, 0, w * 0.9);
      grd.addColorStop(0, 'rgba(30,22,18,.34)');
      grd.addColorStop(1, 'rgba(30,22,18,0)');
      g.fillStyle = grd;
      g.beginPath();
      g.ellipse(0, 0, w * 0.9, w * 0.34, 0, 0, TAU);
      g.fill();
    }

    if (posture === 'lie') {
      // 床上 / 浴缸里的一团：毯子 + 头发 + 脸
      const bw = Math.max(w, h * 1.1);
      const bh = Math.max(h * 0.7, bw * 0.42);
      g.save();
      g.translate(0, -bh * 0.5);
      // 毯子
      g.beginPath();
      g.moveTo(-bw * 0.5, 0);
      g.quadraticCurveTo(-bw * 0.52, -bh * 1.05, -bw * 0.06, -bh * 1.08);
      g.quadraticCurveTo(bw * 0.45, -bh * 1.06, bw * 0.5, -bh * 0.18);
      g.quadraticCurveTo(bw * 0.56, bh * 0.2, 0, bh * 0.16);
      g.quadraticCurveTo(-bw * 0.5, bh * 0.12, -bw * 0.5, 0);
      g.closePath();
      g.fillStyle = '#eef2f3';
      g.fill();
      g.strokeStyle = line;
      g.lineWidth = 1.6;
      g.stroke();
      // 毯子上的蓝边
      g.strokeStyle = accent;
      g.lineWidth = Math.max(2, bh * 0.09);
      g.beginPath();
      g.moveTo(-bw * 0.45, bh * 0.02);
      g.quadraticCurveTo(0, -bh * 0.16, bw * 0.46, -bh * 0.02);
      g.stroke();
      // 枕头
      g.beginPath();
      g.ellipse(-bw * 0.34, -bh * 0.72, bw * 0.2, bh * 0.26, -0.18, 0, TAU);
      g.fillStyle = '#fdfaf3';
      g.fill();
      g.strokeStyle = line;
      g.lineWidth = 1.3;
      g.stroke();
      // 头发
      g.beginPath();
      g.ellipse(-bw * 0.27, -bh * 0.8, bw * 0.19, bh * 0.2, -0.12, 0, TAU);
      g.fillStyle = hair;
      g.fill();
      g.beginPath();
      g.ellipse(-bw * 0.42, -bh * 0.95, bw * 0.2, bh * 0.12, 0.35, 0, TAU);
      g.fillStyle = hairDark;
      g.fill();
      // 脸
      g.beginPath();
      g.arc(-bw * 0.17, -bh * 0.83, bh * 0.16, 0, TAU);
      g.fillStyle = skin;
      g.fill();
      g.strokeStyle = 'rgba(198,120,100,.5)';
      g.lineWidth = 1;
      g.stroke();
      // 闭眼
      g.strokeStyle = 'rgba(60,48,44,.6)';
      g.lineWidth = Math.max(1, bh * 0.03);
      g.beginPath();
      g.arc(-bw * 0.2, -bh * 0.85, bh * 0.055, 0.15, Math.PI - 0.15);
      g.stroke();
      // 呼吸
      g.globalAlpha = 0.16 + 0.1 * Math.sin(t * 1.2);
      g.fillStyle = '#ffffff';
      g.beginPath();
      g.ellipse(bw * 0.06, -bh * 0.5, bw * 0.26, bh * 0.28, 0, 0, TAU);
      g.fill();
      g.restore();
      g.restore();
      return;
    }

    const H = h;
    const sit = posture === 'sit';
    const legLen = H * 0.46;
    const hipY = sit ? H * 0.03 : -legLen;
    const waistY = -H * (sit ? 0.46 : 0.56);
    const shoulderY = -H * (sit ? 0.62 : 0.78);
    const headR = H * 0.095;
    const headY = shoulderY - headR * 0.55;

    // 腿
    g.strokeStyle = skin;
    g.lineWidth = H * 0.075;
    if (sit && (seat || 0) < 0.15) {
      // 坐在地上：两条腿盘在身前
      g.beginPath();
      g.moveTo(-H * 0.04, -H * 0.02);
      g.lineTo(-H * 0.13, H * 0.1);
      g.lineTo(-H * 0.03, H * 0.06);
      g.moveTo(H * 0.04, -H * 0.02);
      g.lineTo(H * 0.13, H * 0.1);
      g.lineTo(H * 0.03, H * 0.06);
      g.stroke();
      g.fillStyle = '#4d5a66';
      g.beginPath();
      g.ellipse(-H * 0.03, H * 0.07, H * 0.05, H * 0.02, 0, 0, TAU);
      g.ellipse(H * 0.03, H * 0.07, H * 0.05, H * 0.02, 0, 0, TAU);
      g.fill();
    } else if (sit) {
      // 坐在沙发/椅子上：大腿向前、小腿垂在座位前
      g.beginPath();
      g.moveTo(-H * 0.05, -H * 0.01);
      g.lineTo(-H * 0.11, H * 0.2);
      g.lineTo(-H * 0.075, H * 0.36);
      g.moveTo(H * 0.05, -H * 0.01);
      g.lineTo(H * 0.11, H * 0.2);
      g.lineTo(H * 0.075, H * 0.36);
      g.stroke();
      g.fillStyle = '#4d5a66';
      g.beginPath();
      g.ellipse(-H * 0.075, H * 0.37, H * 0.045, H * 0.02, 0, 0, TAU);
      g.ellipse(H * 0.075, H * 0.37, H * 0.045, H * 0.02, 0, 0, TAU);
      g.fill();
    } else {
      g.beginPath();
      g.moveTo(-H * 0.05, hipY);
      g.lineTo(-H * 0.055, -H * 0.01);
      g.moveTo(H * 0.05, hipY);
      g.lineTo(H * 0.055, -H * 0.01);
      g.stroke();
      g.fillStyle = '#4d5a66';
      g.beginPath();
      g.ellipse(-H * 0.06, -H * 0.006, H * 0.045, H * 0.02, 0, 0, TAU);
      g.ellipse(H * 0.06, -H * 0.006, H * 0.045, H * 0.02, 0, 0, TAU);
      g.fill();
    }

    // 裙子
    g.beginPath();
    g.moveTo(-H * 0.085, waistY);
    g.lineTo(H * 0.085, waistY);
    g.quadraticCurveTo(H * 0.15, hipY + H * 0.04, H * 0.17, hipY + H * 0.02);
    g.quadraticCurveTo(0, hipY + H * 0.1, -H * 0.17, hipY + H * 0.02);
    g.quadraticCurveTo(-H * 0.15, hipY + H * 0.04, -H * 0.085, waistY);
    g.closePath();
    g.fillStyle = dress;
    g.fill();
    g.strokeStyle = line;
    g.lineWidth = 1.5;
    g.stroke();
    // 裙摆阴影
    g.beginPath();
    g.moveTo(-H * 0.12, hipY + H * 0.03);
    g.quadraticCurveTo(0, hipY + H * 0.075, H * 0.12, hipY + H * 0.03);
    g.strokeStyle = dressShade;
    g.lineWidth = H * 0.02;
    g.stroke();

    // 上身
    g.beginPath();
    g.moveTo(-H * 0.075, shoulderY);
    g.quadraticCurveTo(-H * 0.1, waistY - H * 0.06, -H * 0.085, waistY);
    g.lineTo(H * 0.085, waistY);
    g.quadraticCurveTo(H * 0.1, waistY - H * 0.06, H * 0.075, shoulderY);
    g.closePath();
    g.fillStyle = dress;
    g.fill();
    g.strokeStyle = line;
    g.lineWidth = 1.5;
    g.stroke();
    // 围裙 / 领口
    g.beginPath();
    g.moveTo(-H * 0.055, shoulderY + H * 0.01);
    g.lineTo(H * 0.055, shoulderY + H * 0.01);
    g.lineTo(H * 0.04, waistY + H * 0.03);
    g.lineTo(-H * 0.04, waistY + H * 0.03);
    g.closePath();
    g.fillStyle = accent;
    g.globalAlpha = 0.5;
    g.fill();
    g.globalAlpha = 1;

    // 手臂
    g.strokeStyle = skin;
    g.lineWidth = H * 0.052;
    const armSwing = sit ? 0.02 : Math.sin(t * 1.5) * 0.012;
    g.beginPath();
    g.moveTo(-H * 0.075, shoulderY + H * 0.02);
    g.quadraticCurveTo(-H * 0.12, waistY - H * 0.02 + armSwing * H, -H * 0.1, waistY + H * 0.06);
    g.moveTo(H * 0.075, shoulderY + H * 0.02);
    g.quadraticCurveTo(H * 0.12, waistY - H * 0.02 - armSwing * H, H * 0.1, waistY + H * 0.06);
    g.stroke();

    // 尾巴
    g.beginPath();
    g.moveTo(H * 0.08, hipY + H * 0.04);
    g.bezierCurveTo(H * 0.26, hipY + H * 0.02, H * 0.26, hipY - H * 0.1, H * 0.18, hipY - H * 0.12);
    g.strokeStyle = accent;
    g.lineWidth = H * 0.045;
    g.stroke();
    g.beginPath();
    g.moveTo(H * 0.08, hipY + H * 0.04);
    g.bezierCurveTo(H * 0.26, hipY + H * 0.02, H * 0.26, hipY - H * 0.1, H * 0.18, hipY - H * 0.12);
    g.strokeStyle = 'rgba(120,190,220,.55)';
    g.lineWidth = H * 0.018;
    g.stroke();

    // 头发（后层）
    g.beginPath();
    g.moveTo(-headR * 1.05, headY + headR * 0.2);
    g.quadraticCurveTo(-headR * 1.25, headY + headR * 2.2, -headR * 0.6, headY + headR * 2.5);
    g.quadraticCurveTo(headR * 0.2, headY + headR * 2.6, headR * 0.85, headY + headR * 2.1);
    g.quadraticCurveTo(headR * 1.2, headY + headR * 0.4, headR * 1.0, headY);
    g.closePath();
    g.fillStyle = hairDark;
    g.fill();

    // 脖子 + 头
    g.strokeStyle = skinShade;
    g.lineWidth = H * 0.04;
    g.beginPath();
    g.moveTo(0, shoulderY - H * 0.005);
    g.lineTo(0, shoulderY - H * 0.03);
    g.stroke();
    g.beginPath();
    g.arc(0, headY, headR, 0, TAU);
    g.fillStyle = skin;
    g.fill();
    g.strokeStyle = 'rgba(198,120,100,.55)';
    g.lineWidth = 1.2;
    g.stroke();

    // 刘海 + 呆毛
    g.beginPath();
    g.arc(0, headY - headR * 0.12, headR * 1.03, Math.PI * 1.02, Math.PI * 1.98);
    g.quadraticCurveTo(headR * 0.5, headY - headR * 0.2, headR * 0.2, headY - headR * 0.75);
    g.quadraticCurveTo(-headR * 0.3, headY - headR * 0.1, -headR * 1.03, headY - headR * 0.05);
    g.closePath();
    g.fillStyle = hair;
    g.fill();
    g.strokeStyle = 'rgba(70,150,180,.4)';
    g.lineWidth = 1;
    g.stroke();
    g.beginPath();
    g.moveTo(-headR * 0.2, headY - headR * 0.95);
    g.quadraticCurveTo(headR * 0.1, headY - headR * 1.45, headR * 0.35, headY - headR * 1.0);
    g.strokeStyle = hair;
    g.lineWidth = H * 0.02;
    g.stroke();

    // 眼睛（睡着就闭着）
    if (asleep) {
      g.strokeStyle = 'rgba(60,48,44,.6)';
      g.lineWidth = Math.max(1, H * 0.012);
      g.beginPath();
      g.arc(-headR * 0.38, headY + headR * 0.08, headR * 0.2, 0.2, Math.PI - 0.2);
      g.arc(headR * 0.38, headY + headR * 0.08, headR * 0.2, 0.2, Math.PI - 0.2);
      g.stroke();
    } else {
      g.fillStyle = 'rgba(46,70,86,.9)';
      g.beginPath();
      g.ellipse(-headR * 0.36, headY + headR * 0.06, headR * 0.13, headR * 0.19, 0, 0, TAU);
      g.ellipse(headR * 0.36, headY + headR * 0.06, headR * 0.13, headR * 0.19, 0, 0, TAU);
      g.fill();
      g.fillStyle = 'rgba(255,255,255,.85)';
      g.beginPath();
      g.arc(-headR * 0.32, headY, headR * 0.05, 0, TAU);
      g.arc(headR * 0.4, headY, headR * 0.05, 0, TAU);
      g.fill();
      // 腮红
      g.fillStyle = 'rgba(240,150,140,.35)';
      g.beginPath();
      g.ellipse(-headR * 0.62, headY + headR * 0.34, headR * 0.2, headR * 0.1, 0, 0, TAU);
      g.ellipse(headR * 0.62, headY + headR * 0.34, headR * 0.2, headR * 0.1, 0, 0, TAU);
      g.fill();
    }
    // 嘴
    g.strokeStyle = 'rgba(180,100,90,.65)';
    g.lineWidth = Math.max(1, H * 0.01);
    g.beginPath();
    g.arc(0, headY + headR * 0.32, headR * 0.16, 0.35, Math.PI - 0.35);
    g.stroke();

    g.restore();
  }

  /* ────────────────────────────── 导出 ────────────────────────────── */
  const inst = new HouseFP();
  SCENE.floors = [];
  SCENE.ceilings = [];
  SCENE.boxes = [];
  SCENE.rugs = [];
  SCENE.lamps = [];
  SCENE.decals = [];
  SCENE.windows = [];
  SCENE.spots = {};

  const built = buildScene();
  SCENE.floors = built.floors;
  SCENE.ceilings = built.ceilings;
  SCENE.boxes = built.boxes;
  SCENE.rugs = built.rugs;
  SCENE.lamps = built.lamps;
  SCENE.decals = built.decals;
  SCENE.windows = built.windows;
  SCENE.spots = built.spots;

  inst.rooms = ROOMS;
  inst.pointsMap = POINTS;
  inst.doorsMap = DOORS;
  inst.scene = SCENE;
  inst.rebuild = buildScene;
  global.HouseFP = inst;
}(window));
