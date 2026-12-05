/* ────────────────────────────────────────────────────────────────
 * 花影落闲庭的 Live2D 渲染层
 *
 * 这个模型是 VTube Studio 导出的：没有 motion3.json，EyeBlink 组是空的，
 * 表情靠 PARAM_EXP* 开关参数切换。所以这里不播动画文件，全部程序化驱动：
 *   呼吸 / 待机微动 / 眨眼（交给引擎自己的 EyeBlink）
 *   手势（挥手、点头、歪头…）走关节参数的关键帧
 *   表情走模型自带的 exp3.json
 *   视线跟鼠标或按指令转
 *
 * 对外只有一个全局对象：Fish2D
 *   const fish = await Fish2D.create()
 *   fish.attach(el, {heightRatio, bottom})   挂进容器并自适应
 *   fish.detach()                            摘下来（省电/关通话）
 *   fish.expression('blush')                 换表情，7 秒后自动回 normal
 *   fish.play('wave')                        播手势（队列最多两个）
 *   fish.gaze('camera'|'away'|'left'|'right'|'up'|'down')
 *   fish.lookAt(nx, ny)                      鼠标跟随，-1..1
 *   fish.setSpeaking(bool)                   说话时嘴动
 *   fish.destroy()
 * ──────────────────────────────────────────────────────────────── */
(function (global) {
  'use strict';

  /* 模型地址按脚本自身位置算，不按页面地址：
     面板里页面在 /views/house/，冒烟测试页在别处，用脚本地址两边都对。 */
  var SCRIPT_BASE = (function () {
    try {
      var src = document.currentScript && document.currentScript.src;
      if (src) return new URL('.', src).href;
    } catch (e) { /* 落到下面的相对路径 */ }
    return './';
  })();
  var MODEL_URL = SCRIPT_BASE + 'live2d/tide/tide.model3.json';

  /* 参数名集中放这里，换模型只改这一块 */
  var ID = {
    angleX: 'ParamAngleX', angleY: 'ParamAngleY', angleZ: 'ParamAngleZ',
    bodyX: 'ParamBodyAngleX', bodyY: 'ParamBodyAngleY', bodyZ: 'ParamBodyAngleZ',
    ballX: 'ParamEyeBallX', ballY: 'ParamEyeBallY',
    mouthY: 'ParamMouthOpenY', mouthForm: 'ParamMouthForm',
    browLY: 'ParamBrowLY', browRY: 'ParamBrowRY',
    browLAngle: 'ParamBrowLAngle', browRAngle: 'ParamBrowRAngle',
    breath: 'ParamBreath',
    armL1: 'Param_arm_L1', armL2: 'Param_arm_L2', armL3: 'Param_arm_L3', armL4: 'Param_arm_L4',
    armR1: 'Param_arm_R1', armR2: 'Param_arm_R2', armR3: 'Param_arm_R3', armR4: 'Param_arm_R4',
    earL: 'ParamTWL25', earR: 'ParamTWL30',
    tail1: 'Param_Angle_Rotation_2_ArtMesh367',
    tail2: 'Param_Angle_Rotation_3_ArtMesh367',
    tail3: 'Param_Angle_Rotation_4_ArtMesh367',
    tail4: 'Param_Angle_Rotation_5_ArtMesh367',
    tail5: 'Param_Angle_Rotation_6_ArtMesh367'
  };

  var clamp = function (v, a, b) { return v < a ? a : (v > b ? b : v); };
  var lerp = function (a, b, t) { return a + (b - a) * t; };

  /* 手势：数值是“参数范围的百分比”，不写死绝对值。
     frame(t) 返回一层相对待机姿势的偏移，t 是 0..1 的进度。

     幅度是照着这套绑定实测出来的：头 ±30°、身体 ±30°、手臂 ±30°、耳朵 ±30°、尾巴 ±45°。
     手臂只有“肩/肘/腕各转 30 度”，抬不到脸边，所以手势以头、身、眼、耳、尾为主，
     手臂只做小幅摆动，别指望它能挥手过头顶。 */
  var GESTURES = {
    /* 抬手打招呼 */
    wave: { dur: 3.2, frame: function (t) {
      var up = t < 0.2 ? t / 0.2 : (t > 0.8 ? (1 - t) / 0.2 : 1);
      var swing = Math.sin(t * Math.PI * 6) * 0.5;
      return { armR1: 0.55 * up, armR2: 0.3 * up, armR3: swing * up, armR4: 0.25 * up,
               angleZ: 0.2 * up, angleX: -0.1 * up, mouthForm: 0.4 * up };
    } },
    /* 点头 */
    nod: { dur: 1.6, frame: function (t) {
      var s = Math.sin(t * Math.PI * 2) * (1 - t * 0.4);
      return { angleY: -0.55 * s, browLY: 0.2 * s, browRY: 0.2 * s };
    } },
    /* 摇头 */
    shake: { dur: 1.6, frame: function (t) {
      var s = Math.sin(t * Math.PI * 4) * (1 - t * 0.5);
      return { angleX: 0.5 * s, bodyX: 0.2 * s };
    } },
    /* 歪头 */
    tilt: { dur: 2.4, frame: function (t) {
      var k = t < 0.25 ? t / 0.25 : (t > 0.75 ? (1 - t) / 0.25 : 1);
      return { angleZ: 0.8 * k, angleX: -0.15 * k, earL: 0.5 * k, earR: 0.5 * k };
    } },
    /* 害羞：低头、缩肩，脸红交给 expression 叠 */
    shy: { dur: 3.2, frame: function (t) {
      var k = t < 0.2 ? t / 0.2 : (t > 0.72 ? (1 - t) / 0.28 : 1);
      return { angleY: 0.5 * k, angleX: 0.25 * k, ballY: -0.6 * k, ballX: -0.3 * k,
               browLY: -0.35 * k, browRY: -0.35 * k, bodyZ: 0.2 * k };
    } },
    /* 笑 */
    laugh: { dur: 2.6, frame: function (t) {
      var k = t < 0.18 ? t / 0.18 : (t > 0.7 ? (1 - t) / 0.3 : 1);
      var bounce = Math.abs(Math.sin(t * Math.PI * 5)) * 0.3 * k;
      return { angleY: -0.45 * k - bounce, bodyY: -bounce * 0.6, mouthY: 0.55 * k,
               browLY: 0.4 * k, browRY: 0.4 * k };
    } },
    /* 想事情 */
    think: { dur: 3.2, frame: function (t) {
      var k = t < 0.2 ? t / 0.2 : (t > 0.8 ? (1 - t) / 0.2 : 1);
      return { angleX: -0.45 * k, angleY: 0.3 * k, angleZ: -0.25 * k, ballX: 0.8 * k,
               ballY: 0.6 * k, browLAngle: -0.5 * k, browRAngle: -0.5 * k };
    } },
    /* 伸懒腰 */
    stretch: { dur: 3.4, frame: function (t) {
      var k = t < 0.3 ? t / 0.3 : (t > 0.65 ? (1 - t) / 0.35 : 1);
      return { armL1: 0.7 * k, armL2: 0.35 * k, armR1: 0.7 * k, armR2: 0.35 * k,
               angleY: 0.4 * k, bodyY: 0.25 * k, mouthY: 0.5 * k };
    } },
    /* 打哈欠 */
    yawn: { dur: 3.0, frame: function (t) {
      var k = t < 0.25 ? t / 0.25 : (t > 0.7 ? (1 - t) / 0.3 : 1);
      return { mouthY: 0.95 * k, angleY: 0.45 * k, armR2: 0.4 * k };
    } },
    /* 嘟嘴生气 */
    pout: { dur: 2.8, frame: function (t) {
      var k = t < 0.15 ? t / 0.15 : (t > 0.8 ? (1 - t) / 0.2 : 1);
      return { angleX: 0.5 * k, angleZ: 0.25 * k, browLAngle: -0.7 * k, browRAngle: -0.7 * k,
               browLY: 0.4 * k, browRY: 0.4 * k, bodyX: -0.2 * k };
    } },
    /* 惊讶 */
    surprised: { dur: 2.0, frame: function (t) {
      var k = t < 0.12 ? t / 0.12 : (t > 0.7 ? (1 - t) / 0.3 : 1);
      return { angleY: -0.35 * k, mouthY: 0.6 * k, ballY: 0.25 * k,
               browLY: 0.9 * k, browRY: 0.9 * k, bodyX: -0.25 * k };
    } },
    /* 摇尾巴 */
    tail: { dur: 3.0, frame: function (t) {
      var k = t < 0.15 ? t / 0.15 : (t > 0.8 ? (1 - t) / 0.2 : 1);
      var w = Math.sin(t * Math.PI * 8) * k;
      return { tail1: 0.55 * w, tail2: 0.75 * w, tail3: 0.9 * w, tail4: 0.7 * w, tail5: 0.5 * w,
               bodyZ: 0.2 * w, earL: 0.4 * k };
    } }
  };

  /* 下面三组要和 Python 里的提示词词表保持一致 */
  var MOTIONS = ['idle'].concat(Object.keys(GESTURES));
  var EXPRESSIONS = ['normal', 'smile', 'blush', 'teeth', 'pout', 'omouth',
    'surprised', 'speechless', 'squint', 'worried', 'drool', 'dark'];
  var GAZES = ['camera', 'away', 'left', 'right', 'up', 'down'];

  function create() {
    if (!global.PIXI || !global.PIXI.live2d) {
      throw new Error('Live2D 运行库没加载：缺 pixi 或 pixi-live2d-display');
    }

    var app = null;
    var model = null;
    var core = null;
    var channels = {};          // key -> {index, min, max, def, cur, touched}
    var view = document.createElement('canvas');
    view.className = 'live2d-canvas';

    var state = {
      host: null,
      opts: { heightRatio: 0.92, bottom: 0.02, mirror: false, offsetY: 0, crop: false },
      gaze: 'camera',
      look: null,
      speaking: false,
      mouthPhase: 0,
      gesture: null,
      queue: [],
      expression: 'normal',
      expTimer: 0,
      time: 0,
      dt: 1 / 60,
      pose: {},
      ready: false,
      destroyed: false,
      lastWrite: 0,
      /* 第一人称用：{x, y, height, clipBottom, opacity, filter}，见 place() */
      place: null,
      running: false
    };

    /* ------------------------------------------------------------ 参数 */

    function bindParams() {
      core = model.internalModel.coreModel;
      Object.keys(ID).forEach(function (key) {
        var id = ID[key];
        var index = core.getParameterIndex(id);
        if (index == null || index < 0) return;
        channels[key] = {
          index: index,
          min: core.getParameterMinimumValue(index),
          max: core.getParameterMaximumValue(index),
          def: core.getParameterDefaultValue(index),
          cur: core.getParameterDefaultValue(index),
          touched: false
        };
      });
    }

    /* -1..1 的幅度换算成真实值：往正方向按 (max-def)，往负方向按 (def-min) */
    function valueOf(ch, amp) {
      var a = clamp(amp, -1, 1);
      return a >= 0 ? ch.def + (ch.max - ch.def) * a : ch.def + (ch.def - ch.min) * a;
    }

    function applyPose() {
      if (!channels || !core) return;
      var dt = clamp(state.dt, 0.001, 0.08);
      var k = Math.min(1, dt * 10);
      var pose = state.pose;
      for (var key in channels) {
        if (!Object.prototype.hasOwnProperty.call(channels, key)) continue;
        var ch = channels[key];
        if (Object.prototype.hasOwnProperty.call(pose, key)) {
          var target = valueOf(ch, pose[key]);
          ch.cur = lerp(ch.cur, target, k);
          ch.touched = true;
        } else if (ch.touched) {
          ch.cur = lerp(ch.cur, ch.def, Math.min(1, dt * 3.5));
          if (Math.abs(ch.cur - ch.def) < 0.0015) { ch.cur = ch.def; ch.touched = false; }
        }
        if (ch.touched) core.setParameterValueByIndex(ch.index, ch.cur, 1);
      }
      state.lastWrite = state.time;
      state.writes = (state.writes || 0) + 1;
    }

    /* ------------------------------------------------------------ 每帧姿势 */

    function gazeValues() {
      var g = state.gaze;
      var out = { ballX: 0, ballY: 0, angleX: 0, angleY: 0, angleZ: 0 };
      if (g === 'away') { out.ballX = -0.85; out.ballY = 0.15; out.angleX = -0.35; out.angleZ = 0.08; }
      else if (g === 'left') { out.ballX = -0.75; out.ballY = 0.05; out.angleX = -0.3; }
      else if (g === 'right') { out.ballX = 0.75; out.ballY = 0.05; out.angleX = 0.3; }
      else if (g === 'up') { out.ballX = 0.1; out.ballY = 0.8; out.angleY = 0.3; }
      else if (g === 'down') { out.ballX = 0; out.ballY = -0.7; out.angleY = -0.3; }
      return out;
    }

    function buildPose(dt) {
      state.time += dt;
      state.dt = dt;
      var t = state.time;
      var pose = {};

      /* 待机层：呼吸 + 极轻微的摆动 */
      var swayX = Math.sin(t * 0.7) * 0.055;
      var swayY = Math.sin(t * 1.13 + 1.2) * 0.045;
      var swayZ = Math.sin(t * 0.53 + 0.4) * 0.045;
      var gz = gazeValues();
      var look = state.look;

      pose.ballX = gz.ballX + (look ? look.x * 0.85 : 0);
      pose.ballY = gz.ballY + (look ? -look.y * 0.65 : 0);
      pose.angleX = gz.angleX + swayX + (look ? look.x * 0.22 : 0);
      pose.angleY = gz.angleY + swayY + (look ? -look.y * 0.14 : 0);
      pose.angleZ = gz.angleZ + swayZ;
      pose.bodyX = pose.angleX * 0.32;
      pose.bodyZ = Math.sin(t * 0.61) * 0.04 + (gz.angleZ * 0.3);
      pose.breath = 0.5 + 0.5 * Math.sin(t * 1.6);
      pose.earL = 0.05 + Math.sin(t * 1.7) * 0.06;
      pose.earR = 0.05 + Math.sin(t * 1.7 + 0.7) * 0.06;

      /* 说话时的嘴 */
      state.mouthPhase += dt * (9 + 4 * Math.sin(t * 2.1));
      if (state.speaking) {
        var m = Math.sin(state.mouthPhase) * 0.5 + 0.5;
        pose.mouthY = 0.12 + m * 0.42;
      } else {
        pose.mouthY = 0.02 + Math.max(0, Math.sin(t * 0.9)) * 0.03;
      }

      /* 手势层盖在待机层上面 */
      if (state.gesture) {
        var g = state.gesture;
        var gf = GESTURES[g.name];
        if (!state.frozen) g.t += dt / g.dur;
        if (!gf || g.t >= 1) {
          state.gesture = null;
          var next = state.queue.shift();
          if (next) state.gesture = { name: next, t: 0, dur: GESTURES[next].dur };
        } else {
          var want = gf.frame(clamp(g.t, 0, 1));
          for (var name in want) {
            if (!Object.prototype.hasOwnProperty.call(want, name)) continue;
            pose[name] = (pose[name] || 0) + want[name];
          }
        }
      }

      state.pose = pose;
    }

    /* ------------------------------------------------------------ 画布 */

    /* 用实际顶点包围盒来对齐，别信 internalModel.width/height：
       这个模型不少部件画在画布外面，按画布算会放大到只看见腿。 */
    function layout() {
      if (!state.host || !model) return;
      var w = Math.max(1, state.host.clientWidth);
      var h = Math.max(1, state.host.clientHeight);
      app.renderer.resize(w, h);

      model.scale.set(1);
      model.position.set(0, 0);
      model.pivot.set(0, 0);
      var b = model.getLocalBounds();
      if (!b || !isFinite(b.width) || b.width <= 0 || b.height <= 0) {
        b = { x: 0, y: 0, width: model.internalModel.width, height: model.internalModel.height };
      }

      var targetH = h * state.opts.heightRatio;
      var s = targetH / b.height;
      /* crop=true 时允许人物比画面宽/高（用来做通话里的半身特写），否则按宽度收住 */
      if (!state.opts.crop && b.width * s > w * 0.98) s = (w * 0.98) / b.width;
      model.scale.set(s);
      model.pivot.set(b.x + b.width / 2, b.y + b.height);
      model.position.set(w / 2, h * (1 - state.opts.bottom) + state.opts.offsetY * h);
      state.fit = { scale: s, bounds: b, w: w, h: h };
      applyCss();
    }

    /* 把画布放到屏幕上的某个点（第一人称用）。

      模型在画布里是「撑满 host 高度、脚底贴画布底部中心」的（attach 时给
      heightRatio:1 / bottom:0 / crop:true 就是严格的这个状态），所以这里只需要一个
      CSS 变换：把画布底边中心挪到 (x, y)，再按 height / hostH 缩放。

      - height：模型（未裁切时）在屏幕上的高度，单位 px
      - clipBottom：从底部裁掉的比例 0..0.85（坐姿裁掉腿，只留上半身）
      - 裁掉以后可见部分的底边正好落在 (x, y) 上
      - filter：按光照阶段给她的色温（只作用在她身上，不整屏滤镜） */
    function applyCss() {
      if (!view || !app || !app.renderer) return;
      var p = state.place;
      var mirror = state.opts.mirror ? -1 : 1;
      if (!p) {
        view.style.transformOrigin = '50% 100%';
        view.style.transform = state.opts.mirror ? 'scaleX(-1)' : '';
        view.style.clipPath = '';
        view.style.opacity = '';
        view.style.filter = '';
        return;
      }
      var W = Math.max(1, state.host ? state.host.clientWidth : app.renderer.width);
      var H = Math.max(1, state.host ? state.host.clientHeight : app.renderer.height);
      var cut = clamp(Number(p.clipBottom) || 0, 0, 0.85);
      var k = clamp(Number(p.height) || 1, 1, 40000) / H;
      var dx = (Number(p.x) || 0) - W / 2;
      var dy = (Number(p.y) || 0) - H + cut * H * k;
      view.style.transformOrigin = '50% 100%';
      view.style.transform = 'translate(' + dx.toFixed(2) + 'px,' + dy.toFixed(2) + 'px) scale(' +
        (k * mirror).toFixed(4) + ',' + k.toFixed(4) + ')';
      // 坐姿：从腰部往下渐隐，腿不露出来，也不会被硬切一刀
      if (cut > 0) {
        var solid = Math.max(0, (1 - cut) * 100 - 6).toFixed(2);
        var end = Math.min(100, (1 - cut) * 100).toFixed(2);
        var mask = 'linear-gradient(to bottom, rgba(0,0,0,1) ' + solid + '%, rgba(0,0,0,0) ' + end + '%)';
        view.style.maskImage = mask;
        view.style.webkitMaskImage = mask;
        view.style.clipPath = '';
      } else {
        view.style.maskImage = '';
        view.style.webkitMaskImage = '';
        view.style.clipPath = '';
      }
      view.style.opacity = p.opacity == null ? '' : String(clamp(Number(p.opacity), 0, 1));
      view.style.filter = p.filter || '';
    }

    function initApp() {
      app = new PIXI.Application({
        view: view,
        width: 4,
        height: 4,
        backgroundAlpha: 0,
        antialias: true,
        autoDensity: true,
        resolution: Math.min(global.devicePixelRatio || 1, 2),
        powerPreference: 'high-performance'
      });
      app.ticker.stop();
      app.ticker.add(function () { buildPose(app.ticker.deltaMS / 1000); });
    }

    var api = {
      get model() { return model; },
      get canvas() { return view; },
      get ready() { return state.ready; },

      async load() {
        initApp();
        model = await PIXI.live2d.Live2DModel.from(MODEL_URL, { autoInteract: false });
        model.interactive = false;
        model.anchor.set(0.5, 0.5);
        app.stage.addChild(model);
        bindParams();

        model.internalModel.on('beforeModelUpdate', function () {
          applyPose();
        });
        state.ready = true;
        return api;
      },

      attach(host, opts) {
        if (!state.ready) return api;
        if (opts) {
          if (opts.heightRatio != null) state.opts.heightRatio = opts.heightRatio;
          if (opts.bottom != null) state.opts.bottom = opts.bottom;
          if (opts.offsetY != null) state.opts.offsetY = opts.offsetY;
          if (opts.mirror != null) state.opts.mirror = !!opts.mirror;
          if (opts.crop != null) state.opts.crop = !!opts.crop;
        }
        // 换 host 就清掉第一人称的摆放，别把上一个容器的坐标带过去
        if (state.host !== host) state.place = null;
        state.host = host;
        if (view.parentNode !== host) host.appendChild(view);
        layout();
        if (global.ResizeObserver) {
          if (!state.observer) {
            state.observer = new ResizeObserver(function () { layout(); });
          }
          try { state.observer.disconnect(); } catch (e) { /* ignore */ }
          state.observer.observe(host);
        }
        if (!state.running) { app.ticker.start(); state.running = true; }
        return api;
      },

      detach() {
        if (app && state.running) { app.ticker.stop(); state.running = false; }
        if (state.observer) { try { state.observer.disconnect(); } catch (e) { /* ignore */ } }
        if (view.parentNode) view.parentNode.removeChild(view);
        state.host = null;
        state.place = null;
        return api;
      },

      /* 第一人称每帧摆位；传 null 复位（回到通话/整屋的默认布局） */
      place(p) {
        if (!state.ready) return api;
        state.place = p ? p : null;
        applyCss();
        return api;
      },

      /* 只在第一人称里用：她不在画面里时停 ticker，省电 */
      pause() {
        if (app && state.running) { app.ticker.stop(); state.running = false; }
        return api;
      },

      resume() {
        if (app && !state.running) { app.ticker.start(); state.running = true; }
        return api;
      },

      expression(name, immediately) {
        if (!state.ready) return api;
        var want = EXPRESSIONS.indexOf(name) >= 0 ? name : 'normal';
        if (want === state.expression) return api;
        state.expression = want;
        try { model.expression(want, !!immediately); } catch (e) { /* 模型里没有这个表情就算了 */ }
        clearTimeout(state.expTimer);
        if (want !== 'normal') {
          state.expTimer = setTimeout(function () { api.expression('normal'); }, 7000);
        }
        return api;
      },

      play(name, opts) {
        if (!state.ready) return api;
        var list = Array.isArray(name) ? name : [name];
        var force = opts && opts.force;
        list.forEach(function (n) {
          if (!n || n === 'idle' || n === 'none' || !GESTURES[n]) return;
          if (!state.gesture) { state.frozen = false; state.gesture = { name: n, t: 0, dur: GESTURES[n].dur }; }
          else if (force) state.gesture = { name: n, t: 0, dur: GESTURES[n].dur };
          else if (state.queue.length < 2) state.queue.push(n);
        });
        return api;
      },

      stop() {
        state.gesture = null;
        state.queue = [];
        return api;
      },

      /* 调试/截图用：把某个手势定格在 progress 处，立刻生效不渐变 */
      snap(name, progress) {
        if (!state.ready) return api;
        if (!GESTURES[name]) { state.gesture = null; return api; }
        state.gesture = { name: name, t: clamp(progress == null ? 0.5 : progress, 0, 0.98), dur: GESTURES[name].dur };
        state.frozen = true;
        buildPose(0.016);
        var pose = state.pose;
        for (var key in channels) {
          if (!Object.prototype.hasOwnProperty.call(channels, key)) continue;
          var ch = channels[key];
          if (!Object.prototype.hasOwnProperty.call(pose, key)) continue;
          ch.cur = valueOf(ch, pose[key]);
          ch.touched = true;
          core.setParameterValueByIndex(ch.index, ch.cur, 1);
        }
        return api;
      },

      gaze(mode) {
        state.gaze = GAZES.indexOf(mode) >= 0 ? mode : 'camera';
        if (state.gaze !== 'away') state.look = null;
        return api;
      },

      lookAt(nx, ny) {
        state.look = { x: clamp(nx, -1, 1), y: clamp(ny, -1, 1) };
        return api;
      },

      clearLook() { state.look = null; return api; },

      setSpeaking(on) {
        state.speaking = !!on;
        if (!on) state.mouthPhase = 0;
        return api;
      },

      resize() { layout(); },

      /* 调试用：确认参数真的写进去了 */
      debug() {
        return {
          ready: state.ready,
          running: !!state.running,
          channels: Object.keys(channels).length,
          pose: Object.assign({}, state.pose),
          gesture: state.gesture ? state.gesture.name : '',
          time: Math.round(state.time * 10) / 10,
          fit: state.fit || null,
          place: state.place ? {
            x: Math.round(state.place.x || 0),
            y: Math.round(state.place.y || 0),
            height: Math.round(state.place.height || 0),
            clipBottom: state.place.clipBottom || 0
          } : null,
          writes: state.writes || 0
        };
      },

      destroy() {
        state.destroyed = true;
        clearTimeout(state.expTimer);
        api.detach();
        if (app) { try { app.destroy(true, { children: true }); } catch (e) { /* ignore */ } }
        app = null; model = null; core = null;
      }
    };

    return api;
  }

  global.Fish2D = {
    create: create,
    MOTIONS: MOTIONS,
    EXPRESSIONS: EXPRESSIONS,
    GAZES: GAZES,
    modelURL: MODEL_URL
  };
}(window));


