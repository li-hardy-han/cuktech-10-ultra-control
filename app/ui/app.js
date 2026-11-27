/* 酷态科 10U 控制台 — 界面逻辑（WebView2 桥接 pywebview） */
'use strict';

const PORT_META = [
  { index: 0, piid: 1, name: 'C1', timer: 9 },
  { index: 1, piid: 2, name: 'C2', timer: 10 },
  { index: 2, piid: 3, name: 'C3', timer: 11 },
  { index: 3, piid: 4, name: 'A',  timer: 12 },
];
const TIMER_OPTIONS = [0, 5, 15, 30, 45, 60, 120];

const state = {
  phase: 'idle',
  detail: '',
  device: {},
  props: {},
  ports: {},
  settings: {},
  watchdog: {},
  login: {},
  ready: false,
};

let api = null;
const MOCK = location.search.includes('mock');

window.addEventListener('pywebviewready', () => {
  api = window.pywebview && window.pywebview.api;
  refreshAll();
});

/* ------------------------------------------------------------------ */
/* 初始化                                                              */
/* ------------------------------------------------------------------ */
function boot() {
  buildPorts();
  bindStatic();
  if (MOCK) applyMock();
  refreshAll();
  // 面板收起时（窗口不可见）不要去轮询：省 CPU，也让内存能真正回收掉；
  // 一展开（visibilitychange）立刻拉一次最新状态。
  setInterval(() => { if (!document.hidden) refreshAll(); }, 2000);
  document.addEventListener('visibilitychange', () => {
    if (!document.hidden) refreshAll();
  });
  // 初始停在顶部（避免控件获得焦点后被浏览器滚动）
  scrollTop();
}

function scrollTop() {
  const el = document.getElementById('scroll');
  if (el && el.scrollTop !== 0) el.scrollTop = 0;
}

if (document.readyState === 'loading') {
  document.addEventListener('DOMContentLoaded', boot);
} else {
  boot();
}

function bindStatic() {
  document.querySelectorAll('#modes .seg-icon').forEach(btn => {
    btn.addEventListener('click', () => write(5, +btn.dataset.value));
  });
  document.querySelectorAll('#dim button').forEach(btn => {
    btn.addEventListener('click', () => write(6, +btn.dataset.value));
  });
  document.querySelectorAll('#lang button').forEach(btn => {
    btn.addEventListener('click', () => write(13, +btn.dataset.value));
  });
  document.getElementById('swIdle').addEventListener('change', e => write(19, e.target.checked ? 1 : 0));
  document.getElementById('swOrient').addEventListener('change', e => write(20, e.target.checked ? 1 : 0));
  document.getElementById('swUsba').addEventListener('change', e => write(15, e.target.checked ? 1 : 0));

  document.getElementById('btnReconnect').addEventListener('click', async () => {
    toast('正在重新连接…');
    if (api && api.reconnect) await api.reconnect();
  });
  document.getElementById('btnRadio').addEventListener('click', async () => {
    toast('蓝牙复位中，约 6 秒…');
    if (api && api.radio_reset) await api.radio_reset();
  });
  document.getElementById('btnMore').addEventListener('click', () => {
    const d = state.device || {};
    toast(`${d.name || '设备'} · ${d.model || ''} · 固件 ${d.fw || '—'}`);
  });
  const btnCollapse = document.getElementById('btnCollapse');
  if (btnCollapse) {
    btnCollapse.addEventListener('click', async () => {
      if (api && api.collapse) await api.collapse();
    });
  }

  // 登录按钮
  document.getElementById('btnLoginQr').addEventListener('click', async () => {
    if (!api || !api.login_start) { toast('未连接后端'); return; }
    const r = await api.login_start('qr');
    if (r) { state.login = r; render(); }
  });
  document.getElementById('btnLoginBrowser').addEventListener('click', async () => {
    if (!api || !api.login_start) { toast('未连接后端'); return; }
    const r = await api.login_start('browser');
    if (r) state.login = r;
    toast('已打开浏览器，登录完成后这里会自动接上');
    render();
  });
  document.getElementById('btnLoginCancel').addEventListener('click', async () => {
    if (!api || !api.login_cancel) return;
    const r = await api.login_cancel();
    if (r) { state.login = r; render(); }
  });
  const btnRelogin = document.getElementById('btnRelogin');
  if (btnRelogin) {
    btnRelogin.addEventListener('click', async () => {
      if (!api || !api.login_start) { toast('未连接后端'); return; }
      const r = await api.login_start('qr');
      if (r) { state.login = r; render(); }
      const card = document.getElementById('loginCard');
      if (card) card.scrollIntoView({ block: 'start' });
    });
  }

  // 自动化开关
  bindSetting('swAutoStart', 'auto_start');
  bindSetting('swStartMin', 'start_minimized');
  bindSetting('swCheckA', 'check_a_on_boot');
  bindSetting('swKeepA', 'keep_a_on');
  bindSetting('swShutdownA', 'a_off_on_shutdown');
  // 看门狗
  bindSetting('swDogOn', 'watchdog_enabled');
  bindSetting('swDogClose', 'watchdog_close_a');
  bindSetting('swDogOpen', 'watchdog_open_a');
  bindSetting('swDogPassive', 'watchdog_passive');
  bindText('dogHost', 'watchdog_host');
  bindSelect('dogInterval', 'watchdog_interval');
  bindSelect('dogOffline', 'watchdog_offline_secs');
  document.getElementById('btnTestShutdown').addEventListener('click', async () => {
    if (!api || !api.test_shutdown) { toast('未连接'); return; }
    const ok = await api.test_shutdown();
    toast(ok ? '已执行关机动作（关闭 A 口）' : '测试未执行，请先连接设备');
  });
}

function bindSetting(id, key) {
  const el = document.getElementById(id);
  if (!el) return;
  el.addEventListener('change', async () => {
    if (!api || !api.set_setting) return;
    const opts = await api.set_setting(key, el.checked);
    if (opts) state.settings = opts;
    render();
    toast(el.checked ? '已开启' : '已关闭');
  });
}

function bindText(id, key) {
  const el = document.getElementById(id);
  if (!el) return;
  el.addEventListener('change', async () => {
    if (!api || !api.set_setting) return;
    const opts = await api.set_setting(key, el.value.trim());
    if (opts) { state.settings = opts; render(); toast('已保存'); }
  });
}

function bindSelect(id, key) {
  const el = document.getElementById(id);
  if (!el) return;
  el.addEventListener('change', async () => {
    if (!api || !api.set_setting) return;
    const opts = await api.set_setting(key, el.value);
    if (opts) { state.settings = opts; render(); toast('已保存'); }
  });
}

/* ------------------------------------------------------------------ */
/* 构建静态结构                                                        */
/* ------------------------------------------------------------------ */
function buildPorts() {
  const box = document.getElementById('ports');
  box.innerHTML = PORT_META.map(p => `
    <div class="port" id="port${p.index}">
      <div class="port-top">
        <span class="port-name">${p.name}</span>
        <span class="chip idle" id="chip${p.index}">空闲</span>
        <span class="spacer"></span>
        <label class="switch"><input type="checkbox" id="pen${p.index}" checked><i></i></label>
      </div>
      <div class="metrics">
        <span><b id="pv${p.index}">0.0</b>V</span>
        <span><b id="pa${p.index}">0.0</b>A</span>
        <span><b id="pw${p.index}">0.0</b>W</span>
      </div>
      <div class="timer">
        <span>倒计时</span>
        <select id="pt${p.index}">
          ${TIMER_OPTIONS.map(m => `<option value="${m}">${m === 0 ? '关闭' : m + ' 分钟'}</option>`).join('')}
        </select>
      </div>
    </div>`).join('');

  PORT_META.forEach(p => {
    document.getElementById(`pen${p.index}`).addEventListener('change', async e => {
      if (!api) return;
      const ok = await api.set_port_enabled(p.index, e.target.checked);
      if (!ok) { e.target.checked = !e.target.checked; toast('操作失败'); }
    });
    document.getElementById(`pt${p.index}`).addEventListener('change', async e => {
      if (!api) return;
      const ok = await api.set_timer(p.index, +e.target.value);
      toast(ok ? `已设置 ${p.name} 倒计时` : '设置失败');
    });
  });
}

/* ------------------------------------------------------------------ */
/* 渲染                                                                */
/* ------------------------------------------------------------------ */
async function refreshAll() {
  if (MOCK) return;
  if (!api) return;
  let snap;
  try {
    snap = await api.get_state();
  } catch (e) {
    return;
  }
  if (!snap) return;
  Object.assign(state, snap);
  render();
}

function render() {
  const ready = state.phase === 'ready';
  state.ready = ready;

  // 面板模式（贴任务栏）时显示「收起」按钮
  const collapseBtn = document.getElementById('btnCollapse');
  if (collapseBtn) collapseBtn.hidden = !state.flyout;

  // 状态栏
  const line = document.getElementById('statusLine');
  const text = document.getElementById('statusText');
  line.className = 'status ' + (ready ? 'ready'
    : state.phase === 'reconnecting' || state.phase === 'connecting' || state.phase === 'authenticating'
      ? 'busy' : 'bad');
  const phaseText = {
    ready: '已连接',
    connecting: '连接中…',
    authenticating: '认证中…',
    reconnecting: '重连中…',
    login: '未登录',
    stopped: '已停止',
    idle: '未连接',
  }[state.phase] || state.phase;
  text.textContent = phaseText;

  // 设备名
  if (state.device && state.device.name) {
    document.getElementById('devName').textContent = state.device.name;
    document.title = state.device.name;
  }
  const fw = state.device && state.device.fw;
  document.getElementById('fwLine').textContent =
    fw ? `固件 ${fw} · ${state.device.model || ''}` : '固件 — · 等待设备信息';

  // 场景模式
  const mode = state.props[5];
  document.querySelectorAll('#modes .seg-icon').forEach(btn =>
    btn.classList.toggle('active', +btn.dataset.value === mode));
  document.getElementById('modeHint').textContent =
    ready ? (mode ? '' : '读取中…') : '';

  // 息屏 / 语言
  const dim = state.props[6];
  document.querySelectorAll('#dim button').forEach(b =>
    b.classList.toggle('active', +b.dataset.value === dim));
  const lang = state.props[13];
  document.querySelectorAll('#lang button').forEach(b =>
    b.classList.toggle('active', +b.dataset.value === lang));

  // 开关
  setSwitch('swIdle', state.props[19] === 1);
  setSwitch('swOrient', state.props[20] === 1);
  setSwitch('swUsba', state.props[15] === 1);

  // 自动化设置
  const st = state.settings || {};
  setSwitch('swAutoStart', !!st.auto_start);
  setSwitch('swStartMin', st.start_minimized !== false);
  setSwitch('swCheckA', !!st.check_a_on_boot);
  setSwitch('swKeepA', !!st.keep_a_on);
  setSwitch('swShutdownA', !!st.a_off_on_shutdown);
  const autoHint = document.getElementById('autoHint');
  if (autoHint) {
    autoHint.textContent = st.auto_start ? '随系统启动' : '需开启自启';
  }

  // 看门狗
  setSwitch('swDogOn', !!st.watchdog_enabled);
  setSwitch('swDogClose', st.watchdog_close_a !== false);
  setSwitch('swDogOpen', !!st.watchdog_open_a);
  setSwitch('swDogPassive', !!st.watchdog_passive);
  const hostEl = document.getElementById('dogHost');
  if (hostEl && document.activeElement !== hostEl) {
    hostEl.value = st.watchdog_host || '';
  }
  const ivEl = document.getElementById('dogInterval');
  if (ivEl) ivEl.value = String(st.watchdog_interval || 15);
  const offEl = document.getElementById('dogOffline');
  if (offEl) offEl.value = String(st.watchdog_offline_secs || 90);
  const dogHint = document.getElementById('dogHint');
  if (dogHint) {
    const wd = state.watchdog || {};
    dogHint.textContent = wd.note || (st.watchdog_enabled ? '待检测' : '未启用');
  }

  // 端口
  const mask = typeof state.props[16] === 'number' ? state.props[16] : 15;
  let total = 0;
  PORT_META.forEach(p => {
    const d = state.ports[p.piid] || {};
    const on = (mask >> p.index) & 1;
    const v = d.voltage || 0, a = d.current || 0, w = d.power || 0;
    total += w;

    setText(`pv${p.index}`, v.toFixed(1));
    setText(`pa${p.index}`, a.toFixed(1));
    setText(`pw${p.index}`, w.toFixed(1));

    const chip = document.getElementById(`chip${p.index}`);
    const active = d.active && w > 0.05;
    chip.textContent = active ? (d.protocol && d.protocol !== 'idle' ? d.protocol : '充电中') : '空闲';
    chip.className = 'chip' + (active ? '' : ' idle');

    document.getElementById(`port${p.index}`).classList.toggle('off', !on);
    const en = document.getElementById(`pen${p.index}`);
    if (en.checked !== !!on && document.activeElement !== en) en.checked = !!on;

    const sel = document.getElementById(`pt${p.index}`);
    const t = state.props[p.timer];
    if (typeof t === 'number' && document.activeElement !== sel) sel.value = String(t);
  });
  setText('totalPower', ready ? total.toFixed(total >= 100 ? 0 : 1) : '--');
  setText('powerCap', ready ? '当前总输出' : phaseText);

  renderLogin();
}

const LOGIN_TEXT = {
  idle: '点下面的按钮，用手机米家 App 扫一扫',
  waiting: '用米家 App 扫描二维码',
  fetching: '已扫码，正在获取设备信息…',
  need_pick: '找到多台设备，请选择要控制的充电器',
  ready: '登录成功，正在连接充电器…',
  error: '',
  cancelled: '已取消登录',
};

function renderLogin() {
  const card = document.getElementById('loginCard');
  if (!card) return;
  const lg = state.login || {};
  const st = lg.state || 'idle';
  const active = ['waiting', 'fetching', 'need_pick', 'error'].includes(st);
  const show = state.phase === 'login' || active;
  card.hidden = !show;
  if (!show) return;

  // 需要登录时把卡片顶到最上面，免得要滚动才看得到二维码
  const scroller = document.getElementById('scroll');
  if (scroller && scroller.firstElementChild !== card) scroller.prepend(card);

  const msg = document.getElementById('loginMsg');
  const hint = document.getElementById('loginHint');
  const qrWrap = document.getElementById('qrWrap');
  const qrImg = document.getElementById('qrImg');
  const btnQr = document.getElementById('btnLoginQr');
  const btnBrowser = document.getElementById('btnLoginBrowser');
  const btnCancel = document.getElementById('btnLoginCancel');
  const devPick = document.getElementById('devPick');

  const hasQr = st === 'waiting' && !!lg.qr;
  qrWrap.hidden = !hasQr;
  if (hasQr && qrImg.getAttribute('src') !== lg.qr) qrImg.setAttribute('src', lg.qr);

  let text = LOGIN_TEXT[st] || lg.message || '';
  if (st === 'waiting' && typeof lg.remain === 'number' && lg.remain > 0) {
    text += `（${lg.remain} 秒后失效）`;
  }
  if (st === 'error' && lg.message) text = lg.message;
  setText('loginMsg', text);

  let hintText = '';
  if (lg.mode === 'browser' && active) hintText = '浏览器登录';
  else if (st === 'need_pick') hintText = '多设备';
  hint.textContent = hintText;

  const busy = st === 'fetching';
  btnQr.hidden = busy || st === 'need_pick';
  btnQr.textContent = st === 'waiting' ? '换一张' : '扫码登录';
  btnQr.disabled = busy;
  btnBrowser.hidden = st === 'need_pick';
  btnBrowser.disabled = busy;
  btnCancel.hidden = !active;
  btnCancel.className = 'pill-ghost' + (btnQr.hidden && btnBrowser.hidden ? ' solo' : '');
  const btns = document.getElementById('loginBtns');
  if (btns) btns.classList.toggle('single', btnQr.hidden && btnBrowser.hidden);

  const hadPick = !devPick.hidden;
  const list = (st === 'need_pick' && Array.isArray(lg.devices)) ? lg.devices : [];
  if (!list.length) {
    if (hadPick) devPick.innerHTML = '';
    devPick.hidden = true;
  } else {
    devPick.hidden = false;
    if (!hadPick || devPick.dataset.count !== String(list.length)) {
      devPick.dataset.count = String(list.length);
      devPick.innerHTML = '';
      list.forEach(d => {
        const b = document.createElement('button');
        b.dataset.did = d.did || '';
        const t = document.createElement('span');
        t.textContent = d.name || d.model || '未命名设备';
        const e = document.createElement('em');
        e.textContent = [d.model, d.mac].filter(Boolean).join(' · ');
        b.appendChild(t);
        b.appendChild(e);
        b.addEventListener('click', async () => {
          if (!api || !api.login_pick) return;
          const r = await api.login_pick(b.dataset.did);
          if (r) { state.login = r; render(); }
        });
        devPick.appendChild(b);
      });
    }
  }
}

function setSwitch(id, on) {
  const el = document.getElementById(id);
  if (el && el.checked !== on) el.checked = on;
}
function setText(id, txt) {
  const el = document.getElementById(id);
  if (el && el.textContent !== txt) el.textContent = txt;
}

/* ------------------------------------------------------------------ */
/* 写入                                                                */
/* ------------------------------------------------------------------ */
async function write(piid, value) {
  if (!api) { toast('未连接'); return; }
  if (state.phase !== 'ready') { toast('设备未连接，请稍候'); return; }
  const ok = await api.set_prop(piid, value);
  if (ok) {
    state.props[piid] = value;
    render();
    toast('已发送');
  } else {
    toast('写入失败');
  }
}

/* ------------------------------------------------------------------ */
/* 事件推送（Python → JS）                                             */
/* ------------------------------------------------------------------ */
window.pushEvent = function (ev) {
  if (!ev || !ev.kind) return;
  switch (ev.kind) {
    case 'phase':
      state.phase = ev.value;
      state.detail = ev.detail || '';
      render();
      if (ev.value === 'ready') scrollTop();
      break;
    case 'prop':
      state.props[ev.piid] = ev.value;
      render();
      break;
    case 'port':
      state.ports[ev.piid] = ev.value;
      render();
      break;
    case 'device':
      state.device = ev.value || {};
      render();
      break;
    case 'toast':
      toast(ev.value);
      break;
  }
};

function toast(msg) {
  const el = document.getElementById('toast');
  el.textContent = msg;
  el.classList.add('show');
  clearTimeout(toast._t);
  toast._t = setTimeout(() => el.classList.remove('show'), 2000);
}

/* ------------------------------------------------------------------ */
/* 预览用假数据（仅 ?mock 时启用，不影响真机）                          */
/* ------------------------------------------------------------------ */
function applyMock() {
  state.settings = {
    auto_start: true, start_minimized: true, check_a_on_boot: true,
    keep_a_on: false, a_off_on_shutdown: true,
    watchdog_enabled: true, watchdog_host: '192.168.1.20',
    watchdog_interval: 15, watchdog_offline_secs: 90,
    watchdog_close_a: true, watchdog_open_a: false, watchdog_passive: true,
  };
  state.watchdog = { enabled: true, host: '192.168.1.20', online: true,
                     note: '192.168.1.20 在线' };
  state.phase = 'ready';
  state.device = { name: '翰的10U', model: 'njcuk.fitting.ad1204', fw: '2.1.2_0073' };
  state.props = { 5: 1, 6: 1, 13: 1, 15: 0, 16: 15, 19: 1, 20: 0, 9: 0, 10: 15, 11: 0, 12: 0 };
  state.ports = {
    1: { voltage: 20.0, current: 3.0, power: 60.0, active: true, protocol: 'PD' },
    2: { voltage: 9.0, current: 2.0, power: 18.0, active: true, protocol: 'QC' },
    3: { voltage: 5.1, current: 0.4, power: 2.0, active: true, protocol: '5V' },
    4: { voltage: 0, current: 0, power: 0, active: false, protocol: 'idle' },
  };
  // ?mock=login → 预览登录卡片
  if (location.search.includes('login')) {
    state.phase = 'login';
    state.detail = '请先登录米家账号';
    state.login = { state: 'waiting', mode: 'qr', remain: 288,
                    qr: 'charger.png', devices: [] };
    if (location.search.includes('pick')) {
      state.login = {
        state: 'need_pick', mode: 'qr', remain: 0, qr: 'charger.png',
        devices: [
          { did: 'blt.1', name: '翰的10U', model: 'njcuk.fitting.ad1204', mac: '3C:CD:73:16:6A:3A' },
          { did: 'blt.2', name: '书房充电器', model: 'njcuk.fitting.ad1204', mac: '3C:CD:73:16:6A:3B' },
        ],
      };
    }
  }
  render();
}


