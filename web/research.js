'use strict';
const $ = (q) => document.querySelector(q),
  all = (q) => [...document.querySelectorAll(q)];
const show = (q, yes) => ($(q).hidden = !yes),
  esc = (x) =>
    String(x)
      .replaceAll('&', '&amp;')
      .replaceAll('<', '&lt;')
      .replaceAll('>', '&gt;')
      .replaceAll('"', '&quot;');
const fmt = (n, k = 2) =>
  Number.isFinite(n) ? (Math.abs(n) < 0.5 * 10 ** -k ? 0 : n).toFixed(k) : '—';
const sig = (n, k = 2) => (n >= 0.5 * 10 ** -k ? '+' : '') + fmt(n, k);
const ci = (v, k = 2) => (v ? '[' + v.map((s) => fmt(s, k)).join(', ') + ']' : '—');
const options = (items) =>
  Object.entries(items)
    .map(([k, v]) => '<option value="' + esc(k) + '">' + esc(v) + '</option>')
    .join('');
const tabulate = (id, header, rows) =>
  ($(id).innerHTML =
    '<thead><tr>' +
    header.map((h) => '<th>' + h + '</th>').join('') +
    '</tr></thead><tbody>' +
    rows.map((row) => '<tr>' + row.map((x) => '<td>' + x + '</td>').join('') + '</tr>').join('') +
    '</tbody>');
const offline = !!window.OPENLIFT_STUDY;
let data,
  live,
  active = 'published',
  board,
  focus,
  front,
  order,
  axes,
  dominated,
  timer;
const BASE = 'collective',
  unit = (k) => data.metrics[k][1],
  title = (k) => data.metrics[k][0],
  nameOf = (n) => data.policies[n] || n;
const value = (s, k) => (active === 'live' ? s.costs[k] : s.physical[k]);
async function request(path, body) {
  const r = await fetch(
    path,
    body
      ? {
          method: 'POST',
          headers: { 'content-type': 'application/json' },
          body: JSON.stringify(body),
        }
      : {}
  );
  const j = await r.json();
  if (!r.ok) throw Error(j.error || '请求失败');
  return j;
}
function problem(e) {
  $('#error').textContent = String(e.message || e);
  show('#error', true);
  clearTimeout(timer);
  timer = setTimeout(() => show('#error', false), 7000);
}
function list(k = active) {
  active = k;
  show('#csvAll', k !== 'live');
  all('[data-set]').forEach((b) => b.classList.toggle('current', b.dataset.set === k));
  show('#filterbox', k !== 'live');
  show('#download', k === 'live');
  show('#matrixPanel', k !== 'live');
  show('#sensPanel', k !== 'live');
  if (k !== 'live') {
    const opt = { overall: '全部验证场景' };
    for (const scene of Object.keys(data.by_scene)) opt['scene/' + scene] = data.scenes[scene];
    for (const scale of Object.keys(data.by_scale))
      opt['scale/' + scale] = scale.replace('x', ' 梯 ') + ' 层';
    $('#filter').innerHTML = options(opt);
  }
  switchSample();
}
function switchSample() {
  const [field, v] = $('#filter').value.split('/');
  board = active === 'live' ? live : !v ? data.overall : data['by_' + field][v];
  const s = board.scores;
  order = Object.keys(s).sort(
    (a, b) => Number(s[b].valid) - Number(s[a].valid) || s[b].score - s[a].score
  );
  focus = active === 'live' && s.custom ? 'custom' : order[0];
  $('#focus').innerHTML = options(Object.fromEntries(order.map((k) => [k, nameOf(k)])));
  const context =
    active === 'live'
      ? board.source +
        '　' +
        board.building.cars +
        ' 梯 ' +
        board.building.floors +
        ' 层　输入编号 ' +
        board.signature.slice(0, 16)
      : (data.presentation?.context || '验证集与校准集使用不同的种子，S16 为调查分布重建。') +
        ' 所有分数均按正常 90% 与检修 10% 合成。';
  $('#context').textContent = context;
  redraw();
  if (active !== 'live') {
    matrix();
    sensitive();
  }
}
function dominates(a, b, keys) {
  return keys.every((k) => a[k] <= b[k]) && keys.some((k) => a[k] < b[k]);
}
function fronts(keys) {
  const valid = order.filter((k) => board.scores[k].valid);
  return Object.fromEntries(
    valid.map((k) => [
      k,
      valid.filter((p) => dominates(board.scores[p].costs, board.scores[k].costs, keys)),
    ])
  );
}
function redraw() {
  axes = ['xAxis', 'yAxis', 'zAxis'].map((id) => $('#' + id).value).filter(Boolean);
  dominated = fronts(axes);
  front = order.filter((k) => dominated[k]?.length === 0);
  const winner = order[0],
    s = board.scores[winner],
    single = active === 'live',
    n = Object.keys(dominated).length;
  const delta = s.score - board.scores[BASE].score;
  const cards = [
    [
      '独立客流',
      single ? board.size + ' 人' : board.batches + ' 批',
      single ? '每个算法两次回放' : board.cases.toLocaleString('zh-CN') + ' 人次，不重复累计策略',
    ],
    ['最高综合分', fmt(s.score), nameOf(winner) + ' / 100 分制'],
    ['相对顺向集选', sig(delta) + ' 分', single ? '单批实测，无区间' : '95% 区间 ' + ci(s.ci95)],
    [
      axes.length + ' 目标 Pareto 前沿',
      front.length + ' 个策略',
      n + ' / ' + order.length + ' 个策略通过准入',
    ],
  ];
  $('#summary').innerHTML = cards
    .map(([h, v, t]) => '<div><span>' + h + '</span><b>' + v + '</b><small>' + t + '</small></div>')
    .join('');
  $('#coordinateNote').textContent = single
    ? '原始指标按 90/10 混合，越靠左下越好。检修残余等待仅取检修回放。'
    : '跨批坐标为归一化损失（0–100），越靠左下越好。总分另计权重和极端等待扣分。';
  $('#tableNote').textContent = single
    ? '原始分为两工况扣分前的混合值。点选行可核查各项贡献。'
    : '区间为分层配对自助法估计的相对基准分差。零附近的小差异可能来自计时抖动。';
  ranking();
  select(focus);
}
function ranking() {
  const one = active === 'live',
    scores = board.scores;
  const th = ['策略', '综合分', '分差', one ? '扣分前' : '分差 95% 区间', '前沿'];
  $('#ranking').innerHTML =
    '<thead><tr>' +
    th.map((x) => '<th>' + x + '</th>').join('') +
    '</tr></thead><tbody>' +
    order
      .map((n, i) => {
        const s = scores[n];
        const d = s.score - scores[BASE].score;
        const status = !s.valid
          ? '<span class="fail">无效</span>'
          : front.includes(n)
            ? '<span class="mark">前沿</span>'
            : '—';
        const iv = !s.valid
          ? '—'
          : one
            ? fmt(0.9 * s.raw.normal + 0.1 * s.raw.fault)
            : n === BASE
              ? '参照'
              : ci(s.ci95);
        return (
          '<tr data-select="' +
          n +
          '"><td><span class="rankNum">' +
          (s.valid ? i + 1 : '×') +
          '</span><button>' +
          nameOf(n) +
          '</button></td><td><b>' +
          fmt(s.score) +
          '</b></td><td class="' +
          (d >= 0.005 ? 'pass' : d <= -0.005 ? 'fail' : '') +
          '">' +
          (n === BASE ? '—' : sig(d)) +
          '</td><td class="ci">' +
          iv +
          '</td><td>' +
          status +
          '</td></tr>'
        );
      })
      .join('') +
    '</tbody>';
}
function select(n) {
  const one = active === 'live',
    s = board.scores[n],
    ref = board.scores[BASE];
  focus = n;
  $('#focus').value = n;
  all('#ranking [data-select]').forEach((el) =>
    el.classList.toggle('selected', el.dataset.select === n)
  );
  plot();
  if (!s.valid) {
    $('#finding').textContent = nameOf(n) + ' 未通过。' + s.reason;
    $('#metricTable').innerHTML = '';
    $('#metricNote').textContent = '无效批次按 0 分计入汇总，不进入排名与前沿。';
    $('#runtime').textContent = '';
    return;
  }
  const prefix = dominated[n].length
    ? '在所选目标上受 ' + dominated[n].map(nameOf).join('、') + ' 支配。'
    : '位于所选目标的 Pareto 前沿。';
  const suffix = one
    ? '正常 ' + fmt(s.arm_scores.normal) + ' 分，检修 ' + fmt(s.arm_scores.fault) + ' 分。'
    : s.wins +
      ' 批胜出，' +
      s.losses +
      ' 批落后，' +
      (board.batches - s.wins - s.losses) +
      ' 批分差不足 0.01。' +
      s.capped +
      ' 批触发最长等待扣分。';
  $('#finding').innerHTML = '<b>' + nameOf(n) + '</b>　' + prefix + ' ' + suffix;
  const rival = order.find((p) => p !== n && board.scores[p].valid);
  if (!one && rival && s.paired_ci95) {
    const diff = s.score - board.scores[rival].score;
    const line = document.createElement('div');
    line.textContent =
      '与 ' +
      nameOf(rival) +
      ' 配对的分差为 ' +
      sig(diff) +
      '，95% 区间 ' +
      ci(s.paired_ci95[rival]) +
      '。';
    $('#finding').append(line);
  }
  const head = one
    ? ['指标 / 单位', '正常', '检修', '基准混合', '所选混合', '权重', '得分贡献']
    : ['指标 / 单位', '基准均值', '所选均值', '基准贡献', '权重', '得分贡献'];
  const labels = Object.keys(data.metrics);
  const rows = labels.map((k) => {
    const digits = ['deadhead', 'p99_ms'].includes(k) ? 4 : 2;
    const weight = data.model.weights[k],
      pt = s.points[k];
    const bar =
      '<span class="smallbar"><i style="width:' +
      Math.min(100, (pt / weight) * 100) +
      '%"></i></span>' +
      fmt(pt);
    const fields = one
      ? [
          k === 'recovery' ? '—' : fmt(board.runs[n].normal[k], digits),
          fmt(board.runs[n].fault[k], digits),
        ]
      : [];
    return [
      title(k) + ' / ' + unit(k),
      ...fields,
      fmt(value(ref, k), digits),
      fmt(value(s, k), digits),
      ...(one ? [] : [fmt(ref.points[k])]),
      fmt(weight),
      bar,
    ];
  });
  tabulate('#metricTable', head, rows);
  $('#metricNote').textContent = one
    ? '每个工况单独计分后合成。检修恢复项共享，贡献已计入最长等待扣分。'
    : '原始值为分层加权均值。贡献由逐批曲线和最长等待扣分计算，不能用跨批均值直接代入。';
  $('#runtime').textContent = one
    ? ['normal', 'fault']
        .map((a) => {
          const q = board.runs[n][a];
          return (
            (a === 'normal' ? '正常' : '检修') +
            '　送达 ' +
            q.done +
            '/' +
            q.total +
            '，最长等待 ' +
            fmt(q.worst) +
            ' s，系数 ' +
            fmt(s.factors[a], 3) +
            '，同窗电耗 ' +
            fmt(q.common_wh) +
            ' Wh，决策 ' +
            q.calls +
            ' 次，均值 / P99 / 最大 ' +
            [q.mean_ms, q.p99_ms, q.max_ms].map((x) => fmt(x, 4)).join(' / ') +
            ' ms。'
          );
        })
        .join('　')
    : '';
}
function matrix() {
  const rows = Object.entries(data.by_scene).map(([k, b]) => [
    '<button data-filter="scene/' + k + '">' + data.scenes[k] + '</button>',
    b.batches,
    ...order.map((n) => (b.scores[n].valid ? fmt(b.scores[n].score) : '未通过')),
  ]);
  tabulate('#matrix', ['客流', '批次', ...order.map(nameOf)], rows);
  all('#matrix tbody tr').forEach((tr, i) => {
    const b = Object.values(data.by_scene)[i];
    const best = b.scores[b.ranking[0]].score;
    order.forEach((n, j) => {
      if (b.scores[n].valid && best - b.scores[n].score < 0.01)
        tr.cells[j + 2].classList.add('top');
    });
  });
}
function sensitive() {
  const types = {
    frozen: '冻结参数',
    prior: '只用先验',
    half: '数据权重占 50%',
    slope75: '斜率 × 0.75',
    slope125: '斜率 × 1.25',
    equalTime: '消除计时差',
  };
  tabulate(
    '#sensitivity',
    ['全部场景', ...order.map(nameOf)],
    Object.entries(data.sensitivity).map(([k, s]) => [
      types[k],
      ...order.map((n) => fmt(s.scores[n])),
    ])
  );
}
function range(vals) {
  let lo = Math.min(...vals),
    hi = Math.max(...vals);
  const span = Math.max(hi - lo, Math.abs(hi) * 0.05, 1e-6);
  return [Math.max(0, lo - span * 0.15), hi + span * 0.18];
}
function plot() {
  const [x, y] = axes,
    keys = order.filter((k) => board.scores[k].valid);
  const points = keys.map((k) => ({ k, x: board.scores[k].costs[x], y: board.scores[k].costs[y] }));
  const [l, h] = range(points.map((p) => p.x)),
    [bot, top] = range(points.map((p) => p.y));
  const px = (v) => 68 + (445 * (v - l)) / (h - l),
    py = (v) => 275 - (232 * (v - bot)) / (top - bot);
  const single = active === 'live';
  const axisName = (k) => title(k) + (single ? ' / ' + unit(k) : '损失');
  const tick = (v, span) => fmt(v, span < 0.01 ? 5 : span < 1 ? 3 : span < 10 ? 2 : 1);
  let svg =
    '<svg viewBox="0 0 558 332" aria-label="Pareto 散点图，目标越小越好"><text x="68" y="19">' +
    axisName(y) +
    '</text><text x="513" y="324" text-anchor="end">' +
    axisName(x) +
    '</text>';
  for (let i = 0; i <= 4; i++) {
    const xx = l + (i * (h - l)) / 4,
      yy = bot + (i * (top - bot)) / 4;
    svg +=
      '<path stroke="#e2eaf4" d="M68 ' +
      py(yy) +
      'H513M' +
      px(xx) +
      ' 43V275"/><text x="59" y="' +
      (py(yy) + 4) +
      '" text-anchor="end">' +
      tick(yy, top - bot) +
      '</text><text x="' +
      px(xx) +
      '" y="296" text-anchor="middle">' +
      tick(xx, h - l) +
      '</text>';
  }
  const plane = fronts([x, y]);
  const path = points.filter((p) => !plane[p.k].length).sort((a, b) => a.x - b.x);
  if (path.length > 1)
    svg +=
      '<path stroke="#158d80" fill="none" stroke-dasharray="5 4" stroke-width="2" d="M' +
      path.map((p) => px(p.x) + ' ' + py(p.y)).join(' L') +
      '"/>';
  const used = [];
  const packed = [];
  for (const p of points) {
    const group = packed.find((v) => Math.hypot(v.x - px(p.x), v.y - py(p.y)) < 1);
    if (group) group.keys.push(p.k);
    else packed.push({ x: px(p.x), y: py(p.y), keys: [p.k] });
  }
  for (const p of packed) {
    const selected = p.keys.includes(focus),
      key = selected ? focus : p.keys[0];
    const fc = p.keys.some((k) => front.includes(k)) ? '#00826f' : '#8098b5';
    const numbers = p.keys.map((k) => order.indexOf(k) + 1).join('/');
    const t = p.keys.length === 1 ? numbers + ' ' + nameOf(key) : '序号 ' + numbers;
    const len = t.length * (window.innerWidth < 800 ? 15 : 12.5),
      tx = Math.max(68, Math.min(545 - len, p.x > 400 ? p.x - 14 - len : p.x + 12));
    let ty = p.y - 8;
    for (const shift of [-9, 19, -29, 39, -49, 59, -69, 79, -89, 99, -109, 119, -129, 139]) {
      const trial = p.y + shift;
      if (
        trial < 34 ||
        trial > 276 ||
        used.some((u) => Math.abs(trial - u.y) < 20 && tx < u.r + 6 && tx + len > u.x - 6) ||
        packed.some((q) => Math.abs(trial - 4 - q.y) < 9 && tx < q.x + 8 && tx + len > q.x - 8)
      )
        continue;
      ty = trial;
      break;
    }
    used.push({ x: tx, y: ty, r: tx + len });
    svg +=
      '<g class="node" data-select="' +
      key +
      '" tabindex="0" role="button" aria-label="' +
      p.keys.map(nameOf).join('、') +
      '"><title>' +
      p.keys.map(nameOf).join('、') +
      '</title>';
    if (Math.abs(ty - p.y) > 22)
      svg +=
        '<path d="M' +
        p.x +
        ' ' +
        p.y +
        'L' +
        (tx + 8) +
        ' ' +
        (ty - 3) +
        '" stroke="' +
        fc +
        '" opacity=".5"/>';
    if (selected)
      svg += '<circle cx="' + p.x + '" cy="' + p.y + '" r="12" fill="#2563eb" opacity=".14"/>';
    svg +=
      '<circle cx="' +
      p.x +
      '" cy="' +
      p.y +
      '" r="' +
      (selected ? 6.7 : 5.6) +
      '" fill="' +
      fc +
      '" stroke="' +
      (selected ? '#19396f' : '#fff') +
      '" stroke-width="1.6"/><text class="ptName" style="fill:' +
      (selected ? '#154fc6' : '#284668') +
      '" x="' +
      tx +
      '" y="' +
      ty +
      '">' +
      t +
      '</text></g>';
  }
  $('#plot').innerHTML = svg + '</svg>';
  const s = board.scores[focus];
  $('#hover').textContent = s.valid
    ? nameOf(focus) +
      '　' +
      axes
        .map(
          (k) =>
            title(k) + ' ' + fmt(s.costs[k], k === 'p99_ms' ? 4 : 2) + (single ? ' ' + unit(k) : '')
        )
        .join('　')
    : '该策略未通过准入。';
}
function parameters() {
  const m = data.model,
    ciw = data.stability;
  tabulate(
    '#params',
    ['指标', '先验', '纯数据', '冻结分值', '分值 95% 区间', '斜率', '斜率 95% 区间'],
    Object.keys(data.metrics).map((k) => [
      title(k),
      m.prior[k],
      fmt(m.objective[k]),
      fmt(m.weights[k]),
      ci(ciw.weights[k]),
      fmt(m.alpha[k], 3),
      ci(ciw.alpha[k], 3),
    ])
  );
  $('#provenance').textContent =
    '校准数据摘要 ' + m.fit_sha256 + '　独立验证数据摘要 ' + data.test_sha256;
}
function curve() {
  const k = $('#curveChoice').value,
    m = data.model,
    a = m.alpha[k],
    w = m.weights[k],
    pct = Number($('#change').value),
    r = pct / 100;
  let svg = '<svg viewBox="0 0 480 188">';
  for (let j = 0; j <= 4; j++) {
    svg +=
      '<path stroke="#e2eaf4" d="M42 ' +
      (16 + j * 36) +
      'H446M' +
      (42 + j * 101) +
      ' 16V160"/><text x="33" y="' +
      (20 + j * 36) +
      '" text-anchor="end">' +
      (100 - 25 * j) +
      '</text><text x="' +
      (42 + j * 101) +
      '" y="180" text-anchor="middle">' +
      fmt(0.5 * j, 1) +
      '</text>';
  }
  const xy = (v, slope) => [42 + v * 202, 160 - 144 / (1 + Math.pow(v, slope))];
  for (const alpha of [1, a])
    svg +=
      '<polyline stroke="' +
      (alpha === 1 ? '#9bacc3' : '#2161e1') +
      '" stroke-width="2" ' +
      (alpha === 1 ? 'stroke-dasharray="5 4"' : '') +
      ' fill="none" points="' +
      Array.from({ length: 151 }, (_, i) => xy(i / 75, alpha).join(',')).join(' ') +
      '"/>';
  const [x, y] = xy(r, a);
  $('#curve').innerHTML =
    svg +
    '<circle cx="' +
    x +
    '" cy="' +
    y +
    '" r="5.5" fill="#2161e1" stroke="white" stroke-width="2"/></svg>';
  $('#sliderText').textContent = '横轴为加偏移量后的指标比值　' + fmt(r) + ' × 基准';
  $('#curveRead').textContent =
    '纵轴为该项得分百分比。当前为 ' +
    fmt(100 / (1 + r ** a), 1) +
    '%，折合 ' +
    fmt(w / (1 + r ** a)) +
    ' / ' +
    fmt(w) +
    ' 分，未计极端等待扣分。偏移量 ' +
    data.metrics[k][3] +
    ' ' +
    unit(k) +
    '。';
}
function controls() {
  const opts = options(Object.fromEntries(Object.keys(data.metrics).map((k) => [k, title(k)])));
  for (const id of ['xAxis', 'yAxis', 'zAxis']) {
    const el = $('#' + id);
    el.innerHTML = (id === 'zAxis' ? '<option value="">仅二维</option>' : '') + opts;
    el.onchange = () => {
      const ids = ['xAxis', 'yAxis', 'zAxis'];
      const values = ids.map((k) => $('#' + k).value).filter(Boolean);
      if (new Set(values).size !== values.length) {
        const other = ids.find((k) => k !== id && $('#' + k).value === el.value);
        let replacement = axes[ids.indexOf(id)];
        if (!replacement) replacement = Object.keys(data.metrics).find((k) => !values.includes(k));
        $('#' + other).value = replacement;
      }
      redraw();
    };
  }
  function reset() {
    $('#xAxis').value = 'wait';
    $('#yAxis').value = 'energy';
    $('#zAxis').value = 'cvar';
  }
  reset();
  $('#defaultAxes').onclick = () => {
    reset();
    redraw();
  };
  $('#curveChoice').innerHTML = options(
    Object.fromEntries(Object.keys(data.model.alpha).map((k) => [k, title(k)]))
  );
  $('#curveChoice').value = 'energy';
  $('#curveChoice').onchange = curve;
  $('#change').oninput = curve;
  $('#filter').onchange = switchSample;
  $('#focus').onchange = (e) => select(e.target.value);
  document.addEventListener('click', (e) => {
    const el = e.target.closest('[data-select],[data-set],[data-filter]');
    if (!el) return;
    if (el.dataset.set) list(el.dataset.set);
    else if (el.dataset.filter) {
      $('#filter').value = el.dataset.filter;
      switchSample();
      window.scrollTo(0, 0);
    } else select(el.dataset.select);
  });
  $('#plot').addEventListener('keydown', (e) => {
    if ((e.key === 'Enter' || e.key === ' ') && e.target.dataset.select) {
      e.preventDefault();
      select(e.target.dataset.select);
    }
  });
  $('#export').onclick = () => {
    const csv = [
      [
        '范围',
        '算法',
        '有效',
        '总分',
        '相对参照',
        '前沿',
        '支配者',
        ...axes.map((k) => title(k) + (active === 'live' ? ' / ' + unit(k) : '损失')),
      ],
      ...order.map((n) => {
        const s = board.scores[n];
        return [
          active === 'live' ? board.signature : active + ' ' + $('#filter').value,
          nameOf(n),
          s.valid,
          s.score,
          s.score - board.scores[BASE].score,
          front.includes(n),
          (dominated[n] || []).map(nameOf).join('、'),
          ...axes.map((k) => s.costs[k] ?? ''),
        ];
      }),
    ];
    const a = document.createElement('a');
    a.download = 'OpenLiftLab-v2-Pareto.csv';
    a.href = URL.createObjectURL(
      new Blob(['\ufeff' + csv.map((row) => row.join(',')).join('\r\n')], {
        type: 'text/csv;charset=utf-8',
      })
    );
    a.click();
    setTimeout(() => URL.revokeObjectURL(a.href), 1500);
  };
  parameters();
  curve();
}
function setScene() {
  const sc = $('#scene').value;
  const logged = ['csv', 's16'].includes(sc);
  for (const k of ['count', 'duration']) $('#' + k).disabled = logged;
  $('#seed').disabled = sc === 'csv';
  show('#upload', sc === 'csv');
  if (sc === 's16') {
    $('#cars').value = 3;
    $('#floors').value = 9;
    $('#count').value = 939;
    $('#duration').value = 31500;
    $('#start').value = 1;
  } else if ($('#duration').value === '31500') {
    $('#count').value = 120;
    $('#duration').value = 360;
  }
  $('#sourceHint').textContent =
    {
      s16: '选用此项将从 GitHub 读取 S16 调查，按分时记录重建 939 人，不代表逐人实测。',
      csv: '导入文件只在本机使用。请先移除身份字段。',
      stress: '实际人数为输入的 140%，时长为输入的 65%。',
      lunch: '以约三分之一楼高的楼层为餐厅，先集中前往，再集中离开。',
    }[sc] || '相同输入编号代表相同的设备配置和完整客流。首客到达后 1 号梯在检修工况下停用 60 秒。';
}
async function poll() {
  const job = await request('/api/v2/job');
  const busy = job.state === 'running';
  show('#progress2', busy);
  $('#run').disabled = busy;
  if (busy) {
    $('#message').textContent = job.stage;
    setTimeout(() => poll().catch(problem), 400);
    return;
  }
  if (job.state === 'error') {
    problem(job.stage);
    return;
  }
  if (job.state === 'done') {
    live = job.result;
    show('#liveTab', true);
    show('#lab2', false);
    list('live');
  }
}
async function submit(e) {
  e.preventDefault();
  const num = (k) => Number($('#' + k).value);
  const building = Object.fromEntries(
    ['cars', 'floors', 'capacity', 'speed', 'accel', 'height', 'door_time', 'dwell', 'start'].map(
      (k) => [k, num(k)]
    )
  );
  const spec = {
    building,
    scene: $('#scene').value,
    count: num('count'),
    duration: num('duration'),
    seed: num('seed'),
  };
  if (spec.scene === 'csv') {
    const f = $('#csv').files[0];
    if (!f || f.size > 3400000) throw Error('请选择不超过 3.4 MB 的 UTF-8 CSV');
    spec.csv = await f.text();
  }
  const policies = all('#methods input:checked').map((el) => el.value);
  if (policies.length < 2) throw Error('请至少选择一个参评算法');
  $('#run').disabled = true;
  try {
    await request('/api/v2/run', { spec, policies });
    show('#liveTab', false);
    show('#download', false);
    if (active === 'live') list('published');
    await poll();
  } catch (err) {
    $('#run').disabled = false;
    throw err;
  }
}
async function init() {
  data = offline ? window.OPENLIFT_STUDY : await request('/api/v2/validation');
  controls();
  list();
  show('#dashboard', true);
  if (offline) {
    show('#newBatch', false);
    $('#modeText').textContent = '离线验证报告';
    const presentation = data.presentation || {};
    $('#csvAll').href =
      presentation.csv ||
      'https://github.com/wxyAlkl/OpenLiftLab/blob/v2.0.1/study/measurements.csv';
    if (presentation.title) {
      document.title = presentation.title;
      $('h1').textContent = presentation.title;
      $('[data-set="published"]').textContent = '验证结果';
    }
    if (presentation.brand) {
      $('.brand').textContent = presentation.brand;
      $('#modeText').textContent = '独立对照报告';
      $('footer span').textContent = '使用 OpenLiftLab 2.0 评测标准';
    }
    if (presentation.project) {
      $('footer a').href = presentation.project;
      $('footer a').textContent = '项目与复现材料 ↗';
    }
    $('nav').hidden = true;
    $('.brand').href = presentation.project || 'https://github.com/wxyAlkl/OpenLiftLab';
    return;
  }
  const meta = await request('/api/meta');
  const names = Object.keys(data.overall.scores);
  if (meta.policies.custom) names.push('custom');
  $('#methods').innerHTML = names
    .map(
      (n) =>
        '<label><input type="checkbox" value="' +
        n +
        '" ' +
        (n === BASE
          ? 'checked disabled'
          : n === 'relay' || n === 'nearest' || n === 'custom'
            ? 'checked'
            : '') +
        '>' +
        nameOf(n) +
        '</label>'
    )
    .join('');
  if (meta.policies.custom)
    $('#customHint').textContent = '已注册自定义进程。其决策延迟包含进程通信。';
  $('#newBatch').onclick = () => {
    const el = $('#lab2');
    el.hidden = !el.hidden;
    if (!el.hidden) el.scrollIntoView({ block: 'nearest' });
  };
  $('#hideForm').onclick = () => show('#lab2', false);
  $('#scene').onchange = setScene;
  setScene();
  $('#lab2').onsubmit = (e) => submit(e).catch(problem);
  $('#cancel').onclick = () => request('/api/v2/cancel', {}).catch(problem);
  await poll();
}
init().catch(problem);
