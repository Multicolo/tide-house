/* 潮汐小屋 · v4 页面模块
 * 聊天 / 日记 / 心情 / 戳一戳 / 上帝视角 / 房间缩放 / 屏幕共享 / 浮动鱼
 * 依赖 app.js 暴露的 S、API、renderAll、refresh、toast、$、$$、Call、endCall。
 */
(function () {
  'use strict';

  const NOTE_KEY = 'tidehouse.notify';
  const ICONS = {bed:'🛏',bath:'🛁',door:'🚪',sofa:'🛋',pan:'🍳',sun:'🌿',umbrella:'🏖',wave:'🌊',tree:'🌳',cup:'☕',book:'📚',shop:'🛍',film:'🎬',pier:'🎡',fish:'🐟',lantern:'🏮'};
  const EMOJIS = ['🐳', '💙', '🫧', '🐟', '🌊', '🍰', '☕', '🌸', '✨', '🥺', '😤', '😴', '🫶', '🎀'];
  const VIEW_KEY = 'tidehouse.view';

  const Studio = {
    view: 'monitor',
    chat: [],
    chatTotal: 0,
    chatUnread: 0,
    pokes: [],
    stickers: [],
    moods: null,
    diary: [],
    god: { focus: null },
    dragging: false,
    lastPokeId: '',
    screenStream: null,
    screenTimer: 0,
    notify: false,
    audioRec: null,
    audioChunks: [],
    audioStream: null,
    recording: false,
    ready: false,
  };
  window.Studio = Studio;

  const fmtTime = (ts) => {
    const d = ts ? new Date(Number(ts) * 1000) : new Date();
    const hh = String(d.getHours()).padStart(2, '0');
    const mm = String(d.getMinutes()).padStart(2, '0');
    return `${hh}:${mm}`;
  };
  const esc = (s) => String(s == null ? '' : s).replace(/[&<>"']/g, (c) => ({ '&': '&amp;', '<': '&lt;', '>': '&gt;', '"': '&quot;', "'": '&#39;' }[c]));
  const fileURL = (u) => (u && u.startsWith('/') ? API.url(u) : u || '');
  const isDnd = () => {
    const st = (S && S.settings) || {};
    if (!st.dnd_enabled) return false;
    const now = new Date();
    const cur = now.getHours() * 60 + now.getMinutes();
    const parse = (v) => {
      const m = String(v || '').match(/(\d{1,2}):(\d{2})/);
      return m ? Number(m[1]) * 60 + Number(m[2]) : null;
    };
    const a = parse(st.dnd_start || '23:00');
    const b = parse(st.dnd_end || '08:00');
    if (a == null || b == null) return false;
    const inTime = a <= b ? cur >= a && cur < b : cur >= a || cur < b;
    if (!inTime) return false;
    const apps = String(st.dnd_apps || '').toLowerCase().split(/[,\s]+/).filter(Boolean);
    if (apps.length && Studio.fgApp && apps.some(a => Studio.fgApp === a || Studio.fgApp.startsWith(a))) return true;
    return true;
  };

  function loadForeground() {
    if (location.port !== '8710') return;
    fetch('/local/foreground', { cache: 'no-store' }).then(r => r.json())
      .then(d => { Studio.fgApp = String(d.app || '').toLowerCase(); })
      .catch(() => {});
  }

  /* ---------------- 通知 ---------------- */
  function loadNotify() {
    try { Studio.notify = localStorage.getItem(NOTE_KEY) === '1'; } catch (_) { Studio.notify = false; }
    if (Studio.notify && 'Notification' in window && Notification.permission === 'default') {
      Notification.requestPermission().catch(() => {});
    }
  }
  function notify(title, body) {
    if (!Studio.notify || isDnd()) return;
    try {
      if (window.TideHouseNative && window.TideHouseNative.notify) {
        window.TideHouseNative.notify(title, body);
      }
      if ('Notification' in window && Notification.permission === 'granted') {
        const n = new Notification(title, { body, icon: 'icon.png', tag: 'tidehouse' });
        n.onclick = () => { window.focus(); setView('chat'); };
      }
    } catch (_) { /* 浏览器不支持就算了 */ }
  }

  /* ---------------- 页面切换 ---------------- */
  function setView(name) {
    Studio.view = name;
    try { localStorage.setItem(VIEW_KEY, name); } catch (_) {}
    $$('#viewTabs button').forEach((b) => b.classList.toggle('active', b.dataset.view === name));
    const wall = $('.wall');
    if (wall) wall.hidden = name !== 'monitor';
    const statusbar = $('.statusbar');
    if (statusbar) statusbar.hidden = name !== 'monitor';
    ['chat', 'diary', 'mood'].forEach((v) => {
      const page = document.getElementById(v + 'Page');
      if (page) page.hidden = v !== name;
    });
    if (name === 'chat') { loadChat(true).then(() => markChatRead()); }
    if (name === 'diary') loadDiary();
    if (name === 'mood') loadMoods();
  }

  /* ---------------- 戳一戳 ---------------- */
  function renderPokes() {
    const banner = $('#pokeBanner');
    if (!banner) return;
    const unread = (Studio.pokes || []).filter((p) => p && !p.read);
    if (!unread.length) { banner.hidden = true; return; }
    const p = unread[0];
    banner.hidden = false;
    $('#pokeText').textContent = p.text || '她戳了戳你';
    $('#pokeMeta').textContent = `心情：${p.emotion || '平静'} · ${fmtTime(p.at)}`;
    if (p.id && p.id !== Studio.lastPokeId) {
      Studio.lastPokeId = p.id;
      notify('花影落闲庭戳了戳你', `${p.text || '她戳了戳你'}（心情：${p.emotion || '平静'}）`);
    }
  }

  async function markPokesRead() {
    try { await API.post('/house/pokes/read', {}); } catch (_) {}
    Studio.pokes.forEach((p) => { p.read = true; });
    renderPokes();
  }

  /* ---------------- 聊天 ---------------- */
  async function loadChat(force) {
    try {
      const since = force ? 0 : Studio.chat.length;
      const data = await API.get('/house/chat', { since });
      const items = (data && data.items) || [];
      if (force) Studio.chat = items;
      else if (items.length) Studio.chat = Studio.chat.concat(items);
      Studio.chatTotal = Number((data && data.total) || Studio.chat.length);
      Studio.chatUnread = Number((data && data.unread) || 0);
      if (data && data.pokes) Studio.pokes = data.pokes;
      renderChat();
      renderChatDot();
      renderPokes();
    } catch (err) {
      const line = $('#chatStateLine');
      if (line) line.textContent = '聊天没连上：' + (err.message || err);
    }
  }

  function renderChatDot() {
    const dot = $('#chatDot');
    if (!dot) return;
    const unread = Math.max(0, Studio.chatTotal - (Number((S.state && S.state.chat_read) || 0)));
    dot.hidden = unread <= 0;
    dot.textContent = unread > 9 ? '9+' : String(unread || '');
  }

  function chatItemHTML(it) {
    const mine = it.role === 'user';
    const kind = it.kind || 'text';
    let body = '';
    if (kind === 'image') body = `<a href="${fileURL(it.url)}" target="_blank" rel="noopener"><img src="${fileURL(it.url)}" alt="图片" loading="lazy" /></a>`;
    else if (kind === 'sticker') body = `<img class="sticker" src="${fileURL(it.url)}" alt="表情包" loading="lazy" />`;
    else if (kind === 'audio') body = `<audio controls preload="none" src="${fileURL(it.url)}"></audio>`;
    else if (kind === 'video') body = `<video controls preload="metadata" src="${fileURL(it.url)}"></video>`;
    else body = `<p>${esc(it.text).replace(/\n/g, '<br>')}</p>`;
    return `<div class="chat-row ${mine ? 'mine' : 'hers'}" data-id="${esc(it.id)}">
      <div class="chat-bubble">${body}<time>${fmtTime(it.at)}</time></div>
    </div>`;
  }

  function renderChat() {
    const box = $('#chatStream');
    if (!box) return;
    const atBottom = box.scrollHeight - box.scrollTop - box.clientHeight < 90;
    box.innerHTML = Studio.chat.length
      ? Studio.chat.map(chatItemHTML).join('')
      : '<div class="chat-empty">还没有聊天。说点什么，她会回你的。</div>';
    if (atBottom) box.scrollTop = box.scrollHeight;
    const st = S.state || {};
    const line = $('#chatStateLine');
    if (line) line.textContent = `${st.emotion || '平静'} · ${st.place_name || st.room_name || ''} · 寂寞 ${Math.round(Number(st.loneliness || 0))}`;
  }

  async function sendChat(payload) {
    const data = await API.post('/house/chat/send', payload);
    if (data && data.state) updateCallState && updateCallState(data.state);
    await loadChat(true);
    return data;
  }

  async function sendText() {
    const input = $('#chatInput');
    const text = (input.value || '').trim();
    if (!text) return;
    input.value = '';
    input.style.height = '';
    renderChat();
    try {
      const data = await sendChat({ text, kind: 'text' });
      if (data && data.reply) {
        if (S.settings && S.settings.chat_tts) speakChat(data.reply);
      }
    } catch (err) {
      toast('没发出去：' + (err.message || err), true);
    }
  }

  function speakChat(text) {
    try {
      const u = new SpeechSynthesisUtterance(text);
      u.lang = 'zh-CN';
      u.pitch = Number((S.settings && S.settings.voice_pitch) || 1.3);
      u.rate = Number((S.settings && S.settings.voice_rate) || 1.05);
      speechSynthesis.cancel();
      speechSynthesis.speak(u);
    } catch (_) {}
  }

  async function uploadChat(file, kind) {
    if (!file) return;
    try {
      const data = await API.upload('/house/chat/upload', file, { kind: kind || 'image' });
      const url = (data && data.url) || '';
      await sendChat({ text: '', kind: kind || 'image', url, name: (data && data.name) || '' });
    } catch (err) {
      toast('上传失败：' + (err.message || err), true);
    }
  }

  async function loadStickers() {
    try {
      const data = await API.get('/house/chat/stickers');
      Studio.stickers = (data && data.items) || [];
    } catch (_) { Studio.stickers = []; }
    renderStickers();
  }

  function renderStickers() {
    const grid = $('#stickerGrid');
    if (!grid) return;
    grid.innerHTML = Studio.stickers.length
      ? Studio.stickers.map((s) => `<button class="sticker-cell" data-name="${esc(s.name)}"><img src="${fileURL(s.url)}" alt="表情" loading="lazy" /></button>`).join('')
      : '<div class="sticker-empty">还没有表情包，点下面上传一张。</div>';
  }

  /* ---------------- 日记 ---------------- */
  async function loadDiary() {
    try {
      const data = await API.get('/house/diary');
      Studio.diary = (data && data.items) || [];
      renderDiary();
    } catch (err) {
      const box = $('#diaryList');
      if (box) box.innerHTML = `<div class="chat-empty">日记没读出来：${esc(err.message || err)}</div>`;
    }
  }

  function renderDiary() {
    const box = $('#diaryList');
    if (!box) return;
    if (!Studio.diary.length) {
      box.innerHTML = '<div class="chat-empty">日记本还是空的。晚上 22 点后她会自己写，也可以点右上角催她。</div>';
      return;
    }
    box.innerHTML = Studio.diary.map((d) => `<article class="diary-card">
      <div class="diary-date"><b>${esc(d.date || '')}</b><span>${esc(d.mood || '')}${d.score ? ' · 心情 ' + esc(d.score) : ''}</span></div>
      <p>${esc(d.text || '').replace(/\n/g, '<br>')}</p>
    </article>`).join('');
  }

  async function diaryNow() {
    const btn = $('#btnDiaryNow');
    if (btn) { btn.disabled = true; btn.textContent = '她正在写…'; }
    try {
      await API.post('/house/diary/generate', {});
      await loadDiary();
      toast('今天的日记写好了');
    } catch (err) {
      toast('没写成：' + (err.message || err), true);
    } finally {
      if (btn) { btn.disabled = false; btn.textContent = '让她现在写'; }
    }
  }

  /* ---------------- 心情 ---------------- */
  async function loadMoods() {
    try {
      const data = await API.get('/house/emotions');
      Studio.moods = data;
      renderMoods();
    } catch (err) {
      const box = $('#wordGroups');
      if (box) box.innerHTML = `<span class="hint">心情词库没读到：${esc(err.message || err)}</span>`;
    }
  }

  function renderMoods() {
    const st = S.state || {};
    const mood = Number(st.mood || 0);
    const lonely = Number(st.loneliness || 0);
    if ($('#moodNow')) $('#moodNow').textContent = st.emotion || '平静';
    if ($('#moodOrb')) {
      $('#moodOrb').textContent = mood >= 72 ? '😊' : mood >= 50 ? '🙂' : mood >= 32 ? '😔' : '🥺';
      $('#moodOrb').dataset.low = mood < 34 ? '1' : '0';
    }
    if ($('#moodScore')) $('#moodScore').textContent = String(Math.round(mood));
    if ($('#lonelyScore')) $('#lonelyScore').textContent = String(Math.round(lonely));
    const bar = $('#moodBar');
    if (bar) bar.style.width = Math.max(0, Math.min(100, mood)) + '%';
    const lbar = $('#lonelyBar');
    if (lbar) lbar.style.width = Math.max(0, Math.min(100, lonely)) + '%';

    const evBox = $('#eventList');
    if (evBox) {
      const events = (st.events || []).slice(-8).reverse();
      evBox.innerHTML = events.length
        ? events.map((e) => `<div class="event-row ${e.delta >= 0 ? 'good' : 'bad'}"><span>${esc(e.text)}</span><b>${e.delta > 0 ? '+' : ''}${esc(e.delta)}</b><time>${fmtTime(e.at)}</time></div>`).join('')
        : '<div class="chat-empty">今天还没遇到什么事。她出门或做事的时候，会遇到好事和烦心事。</div>';
    }
    const groups = (Studio.moods && Studio.moods.groups) || [];
    const wg = $('#wordGroups');
    if (wg && groups.length) {
      wg.innerHTML = groups.map((g) => `<div class="word-group"><b>${esc(g.name)} ${esc(g.sign)}</b><p>${esc((g.words || []).join('、'))}</p></div>`).join('');
    }
  }

  /* ---------------- 大平层：俯视平面 + 第一人称 ---------------- */

  const FP_ROOMS = { bedroom: 1, bathroom: 1, kitchen: 1, entry: 1, living: 1, balcony: 1 };

  function godData() {
    return { rooms: S.rooms || [], places: S.places || [], state: S.state || null };
  }

  function fpReady() {
    return !!(window.HouseFP && HouseFP.active);
  }

  function fpRoom(id) {
    return !!(window.HouseFP && FP_ROOMS[id]);
  }

  function buildGod() {
    if (!window.HouseGod) return;
    HouseGod.mount(godData());
    HouseGod.setData(godData());
    HouseGod.onPick = (id) => {
      Studio.god.focus = id || null;
      renderGodBar();
    };
    HouseGod.onEnter = (id) => {
      Studio.god.focus = id;
      renderGodBar();
    };
    HouseGod.onExit = () => {
      Studio.god.focus = null;
      renderGodBar();
    };
    if (window.HouseFP) {
      HouseFP.mount(godData());
      HouseFP.setData(godData());
      HouseFP.onChange = (kind) => {
        // 进第一人称才挂 Live2D；离开/切俯视就摘掉，通话时由 app.js 接管同一个实例
        if (typeof Fish !== 'undefined') {
          if (kind === 'enter') Fish.mountFp();
          else if (kind === 'exit') Fish.detachFp();
        }
        syncFpChrome();
        renderGodBar();
      };
      // 每帧把她的屏幕投影交给 Live2D 摆放
      HouseFP.onFrame = (info) => { if (typeof Fish !== 'undefined') Fish.placeFp(info); };
    }
    renderGodBar();
    syncFpChrome();
  }

  function roomMeta(id) {
    if (window.HouseGod && HouseGod.roomInfo) {
      const m = HouseGod.roomInfo(id);
      if (m) return m;
    }
    const r = roomById(id) || {};
    return { id, name: r.name || id, icon: '🏠', area: r.area || '', outdoor: !!r.outside };
  }

  function fpActText() {
    const st = S.state || {};
    if (st.outside) return `她出门了 · ${st.place_name || ''}，屋里这会儿就你自己`;
    if (st.room !== HouseFP.room) return `她这会儿在${st.room_name || '别处'}，不在这间`;
    if (HouseFP.her === 'hidden') return '她在这间，这个角度看不着 · 换个点';
    return st.activity || '她就在这儿';
  }

  function syncFpChrome() {
    const on = fpReady();
    const gv = $('#godView');
    if (gv) gv.classList.toggle('fp-mode', on);
    const gc = $('#godCanvas');
    if (gc) gc.hidden = on;
    const fc = $('#fpCanvas');
    if (fc) {
      fc.hidden = !on;
      if (on) HouseFP.resize();
    }
    const pts = $('#fpPoints');
    if (pts) {
      pts.hidden = !on;
      pts.textContent = '';
      if (on) {
        HouseFP.points().forEach((p, i) => {
          const b = document.createElement('button');
          b.type = 'button';
          b.className = 'fp-point' + (i === HouseFP.point ? ' on' : '');
          b.textContent = p.label;
          b.addEventListener('click', (e) => { e.stopPropagation(); HouseFP.pointAt(i); });
          pts.appendChild(b);
        });
      }
    }
    const drs = $('#fpDoors');
    if (drs) {
      drs.hidden = !on;
      drs.textContent = '';
      if (on) {
        HouseFP.doors().forEach((d) => {
          const b = document.createElement('button');
          b.type = 'button';
          b.className = 'fp-door' + (d.exit ? ' exit' : '');
          b.textContent = d.label;
          b.addEventListener('click', (e) => {
            e.stopPropagation();
            if (d.exit) godReset();
            else HouseFP.doorTo(d.to);
          });
          drs.appendChild(b);
        });
      }
    }
  }

  /* 中栏下方那张条：全屋 / peek / 俯视独占 / 第一人称 */
  function renderGodBar() {
    const bar = $('#godBar');
    if (!bar) return;
    const st = S.state || {};
    const on = fpReady();
    const inRoom = !!(window.HouseGod && HouseGod.mode === 'room' && HouseGod.focusId);
    const gv = $('#godView');
    if (gv) {
      gv.classList.toggle('room-mode', inRoom || on);
      gv.classList.toggle('fp-mode', on);
    }
    const id = on ? HouseFP.room : (inRoom ? HouseGod.focusId : Studio.god.focus);
    const enter = $('#gbEnter');
    const back = $('#gbBack');
    const top = $('#gbTopDown');
    const fp = $('#gbFP');
    if (!id) {
      $('#gbIcon').textContent = '🏠';
      $('#gbName').textContent = '整间大平层';
      $('#gbMeta').textContent = '12 × 8 米 · 6 个室内 + 2 个户外';
      $('#gbAct').textContent = st.outside
        ? `她出门了 · ${st.place_name || ''}，点屋子也能进去看看`
        : `她现在在${st.room_name || '屋里'} · ${st.activity || '正在读取小屋信号…'}`;
      if (enter) enter.hidden = true;
      if (back) back.hidden = true;
      if (top) top.hidden = true;
      if (fp) fp.hidden = true;
      return;
    }
    const meta = roomMeta(id);
    const info = roomById(id);
    const here = st.room === id;
    $('#gbIcon').textContent = meta.icon || '🏠';
    $('#gbName').textContent = info.name || meta.name;
    if (on) {
      const f = HouseFP.info();
      $('#gbMeta').textContent = `${f.area} · 第一人称 · ${f.pointLabel}（${f.point + 1}/${f.total}）`;
      $('#gbAct').textContent = fpActText();
      if (enter) enter.hidden = true;
      if (top) top.hidden = false;
      if (fp) fp.hidden = true;
      if (back) { back.hidden = false; back.textContent = '← 回到全屋'; }
    } else if (inRoom) {
      $('#gbMeta').textContent = `${meta.area || ''} · 俯视独占`;
      $('#gbAct').textContent = `${here ? (st.activity || '就在这里') : '她这会儿不在这儿'} · 点空白处或按 Esc 回全屋`;
      if (enter) enter.hidden = true;
      if (top) top.hidden = true;
      if (fp) fp.hidden = !fpRoom(id);
      if (back) { back.hidden = false; back.textContent = '← 回到全屋'; }
    } else {
      $('#gbMeta').textContent = `${meta.area || ''} · ${here ? '她在这儿' : '这会儿没人'}`;
      $('#gbAct').textContent = here ? (st.activity || '就在这里') : '她这会儿不在这儿';
      if (enter) { enter.hidden = false; enter.textContent = fpRoom(id) ? '进这间看看' : '俯视进去'; }
      if (top) top.hidden = true;
      if (fp) fp.hidden = true;
      if (back) { back.hidden = false; back.textContent = '回到全屋'; }
    }
  }

  function focusGod(id) {
    if (!window.HouseGod) return;
    if (!roomById(id) && !HouseGod.roomInfo(id)) return;
    Studio.god.focus = id;
    HouseGod.focus(id);
    renderGodBar();
  }

  function enterGodRoom(id) {
    if (!id) return;
    Studio.god.focus = id;
    if (fpRoom(id) && window.HouseFP) {
      if (window.HouseGod) HouseGod.show(false);
      HouseFP.mount(godData());
      HouseFP.setVisible(true);
      HouseFP.enter(id, 0);
      syncFpChrome();
      renderGodBar();
      return;
    }
    // 沙滩 / 浅海：人不在室内，仍用俯视独占
    if (!window.HouseGod || !HouseGod.roomInfo(id)) return;
    if (window.HouseFP) HouseFP.exit();
    HouseGod.show(true);
    HouseGod.enter(id);
    syncFpChrome();
    renderGodBar();
  }

  function enterTopDown(id) {
    if (!window.HouseGod || !id) return;
    Studio.god.focus = id;
    if (window.HouseFP) HouseFP.exit();
    HouseGod.show(true);
    HouseGod.enter(id);
    syncFpChrome();
    renderGodBar();
  }

  function godReset() {
    Studio.god.focus = null;
    if (window.HouseFP) HouseFP.exit();
    if (window.HouseGod) {
      HouseGod.show(true);
      HouseGod.goHome();
    }
    syncFpChrome();
    renderGodBar();
  }

  function initGod() {
    const box = $("#godView");
    if (!box || box.dataset.bound) return;
    box.dataset.bound = "1";
    const on = (id, fn) => { const el = $("#" + id); if (el) el.addEventListener("click", fn); };
    on("gbEnter", () => { if (Studio.god.focus) enterGodRoom(Studio.god.focus); });
    on("gbTopDown", () => { if (fpReady()) enterTopDown(HouseFP.room); });
    on("gbFP", () => { if (Studio.god.focus) enterGodRoom(Studio.god.focus); });
    on("gbBack", () => { godReset(); });
    document.addEventListener('keydown', (e) => {
      if (e.key !== 'Escape') return;
      const layer = $('#callLayer');
      if (layer && !layer.hidden) return;
      if (fpReady()) { e.preventDefault(); godReset(); }
    });
  }

  function toggleGod(force) {
    const box = $("#godView");
    if (!box) return;
    const show = force === undefined ? box.hidden : !!force;
    box.hidden = !show;
    if (show) {
      if (fpReady()) {
        if (window.HouseGod) HouseGod.show(false);
        HouseFP.setVisible(true);
        if (Fish.inst && Fish.host === 'fp' && Fish.fpVisible) Fish.inst.resume();
      } else if (window.HouseGod) {
        HouseGod.show(true);
        HouseGod.resize();
      }
      buildGod();
      syncFpChrome();
    } else {
      if (window.HouseGod) HouseGod.show(false);
      if (window.HouseFP) HouseFP.setVisible(false);
      // 面板收起来就停渲染，模型留着（再打开时直接接着用）
      if (Fish.inst && Fish.host === 'fp') Fish.inst.pause();
    }
  }

/* ---------------- 左上角：时段 + 她此刻 ---------------- */
function clockNow() {
  const q = new URLSearchParams(location.search).get('t');
  if (q && /^\d{1,2}:\d{2}$/.test(q)) return q;
  if (S.state && S.state.clock) return S.state.clock;
  const d = new Date();
  return String(d.getHours()).padStart(2, '0') + ':' + String(d.getMinutes()).padStart(2, '0');
}

function updateDayCard() {
  const clock = clockNow();
  const ph = window.HousePhase ? HousePhase.of(clock) : { label: '', minutes: 0, key: 'day' };
  const st = S.state || {};
  if ($('#tcClock')) $('#tcClock').textContent = clock;
  if ($('#tcPhase')) { $('#tcPhase').textContent = ph.label || ''; $('#tcPhase').dataset.phase = ph.key || 'day'; }
  if ($('#tcCursor')) $('#tcCursor').style.left = ((ph.minutes || 0) / 1440 * 100).toFixed(2) + '%';
  if ($('#tcWhere')) $('#tcWhere').textContent = st.outside ? (st.place_name || '外面') : (st.room_name || '屋里');
  if ($('#tcAct')) $('#tcAct').textContent = st.activity || '正在读取小屋信号…';
  const mood = Math.max(0, Math.min(100, Number(st.mood) || 0));
  const energy = Math.max(0, Math.min(100, Number(st.energy) || 0));
  if ($('#tcMood')) $('#tcMood').style.width = mood + '%';
  if ($('#tcEnergy')) $('#tcEnergy').style.width = energy + '%';
  if ($('#tcMoodV')) $('#tcMoodV').textContent = Math.round(mood);
  if ($('#tcEnergyV')) $('#tcEnergyV').textContent = Math.round(energy);
  // 她自己的小事 / 想知道的事：只在非空时出现，没有就整块隐藏（不硬凑）
  const project = String(st.project || '').trim();
  const question = String(st.question || '').trim();
  const selfBox = $('#tcSelf');
  if (selfBox) selfBox.hidden = !(project || question);
  if ($('#tcProjectRow')) {
    $('#tcProjectRow').hidden = !project;
    $('#tcProject').textContent = project;
  }
  if ($('#tcQuestionRow')) {
    $('#tcQuestionRow').hidden = !question;
    $('#tcQuestion').textContent = question;
  }
  const chip = $('#phaseChip');
  if (chip) chip.dataset.phase = ph.key || 'day';
  if ($('#phaseChipText')) $('#phaseChipText').textContent = `${ph.label || ''} · ${clock}`;
  if (window.HouseGod) HouseGod.setClock(clock);
  if (window.HouseFP) HouseFP.setClock(clock);
}

/* ---------------- 屏幕共享 ---------------- */
  async function toggleScreen() {
    const btn = $('#btnScreen');
    if (Studio.screenStream) { stopScreen(); return; }
    if (!navigator.mediaDevices || !navigator.mediaDevices.getDisplayMedia) {
      toast('这个环境不支持共享屏幕（要 HTTPS 或客户端）', true);
      return;
    }
    try {
      const stream = await navigator.mediaDevices.getDisplayMedia({ video: { frameRate: 4 }, audio: false });
      Studio.screenStream = stream;
      const video = $('#screenVideo');
      if (video) { video.srcObject = stream; video.hidden = false; video.play().catch(() => {}); }
      if (btn) btn.classList.add('on');
      stream.getVideoTracks()[0].addEventListener('ended', stopScreen);
      startScreenFrames();
      toast('屏幕共享开了，她能看见了');
    } catch (err) {
      toast('没有共享：' + (err.message || err), true);
    }
  }
  function stopScreen() {
    clearInterval(Studio.screenTimer);
    Studio.screenTimer = 0;
    if (Studio.screenStream) {
      Studio.screenStream.getTracks().forEach((t) => t.stop());
      Studio.screenStream = null;
    }
    const video = $('#screenVideo');
    if (video) { video.hidden = true; video.srcObject = null; }
    const btn = $('#btnScreen');
    if (btn) btn.classList.remove('on');
  }
  function startScreenFrames() {
    const video = $('#screenVideo');
    const canvas = document.createElement('canvas');
    const ctx = canvas.getContext('2d');
    Studio.screenTimer = setInterval(async () => {
      if (!Studio.screenStream || !video || video.readyState < 2) return;
      const w = 960;
      const h = Math.max(1, Math.round((video.videoHeight / Math.max(1, video.videoWidth)) * w));
      canvas.width = w; canvas.height = h;
      ctx.drawImage(video, 0, 0, w, h);
      const b64 = canvas.toDataURL('image/jpeg', 0.62).split(',')[1];
      if (!b64 || b64.length > 3.6 * 1024 * 1024) return;
      try { await API.post('/house/call/screen', { client: Call && Call.client, image: b64 }); } catch (_) {}
    }, 4200);
  }

  /* ---------------- 浮动鱼 ---------------- */
  function toggleFloat(force) {
    const box = $('#fishFloat');
    if (!box) return;
    const show = force === undefined ? box.hidden : !!force;
    box.hidden = !show;
    if (show) renderFloatFish();
  }
  function renderFloatFish() {
    const img = $('#floatFish');
    if (!img) return;
    img.src = (window.imgURL && imgURL('form', S.state && S.state.form, 'front')) || '';
  }

  /* ---------------- 语音输入 ---------------- */
  async function toggleRecord() {
    const btn = $('#btnChatVoice');
    if (Studio.recording) {
      if (Studio.audioRec && Studio.audioRec.state !== 'inactive') Studio.audioRec.stop();
      Studio.recording = false;
      if (btn) btn.classList.remove('rec');
      return;
    }
    if (!navigator.mediaDevices || !navigator.mediaDevices.getUserMedia) {
      toast('这个环境录不了音（要 HTTPS 或客户端）', true);
      return;
    }
    try {
      const stream = await navigator.mediaDevices.getUserMedia({ audio: true });
      Studio.audioStream = stream;
      const rec = new MediaRecorder(stream);
      Studio.audioRec = rec;
      Studio.audioChunks = [];
      rec.ondataavailable = (e) => { if (e.data && e.data.size) Studio.audioChunks.push(e.data); };
      rec.onstop = async () => {
        stream.getTracks().forEach((t) => t.stop());
        const blob = new Blob(Studio.audioChunks, { type: rec.mimeType || 'audio/webm' });
        Studio.audioChunks = [];
        if (blob.size < 600) return;
        const file = new File([blob], 'voice.webm', { type: blob.type });
        try {
          const data = await API.upload('/house/chat/upload', file, { kind: 'audio' });
          await sendChat({ text: '', kind: 'audio', url: data.url, name: data.name });
        } catch (err) { toast('语音没发出去：' + (err.message || err), true); }
      };
      rec.start();
      Studio.recording = true;
      if (btn) btn.classList.add('rec');
      toast('正在录音，再点一下结束');
    } catch (err) {
      toast('没有麦克风权限：' + (err.message || err), true);
    }
  }

  /* ---------------- 初始化 ---------------- */
  function bind() {
    $$('#viewTabs button').forEach((b) => b.addEventListener('click', () => setView(b.dataset.view)));

    const read = $('#btnPokeRead');
    if (read) read.addEventListener('click', markPokesRead);
    const close = $('#btnPokeClose');
    if (close) close.addEventListener('click', () => { $('#pokeBanner').hidden = true; });

    const send = $('#btnChatSend');
    if (send) send.addEventListener('click', sendText);
    const input = $('#chatInput');
    if (input) {
      input.addEventListener('keydown', (e) => {
        if (e.key === 'Enter' && !e.shiftKey) { e.preventDefault(); sendText(); }
      });
      input.addEventListener('input', () => {
        input.style.height = 'auto';
        input.style.height = Math.min(140, input.scrollHeight) + 'px';
      });
    }
    const file = $('#chatFile');
    if (file) file.addEventListener('change', async () => {
      const f = file.files && file.files[0];
      if (!f) return;
      const kind = (f.type || '').startsWith('video') ? 'video' : 'image';
      file.value = '';
      await uploadChat(f, kind);
    });
    const voice = $('#btnChatVoice');
    if (voice) voice.addEventListener('click', toggleRecord);
    const stickerBtn = $('#btnUploadSticker');
    const stickerUp = $('#stickerFile');
    if (stickerBtn && stickerUp) stickerBtn.addEventListener('click', () => stickerUp.click());
    if (stickerUp) stickerUp.addEventListener('change', async () => {
      const f = stickerUp.files && stickerUp.files[0];
      stickerUp.value = '';
      if (!f) return;
      try {
        await API.upload('/house/chat/sticker', f);
        await loadStickers();
        toast('表情包收好了');
      } catch (err) { toast('上传失败：' + (err.message || err), true); }
    });
    const imgBtn = $('#btnChatImage');
    if (imgBtn && file) imgBtn.addEventListener('click', () => file.click());
    const vidBtn = $('#btnChatVideo');
    if (vidBtn && file) vidBtn.addEventListener('click', () => file.click());
    const emojiBtn = $('#btnEmoji');
    const emojiRowEl = $('#emojiRow');
    if (emojiBtn && emojiRowEl) emojiBtn.addEventListener('click', () => { emojiRowEl.hidden = !emojiRowEl.hidden; });
    const quick = $('.quick-row');
    if (quick) quick.addEventListener('click', (e) => {
      const b = e.target.closest('[data-quick]');
      if (!b || !input) return;
      input.value = b.dataset.quick;
      sendText();
    });
    const emojiRow = $('#emojiRow');
    if (emojiRow) {
      emojiRow.innerHTML = EMOJIS.map((e) => `<button type="button" class="emoji">${e}</button>`).join('');
      emojiRow.addEventListener('click', (e) => {
        const b = e.target.closest('.emoji');
        if (!b || !input) return;
        input.value += b.textContent;
        input.focus();
      });
    }
    const grid = $('#stickerGrid');
    if (grid) grid.addEventListener('click', async (e) => {
      const cell = e.target.closest('.sticker-cell');
      if (!cell) return;
      const name = cell.dataset.name;
      try { await sendChat({ text: '', kind: 'sticker', url: `/house/chat/sticker/${name}`, name }); }
      catch (err) { toast('表情没发出去：' + (err.message || err), true); }
    });
    const diaryBtn = $('#btnDiaryNow');
    if (diaryBtn) diaryBtn.addEventListener('click', diaryNow);

    const screen = $('#btnScreen');
    if (screen) screen.addEventListener('click', toggleScreen);
    const floatBtn = $('#btnFloat');
    if (floatBtn) floatBtn.addEventListener('click', () => toggleFloat());
    const floatClose = $('#btnFloatClose');
    if (floatClose) floatClose.addEventListener('click', () => toggleFloat(false));
    dragFloat();

    const notifyBtn = $('#btnNotify');
    if (notifyBtn) notifyBtn.addEventListener('click', async () => {
      Studio.notify = !Studio.notify;
      try { localStorage.setItem(NOTE_KEY, Studio.notify ? '1' : '0'); } catch (_) {}
      notifyBtn.setAttribute('aria-pressed', String(Studio.notify));
      if (Studio.notify && 'Notification' in window && Notification.permission === 'default') {
        await Notification.requestPermission();
      }
      toast(Studio.notify ? '戳一戳会弹强提醒' : '强提醒关了');
    });
    if (notifyBtn) notifyBtn.setAttribute('aria-pressed', String(Studio.notify));
  }

  function dragFloat() {
    const box = $('#fishFloat');
    if (!box) return;
    let drag = null;
    box.addEventListener('pointerdown', (e) => {
      if (e.target.closest('button')) return;
      const r = box.getBoundingClientRect();
      drag = { x: e.clientX, y: e.clientY, left: r.left, top: r.top };
      box.setPointerCapture(e.pointerId);
    });
    box.addEventListener('pointermove', (e) => {
      if (!drag) return;
      box.style.left = Math.max(4, Math.min(window.innerWidth - 120, drag.left + e.clientX - drag.x)) + 'px';
      box.style.top = Math.max(4, Math.min(window.innerHeight - 120, drag.top + e.clientY - drag.y)) + 'px';
      box.style.right = 'auto';
      box.style.bottom = 'auto';
    });
    box.addEventListener('pointerup', () => { drag = null; });
  }


  /* ---------------- 通话：视线跟随 + 摇晃 ---------------- */
  function shakeBg(strength) {
    const layer = $("#callLayer");
    if (!layer) return;
    layer.style.setProperty("--shake", String(Math.min(14, 6 + strength)));
    layer.classList.remove("shaking");
    void layer.offsetWidth;
    layer.classList.add("shaking");
    clearTimeout(shakeBg._t);
    shakeBg._t = setTimeout(() => layer.classList.remove("shaking"), 620);
  }

  function initCallExtras() {
    const layer = $("#callLayer");
    if (!layer || layer.dataset.extras) return;
    layer.dataset.extras = "1";
    layer.addEventListener("pointermove", (e) => {
      const st = (S && S.settings) || {};
      if (st.call_mouse_follow === false) return;
      const r = layer.getBoundingClientRect();
      const dx = (e.clientX - r.left) / r.width - 0.5;
      const dy = (e.clientY - r.top) / r.height - 0.5;
      const fish = $("#callFishWrap");
      const bg = $("#callBg");
      if (fish) {
        fish.style.setProperty("--gaze-x", (dx * 18).toFixed(1) + "px");
        fish.style.setProperty("--gaze-y", (dy * 10).toFixed(1) + "px");
        fish.style.transform = `translate(${dx * 10}px, ${dy * 4}px)`;
      }
      if (bg && !layer.classList.contains("cam-off")) {
        bg.style.transform = `translate(${(-dx * 8).toFixed(1)}px, ${(-dy * 5).toFixed(1)}px) scale(1.03)`;
      }
    });

    // 手机摇晃
    let lastShake = 0;
    const motion = (ev) => {
      const a = ev.accelerationIncludingGravity || ev.acceleration;
      if (!a) return;
      const power = Math.abs(a.x || 0) + Math.abs(a.y || 0) + Math.abs(a.z || 0);
      const now = Date.now();
      if (power > 34 && now - lastShake > 900) {
        lastShake = now;
        shakeBg(Math.min(10, power / 8));
      }
    };
    if (window.DeviceMotionEvent) {
      try {
        if (typeof DeviceMotionEvent.requestPermission === "function") {
          DeviceMotionEvent.requestPermission().then((r) => {
            if (r === "granted") window.addEventListener("devicemotion", motion);
          }).catch(() => {});
        } else {
          window.addEventListener("devicemotion", motion);
        }
      } catch (_) {}
    }
    // 电脑：拿用户摄像头画面做运动检测
    const video = $("#selfVideo");
    if (video) {
      const cv = document.createElement("canvas");
      cv.width = 48; cv.height = 27;
      const ctx = cv.getContext("2d", { willReadFrequently: true });
      let prev = null;
      setInterval(() => {
        if (!Call.active || !video.srcObject || video.readyState < 2) { prev = null; return; }
        try {
          ctx.drawImage(video, 0, 0, 48, 27);
          const data = ctx.getImageData(0, 0, 48, 27).data;
          let diff = 0;
          if (prev) {
            for (let i = 0; i < data.length; i += 16) diff += Math.abs(data[i] - prev[i]);
            diff = diff / (data.length / 16);
            if (diff > 18) shakeBg(Math.min(10, diff / 6));
          }
          prev = data;
        } catch (_) { prev = null; }
      }, 220);
    }
  }

  function bootStudio() {
    loadNotify();
  loadForeground();
    bind();
    try { Studio.view = localStorage.getItem(VIEW_KEY) || 'monitor'; } catch (_) {}
    const want = new URLSearchParams(location.search).get('view');
    if (want && ['monitor', 'chat', 'diary', 'mood'].includes(want)) Studio.view = want;
    if (Studio.view !== 'monitor') setView(Studio.view);
    initGod();
    buildGod();
    updateDayCard();
    const rm = (location.search.match(/[?&]room=([a-z_]+)/) || [])[1];
    if (rm) {
      let tries = 0;
      const timer = setInterval(() => {
        tries += 1;
        if (window.HouseGod && HouseGod.roomInfo(rm)) {
          clearInterval(timer);
          enterTopDown(rm);
        } else if (tries > 40) clearInterval(timer);
      }, 250);
    }
    const fpQ = new URLSearchParams(location.search);
    const fpId = fpQ.get('fp');
    if (fpId && fpRoom(fpId)) {
      let tries = 0;
      const timer = setInterval(() => {
        tries += 1;
        if (window.HouseFP && window.HouseFP.mounted) {
          clearInterval(timer);
          enterGodRoom(fpId);
          const p = Number(fpQ.get('point') || 0);
          if (p > 0) setTimeout(() => { if (fpReady()) HouseFP.pointAt(p); }, 360);
        } else if (tries > 40) clearInterval(timer);
      }, 250);
    }
    initCallExtras();
    loadChat(true).then(() => { if (Studio.view === 'chat') markChatRead(); });
    loadStickers();
    setInterval(async () => {
      if (document.hidden) return;
      const page = Studio.view;
      if (page === 'chat') await loadChat(false);
      else {
        try {
          const d = await API.get('/house/chat', { since: Studio.chatTotal });
          if (d && d.items && d.items.length) await loadChat(false);
          if (d && d.pokes) { Studio.pokes = d.pokes; renderPokes(); }
          if (d && d.total != null) { Studio.chatTotal = d.total; Studio.chatUnread = d.unread || 0; renderChatDot(); }
        } catch (_) {}
      }
      if (page === 'mood') renderMoods();
    }, 6000);
    setInterval(() => loadChat(false), 15000);
  }

  // 包一层 renderAll，让 app.js 每次刷新后把心情/戳一戳/上帝视角一起更新
  const prevRenderAll = window.renderAll;
  window.renderAll = function () {
    if (typeof prevRenderAll === 'function') prevRenderAll();
    try {
      renderPokes();
      renderChatDot();
      if (Studio.view === 'mood') renderMoods();
      if (Studio.view === 'monitor') { buildGod(); renderGodBar(); updateDayCard(); }
    } catch (_) {}
  };

  window.setHouseView = setView;
  window.houseGod = { toggle: toggleGod, focus: focusGod, reset: godReset, enter: enterGodRoom, topdown: enterTopDown, fp: enterGodRoom };
  window.toggleGod = toggleGod;

  if (document.readyState === 'loading') document.addEventListener('DOMContentLoaded', bootStudio);
  else bootStudio();
})();
