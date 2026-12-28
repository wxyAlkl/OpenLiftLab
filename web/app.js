'use strict';
const $ = (q) => document.querySelector(q),
  $$ = (q) => [...document.querySelectorAll(q)];
const val = (k) => $('#' + k).value,
  num = (k) => Number(val(k)),
  show = (s, ok) => ($(s).hidden = !ok);
const fmt = (v, n = 2) => (v == null ? '—' : Number(v).toFixed(n));
const esc = (s) =>
  String(s)
    .replaceAll('&', '&amp;')
    .replaceAll('<', '&lt;')
    .replaceAll('>', '&gt;')
    .replaceAll('"', '&quot;');
const clock = (t) =>
  [Math.floor(t / 3600), Math.floor(t / 60) % 60, Math.floor(t) % 60]
    .map((n) => String(n).padStart(2, '0'))
    .join(':');
const palette = ['#2362df', '#008c7a', '#8953cf', '#c67b10', '#d34b71', '#2581ae'];
const tone = (id) => palette[(id - 1) % palette.length];
const name = { lab: '群控实验', test: '单梯验收', grade: '客流评分 V1.0', code: '接入算法' };
let meta,
  state,
  tab = 'lab',
  selected = 1,
  lens = 'shaft',
  studio,
  topology = '',
  cancelTimer,
  jobToken = 0,
  pending = false,
  prevEpoch = -1;
const set = (q, s) => {
  const el = typeof q === 'string' ? $(q) : q;
  if (el && el.__html !== s) {
    el.innerHTML = s;
    el.__html = s;
  }
};
const opts = (items) =>
  Object.entries(items)
    .map(([key, n]) => '<option value="' + esc(key) + '">' + esc(n) + '</option>')
    .join('');
function warn(e) {
  const msg = e?.message || String(e);
  const el = $('#dialog').open ? $('#dialogError') : $('#error');
  el.textContent = msg;
  el.hidden = false;
  clearTimeout(cancelTimer);
  cancelTimer = setTimeout(() => (el.hidden = true), 6500);
}
async function api(url, obj) {
  const reply = await fetch(
    url,
    obj
      ? {
          method: 'POST',
          headers: { 'Content-Type': 'application/json' },
          body: JSON.stringify(obj),
        }
      : {}
  );
  const r = await reply.json();
  if (!reply.ok) throw new Error(r.error || '请求失败');
  return r;
}
const send = (op, body = {}) => api('/api/command', { op, ...body });
const input = (action, extra = {}) =>
  send('input', { command: { action, car: selected, ...extra } });
let savedSetup;
function route() {
  tab = Object.hasOwn(name, location.hash.slice(1)) ? location.hash.slice(1) : 'lab';
  if (tab === 'test' && !savedSetup) {
    savedSetup = [val('carsN'), val('start')];
    $('#carsN').value = '1';
    $('#start').value = '1';
  } else if (tab !== 'test' && savedSetup) {
    [$('#carsN').value, $('#start').value] = savedSetup;
    savedSetup = null;
  }
  $('#title').textContent = name[tab];
  show('#shell', tab !== 'code');
  for (const k of ['test', 'grade', 'code']) show('#' + k, tab === k);
  show('#live', tab === 'lab');
  show('#toolbar', tab === 'lab');
  show('#controls', tab === 'lab');
  show('#badge', tab === 'lab');
  show('#apply', tab === 'lab');
  if (tab !== 'lab') document.body.classList.remove('wide');
  $$('nav a').forEach((el) => el.classList.toggle('active', el.hash === '#' + tab));
  $('#carsN').disabled = tab === 'test';
  $('#cfgHint').textContent =
    tab === 'test' ? '固定单梯，从一层开始' : tab === 'grade' ? '仅用于本次评分' : '修改后点应用';
  $('#start').disabled = tab === 'test';
  if (meta) {
    updateFields();
    if (tab === 'lab' && state) paint(state);
  }
  window.scrollTo(0, 0);
}
function updateFields() {
  const sc = val('scene'),
    yes = tab !== 'test';
  $$('.scene').forEach((x) => (x.hidden = !yes));
  const gen = !['csv', 'quiet', 's16'].includes(sc);
  $$('.gen').forEach((x) => (x.hidden = !yes || !gen));
  $('.seed').hidden = !yes || !(gen || sc === 's16');
  show('#fileRow', yes && sc === 'csv');
  $('#sceneHint').textContent =
    {
      pulse: '五波集中到达，每波在 4 秒内到达一层。',
      quiet: '无初始客流，可添加乘客、呼梯或测试轿厢。',
      day: '依次生成上行、层间混合和下行三个时段。',
      s16: '使用时从 GitHub 读取 NUS S16 调查表。按 36 个五分钟窗口重建 939 人，间隔时段不补客，每人按 75 kg。建议 3 梯 9 层。',
      csv: '名单按到达时刻稳定排序，楼层和重量将逐行校验。',
    }[sc] || '相同参数和随机种子可复现同一份合成客流。';
  for (const el of $$('#config .scene input')) el.disabled = el.closest('[hidden]') !== null;
}
async function spec(kind = 'configure') {
  if (!$('#config').reportValidity()) throw new Error('请先检查实验设置');
  const b = {
    cars: num('carsN'),
    floors: num('floorsN'),
    capacity: num('capacity'),
    speed: num('vmax'),
    accel: num('accel'),
    dwell: num('dwell'),
    door_time: num('doorTime'),
    height: num('height'),
    start: num('start'),
  };
  if (kind === 'test' || kind === 'debug') {
    b.cars = 1;
    b.start = 1;
  }
  const v = {
    building: b,
    policy: val('policy'),
    scene: kind === 'test' || kind === 'debug' ? 'quiet' : val('scene'),
    seed: num('seed'),
    count: num('count'),
    duration: num('duration'),
  };
  if (v.scene === 'csv') {
    const file = $('#csv').files[0];
    if (!file) throw new Error('请先选择本机 CSV 文件');
    if (file.size > 3400000) throw new Error('文件过大，请使用命令行评分');
    v.csv = await file.text();
  }
  if (b.start > b.floors) throw new Error('起始楼层超出建筑范围');
  if (['test', 'grade'].includes(kind) && v.policy === 'manual')
    throw new Error('测试时需要选择自动控制算法');
  if (kind === 'grade' && v.scene === 'quiet') throw new Error('空载不能评分，请选择客流');
  return v;
}
async function apply(debug = false) {
  const btn = $(debug ? '#debug' : '#apply');
  btn.disabled = true;
  try {
    const v = await spec(debug ? 'debug' : 'configure');
    v.play = !debug && v.scene !== 'quiet';
    await send('configure', { spec: v });
    selected = 1;
    if (debug) {
      savedSetup = null;
      $('#carsN').value = 1;
      $('#start').value = 1;
      $('#scene').value = 'quiet';
      location.hash = 'lab';
    }
    await refresh();
  } finally {
    btn.disabled = false;
  }
}
let rendering = 0;
function useView(k) {
  if (!studio && k !== 'plan') k = 'plan';
  lens = k;
  studio?.view(k);
  $$('#modes button').forEach((el) => el.classList.toggle('on', el.dataset.view === k));
  const plan = k === 'plan';
  show('#map', plan);
  for (const sel of ['#plant', '#levels', '#camHint', '#cameras', '#camTag']) show(sel, !plan);
  if (plan && state) planView(state, true);
  if (!plan && studio && state) studio.feed(state, selected);
}
async function mount(s) {
  const ticket = ++rendering;
  const b = s.building;
  const levels = Array.from({ length: b.floors }, (_, i) => b.floors - i);
  const prev = lens;
  studio?.destroy();
  studio = null;
  const canvas = $('#plant').cloneNode(false);
  $('#plant').replaceWith(canvas);
  $('#levels').innerHTML = levels
    .map((f) => '<button data-look="' + f + '">' + f + 'F</button>')
    .join('');
  $('#floor').innerHTML = levels
    .reverse()
    .map((f) => '<option value="' + f + '">' + f + 'F</option>')
    .join('');
  $('#floor').value = b.floors;
  const fit = b.cars <= 12 && b.floors <= 60 && b.cars * b.floors <= 240;
  $$('#modes button').forEach((x) => (x.disabled = x.dataset.view !== 'plan' && !fit));
  useView('plan');
  if (!fit) {
    $('#modes').title = '当前规模使用二维视图。三维显示最多 12 梯、60 层、240 个梯层组合。';
    return;
  }
  $('#modes').title = '';
  try {
    const { createStudio } = await import('./elevator3d.js');
    if (ticket !== rendering) return;
    studio = createStudio(
      canvas,
      selectCar,
      () => useView('cab'),
      (e) => {
        warn('已退回二维监控');
        useView('plan');
      },
      (floor, direction) => input('call', { floor, direction }).catch(warn),
      b
    );
    canvas.addEventListener('webglcontextlost', () => {
      if (ticket === rendering) useView('plan');
    });
    useView(prev === 'plan' ? 'shaft' : prev);
  } catch (e) {
    warn('WebGL 2 不可用，继续使用二维实验台');
    useView('plan');
  }
}
function selectCar(k) {
  selected = k;
  paint(state);
  $('#cars [data-car="' + k + '"]')?.scrollIntoView({ block: 'nearest', inline: 'nearest' });
}
function planView(s, rebuild = false) {
  const b = s.building;
  if (rebuild || !$('#map .lane')) {
    // Render guide marks only once, including towers too large for full WebGL geometry.
    const labels = Array.from(
      { length: b.floors },
      (_, i) => '<span>' + (b.floors - i) + 'F</span>'
    ).join('');
    const size =
      'height:' +
      Math.max(355, b.floors * 25) +
      'px;min-width:' +
      (44 + b.cars * 77) +
      'px;grid-template-columns:40px repeat(' +
      b.cars +
      ',minmax(0,1fr))';
    $('#map').innerHTML =
      '<div class="diagram" style="' +
      size +
      '"><div class="ruler">' +
      labels +
      '</div>' +
      s.cars
        .map(
          (c) =>
            '<div class="lane" data-car="' +
            c.id +
            '" style="--tone:' +
            tone(c.id) +
            ';background-image:repeating-linear-gradient(#ffffff27 0 1px,transparent 1px ' +
            100 / b.floors +
            '%);"><b></b></div>'
        )
        .join('') +
      '</div>';
  }
  $$('#map .lane').forEach((el, i) => {
    const c = s.cars[i];
    el.classList.toggle('selected', i + 1 === selected);
    const car = el.firstElementChild;
    car.style.top = ((b.floors - c.pos + 0.5) * 100) / b.floors + '%';
    car.style.height = 'min(38px,' + 95 / b.floors + '%)';
    car.textContent = c.id + ' 梯 ' + (c.door ? '开 ' + fmt(c.door * 100, 0) + '%' : c.floor + 'F');
  });
}
function paint(s) {
  if (!s || tab !== 'lab') return;
  const m = s.metrics,
    b = s.building;
  if (selected > b.cars) selected = 1;
  if (topology !== b.cars + 'x' + b.floors) {
    topology = b.cars + 'x' + b.floors;
    mount(s).catch(warn);
  }
  const c = s.cars[selected - 1];
  $('#clock').textContent = clock(s.time);
  $('#badge').textContent =
    topology.replace('x', ' 梯 ') +
    ' 层　' +
    (s.error ? '异常' : s.playing ? '运行中' : s.complete && m.total ? '已送达' : '已暂停');
  $('#toggle').textContent = s.playing ? '暂停' : '运行';
  if (document.activeElement !== $('#speed')) $('#speed').value = s.speed;
  const stat = [
    ['送达人数', m.done, ' / ' + m.total],
    ['正在候梯', m.waiting, '人'],
    ['平均候梯', fmt(m.wait, 1), '秒'],
    ['平均乘梯', fmt(m.ride, 1), '秒'],
    ['估算电耗', fmt(m.wh, 1), 'Wh'],
  ];
  set(
    '#stats',
    stat
      .map(
        ([label, v, u], i) =>
          '<div class="' +
          (i === 2 ? 'wait' : '') +
          '"><label>' +
          label +
          '</label><b>' +
          v +
          '</b><small>' +
          u +
          '</small></div>'
      )
      .join('')
  );
  if ($$('#cars button').length !== b.cars)
    $('#cars').innerHTML = s.cars
      .map((x) => '<button data-car="' + x.id + '" style="--tone:' + tone(x.id) + '"></button>')
      .join('');
  $$('#cars button').forEach((el, i) => {
    const x = s.cars[i];
    el.classList.toggle('active', x.id === selected);
    set(
      el,
      x.id +
        ' 号梯<b>' +
        (x.speed > 0 ? '↑ ' : x.speed < 0 ? '↓ ' : '') +
        x.floor +
        'F</b><em>' +
        esc(x.status) +
        '</em><small>' +
        x.count +
        ' 人 / ' +
        x.kg +
        ' kg</small><span class="meter"><i style="width:' +
        (x.kg * 100) / x.capacity +
        '%"></i></span>'
    );
  });
  if (lens === 'plan') planView(s);
  else studio?.feed(s, selected);
  $$('#levels button').forEach((el) => {
    const f = +el.dataset.look;
    el.classList.toggle('here', c.floor === f);
    el.classList.toggle(
      'call',
      s.calls.some((h) => h.floor === f)
    );
    el.classList.toggle('inner', c.inside.includes(f));
  });
  set(
    '#sensors',
    '<span>高度<b>' +
      fmt((c.pos - 1) * b.height) +
      ' m</b></span><span>速度<b>' +
      fmt(Math.abs(c.speed)) +
      ' m/s</b></span><span>门开度<b>' +
      fmt(c.door * 100, 0) +
      '%</b></span>' +
      [
        ['平层', c.level],
        ['门锁', c.locked],
        ['可用', c.available],
      ]
        .map(([k, v]) => '<span><i class="' + (v ? 'on' : '') + '"></i>' + k + '</span>')
        .join('')
  );
  $('#carTitle').textContent = selected + ' 号梯控制';
  $('#carInfo').textContent =
    '目标 ' +
    (c.goal ? c.goal + 'F' : '—') +
    '　载重 ' +
    c.kg +
    ' / ' +
    c.capacity +
    ' kg　内选 ' +
    (c.inside.join('、') || '无');
  show('#manual', s.policy === 'manual');
  show('#trace', b.cars === 1);
  if (document.activeElement !== $('#fault')) $('#fault').value = c.alarm;
  $('#fault').disabled = c.phase === 'run';
  $('#up').disabled = num('floor') === b.floors;
  $('#down').disabled = num('floor') === 1;
  set(
    '#pending',
    s.calls
      .map(
        (h) =>
          '<button data-observe="' +
          h.floor +
          '">' +
          h.floor +
          'F ' +
          (h.direction > 0 ? '↑' : '↓') +
          ' ' +
          h.count +
          ' 人 / ' +
          Math.floor(h.age) +
          ' s</button>'
      )
      .join('') || '<small>暂无外呼</small>'
  );
  set(
    '#events',
    s.events
      .slice(0, 8)
      .map(
        ([t, i, what]) =>
          '<div><time>' +
          fmt(t) +
          ' s</time><b>' +
          (i ? i + ' 号梯' : '系统') +
          '</b><span>' +
          esc(what) +
          '</span></div>'
      )
      .join('') || '<small>等待第一条控制信号</small>'
  );
  if (s.error && prevEpoch !== s.epoch) {
    warn(s.error);
    prevEpoch = s.epoch;
  }
}
function chart(a, b) {
  const max = Math.max(1, ...a.concat(b).map((t) => t[1]));
  const end = Math.max(a.at(-1)[0], b.at(-1)[0], 1);
  let svg = '<svg viewBox="0 0 720 192" aria-label="候梯队列随时间变化">';
  for (let i = 0; i <= 4; i++) {
    const y = 158 - 35 * i;
    svg +=
      '<path d="M42 ' +
      y +
      'H697" stroke="#d9e3f0"/><text x="34" y="' +
      (y + 4) +
      '" text-anchor="end">' +
      fmt((max * i) / 4, 0) +
      '</text><text x="' +
      (42 + i * 163.75) +
      '" text-anchor="middle" y="181">' +
      clock((end * i) / 4) +
      '</text>';
  }
  const draw = (rows, col) =>
    '<polyline fill="none" stroke="' +
    col +
    '" stroke-width="1.9" points="' +
    rows.map((r) => fmt(42 + (r[0] * 655) / end) + ',' + fmt(158 - (140 * r[1]) / max)).join(' ') +
    '"/>';
  return svg + draw(a, '#da8a25') + draw(b, '#205fdf') + '</svg>';
}
function renderReport(r) {
  const a = r.reference,
    b = r.candidate,
    B = r.building;
  show('#report', true);
  $('#gradeStatus').textContent = b.valid
    ? '全员送达，已核验人数和完成条件。'
    : '未通过。' + b.reason;
  $('#scoreLabel').textContent =
    meta.policies[b.policy] + '　' + (b.valid ? '有效成绩' : '试验失败');
  $('#total').textContent = fmt(b.score);
  const labels = {
    wait: '平均候梯',
    p95: '候梯 P95',
    long: '长等待',
    trip: '总出行',
    energy: '估算电耗',
  };
  $('#breakdown').innerHTML = Object.keys(r.weights)
    .map(
      (k) =>
        '<div><span>' +
        labels[k] +
        '</span><progress max="' +
        r.weights[k] +
        '" value="' +
        b.points[k] +
        '"></progress><b>' +
        fmt(b.points[k], 1) +
        ' / ' +
        r.weights[k] +
        '</b></div>'
    )
    .join('');
  $('#manifest').textContent =
    B.cars +
    ' 梯 ' +
    B.floors +
    ' 层，' +
    b.metrics.total +
    ' 人。' +
    r.source +
    '　输入编号 ' +
    r.signature.slice(0, 14) +
    '　时限 ' +
    r.deadline +
    ' s';
  $('#graph').innerHTML = chart(a.history, b.history);
  const table = [
    ['总分', a.score, b.score, 2],
    ['送达人数', a.metrics.done, b.metrics.done, 0],
    ...Object.entries({
      wait: '平均候梯 / s',
      p95: '候梯 P95 / s',
      worst: '最长候梯 / s',
      long: '超过 60 秒 / 人次',
      ride: '平均乘梯 / s',
      trip: '平均总出行 / s',
      wh: '估算电耗 / Wh',
      peak: '峰值队长 / 人',
      meters: '运行距离 / m',
      stops: '停站次数',
    }).map(([k, label]) => [
      label,
      a.metrics[k],
      b.metrics[k],
      ['long', 'peak', 'stops'].includes(k) ? 0 : 2,
    ]),
    ['结束时间 / s', a.end, b.end, 2],
  ];
  $('#results').innerHTML = table
    .map(([key, x, y, d], i) => {
      const delta = y == null ? null : y - x;
      const good = delta * (i < 2 ? -1 : 1);
      return (
        '<tr><td>' +
        key +
        '</td><td>' +
        fmt(x, d) +
        '</td><td>' +
        fmt(y, d) +
        '</td><td class="' +
        (good > 0 ? 'fail' : good < 0 ? 'pass' : '') +
        '">' +
        (delta > 0 ? '+' : '') +
        fmt(delta, d) +
        '</td></tr>'
      );
    })
    .join('');
}
function renderChecks(r) {
  $('#testSummary').textContent =
    meta.policies[r.policy] +
    '　' +
    r.building.floors +
    ' 层　通过 ' +
    r.passed +
    ' / ' +
    r.total +
    ' 项';
  $('#checks').innerHTML = r.checks
    .map(
      (x, i) =>
        '<details ' +
        (x.ok ? '' : 'open') +
        '><summary><b class="' +
        (x.ok ? 'pass' : 'fail') +
        '">' +
        (x.ok ? '通过' : '失败') +
        '　' +
        fmt(x.seconds) +
        ' s</b>' +
        String(i + 1).padStart(2, '0') +
        '　' +
        x.name +
        '</summary><p class="muted">' +
        esc(x.reason || '停靠顺序　' + x.visits.join(' → ')) +
        '</p><div class="tableWrap"><table><thead><tr><th>时刻 / s</th><th>楼层</th><th>状态</th></tr></thead><tbody>' +
        x.trace
          .map(
            (row) =>
              '<tr><td>' + row[0] + '</td><td>' + row[1] + '</td><td>' + row[2] + '</td></tr>'
          )
          .join('') +
        '</tbody></table></div></details>'
    )
    .join('');
}
const checklist = [
  '内选与平层',
  '上行外呼与载客',
  '下行外呼与返程',
  '中途追加内选',
  '光幕保护再开门',
  '门锁断开与恢复',
  '超载联锁与恢复',
  '满载分批运送',
];
function resetReports() {
  $$('.download').forEach((x) => (x.hidden = true));
  show('#report', false);
  $('#testSummary').textContent = '未执行　8 项独立工况';
  $('#checks').innerHTML = checklist
    .map((name, i) => '<p class="muted">0' + (i + 1) + '　' + name + '</p>')
    .join('');
  $('#gradeStatus').textContent = '使用同一份名单独立运行两种控制器。';
}
async function monitorJob() {
  const token = ++jobToken;
  const j = await api('/api/job');
  if (token !== jobToken || j.state === 'idle') return;
  const test = j.kind === 'test',
    target = test ? '#testSummary' : '#gradeStatus';
  pending = j.state === 'running';
  show('#progress', pending);
  if (pending) {
    $('#msg').textContent = $(target).textContent = j.stage;
    setTimeout(() => monitorJob().catch(warn), 450);
    return;
  }
  if (j.state === 'error') {
    $(target).textContent = j.stage;
    warn(j.stage);
    return;
  }
  if (test) renderChecks(j.result);
  else renderReport(j.result);
  show((test ? '#test' : '#grade') + ' .download', true);
}
async function start(op) {
  if (pending) throw new Error('已有试验在运行');
  const cfg = op === 'snapshot' ? {} : await spec(op);
  await send(op, { spec: cfg });
  pending = true;
  resetReports();
  if (op === 'snapshot') location.hash = 'grade';
  await monitorJob();
}
let seq = 0;
async function refresh() {
  const t = ++seq;
  const result = await api('/api/state');
  if (t !== seq) return;
  state = result;
  $('#online').textContent = '本机已连接';
  paint(state);
}
async function poll() {
  if (!document.hidden && tab === 'lab') {
    try {
      await refresh();
    } catch (e) {
      $('#online').textContent = '重连中';
      console.warn(e);
    }
  }
  setTimeout(poll, tab === 'lab' ? 112 : 500);
}
function bind(selector, fn) {
  $(selector).onclick = async (e) => {
    try {
      await fn(e);
      await refresh();
    } catch (err) {
      warn(err);
    }
  };
}
async function init() {
  meta = await api('/api/meta');
  state = await api('/api/state');
  $('#online').textContent = '本机已连接';
  $('#policy').innerHTML = opts(meta.policies);
  $('#scene').innerHTML = opts(meta.scenes);
  $('#fault').innerHTML = opts(meta.faults);
  const b = state.building;
  for (const [k, v] of Object.entries({
    carsN: b.cars,
    floorsN: b.floors,
    capacity: b.capacity,
    start: b.start,
    vmax: b.speed,
    height: b.height,
    dwell: b.dwell,
    doorTime: b.door_time,
    accel: b.accel,
    policy: state.policy,
    ...state.spec,
  }))
    if ($('#' + k)) $('#' + k).value = v;
  if (meta.policies.custom)
    $('#algostate').textContent = '本次启动已注册外部控制器。选择“我的算法”后即可进行独立试验。';
  bind('#toggle', () => send(state.playing ? 'pause' : 'play'));
  bind('#reset', () => send('reset'));
  bind('#step', () => send('step'));
  bind('#gradeRun', () => start('grade'));
  bind('#runTest', () => start('test'));
  bind('#scoreNow', () => start('snapshot'));
  bind('#debug', () => apply(true));
  bind('#cancel', () => send('cancel'));
  $('#speed').onchange = () => send('speed', { speed: num('speed') }).catch(warn);
  $('#scene').onchange = () => {
    if (val('scene') === 's16') {
      $('#carsN').value = 3;
      $('#floorsN').value = 9;
      $('#start').value = 1;
    }
    updateFields();
  };
  $('#config').onsubmit = (e) => {
    e.preventDefault();
    (tab === 'lab' ? apply() : start(tab)).catch(warn);
  };
  $('#floor').onchange = () => paint(state);
  $('#fault').onchange = () => input('fault', { fault: val('fault') }).catch(warn);
  bind('#inside', () => input('select', { floor: num('floor') }));
  bind('#up', () => input('call', { floor: num('floor'), direction: 1 }));
  bind('#down', () => input('call', { floor: num('floor'), direction: -1 }));
  bind('#go', () => input('go', { target: num('floor') }));
  bind('#park', () => input('park', { target: num('floor') }));
  $('#addRider').onclick = () => {
    $('#destination').value = state.building.floors;
    $('#weight').value = Math.min(75, state.building.capacity);
    $('#dialogError').textContent = '';
    $('#dialog').showModal();
  };
  $('#dismiss').onclick = () => $('#dialog').close();
  $('#passenger').onsubmit = async (e) => {
    e.preventDefault();
    try {
      await input('add', {
        origin: num('origin'),
        destination: num('destination'),
        count: num('riders'),
        kg: num('weight'),
      });
      $('#dialog').close();
      await refresh();
    } catch (e) {
      warn(e);
    }
  };
  document.addEventListener('click', (e) => {
    const el = e.target.closest('button,[data-car]');
    if (!el) return;
    const d = el.dataset;
    if (d.car) selectCar(+d.car);
    if (d.view) useView(d.view);
    if (d.door)
      input(d.door === 'hold' && state.cars[selected - 1].held ? 'open' : d.door).catch(warn);
    if (d.cam === 'wide') document.body.classList.toggle('wide');
    else if (d.cam) studio?.command(d.cam);
    if (d.look || d.observe) {
      $('#floor').value = d.look || d.observe;
      studio?.command('floor', num('floor'));
    }
  });
  window.onkeydown = (e) => {
    if (e.key === 'Escape') document.body.classList.remove('wide');
  };
  window.onhashchange = route;
  resetReports();
  route();
  poll();
  await monitorJob();
}
init().catch(warn);
