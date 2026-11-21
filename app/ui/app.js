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
  setInterval(refreshAll, 2000);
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
  state.settings = { tray_icon: true, close_to_tray: true, flyout: true };
  state.phase = 'ready';
  state.device = { name: '酷态科 10U', model: 'njcuk.fitting.ad1204', fw: '2.1.2_0073' };
  state.props = { 5: 1, 6: 1, 13: 1, 15: 0, 16: 15, 19: 1, 20: 0, 9: 0, 10: 15, 11: 0, 12: 0 };
  state.ports = {
    1: { voltage: 20.0, current: 3.0, power: 60.0, active: true, protocol: 'PD' },
    2: { voltage: 9.0, current: 2.0, power: 18.0, active: true, protocol: 'QC' },
    3: { voltage: 5.1, current: 0.4, power: 2.0, active: true, protocol: '5V' },
    4: { voltage: 0, current: 0, power: 0, active: false, protocol: 'idle' },
  };
  render();
}


