/* ---------- internal view: the Claude dashboard itself, run on a snapshot ---------- */
const FULL_D3 = 'https://cdnjs.cloudflare.com/ajax/libs/d3/7.9.0/d3.min.js';
const FULL_TOKENS = `
:root{color-scheme:light;--color-bg:#f0f5fa;--color-panel:#ffffff;--color-fg:#0f2233;--color-fg-muted:#5a6d80;--color-border-line:#d8e2ec;
--color-ok:#006300;--color-warn:#734500;--color-bad:#8e2626;
--cds-gap-xs:4px;--cds-gap-sm:8px;--cds-gap-md:12px;--cds-gap-lg:16px;--cds-pad-sm:8px;--cds-pad-md:12px;--cds-pad-lg:16px;--cds-pad-xl:24px;
--cds-radius:10px;--cds-font-size-caption:12px;--cds-font-size-body:14px;--cds-font-size-heading:16px;--cds-font-size-title:22px;--cds-font-weight-medium:600;
--cds-surface-popover:#ffffff;--cds-border:#d8e2ec;--cds-shadow-popover:0 8px 24px rgba(15,34,51,.16);--cds-text-secondary:#5a6d80;
--cds-chart-grid:rgba(15,34,51,.08);--cds-chart-axis:rgba(15,34,51,.3);--cds-chart-reference:rgba(15,34,51,.45);
--font-anthropic-sans:-apple-system,BlinkMacSystemFont,"PingFang SC","Hiragino Sans GB","Microsoft YaHei","Noto Sans CJK SC","Segoe UI",sans-serif;
--font-anthropic-serif:Georgia,"Songti SC","Noto Serif CJK SC","Times New Roman",serif}
@media (prefers-color-scheme:dark){:root{color-scheme:dark;--color-bg:#0b1219;--color-panel:#15202b;--color-fg:#f0efec;--color-fg-muted:#9aa3ad;--color-border-line:#2a3642;
--color-ok:#0ca30c;--color-warn:#db9300;--color-bad:#ec7e7e;--cds-surface-popover:#15202b;--cds-border:#2a3642;--cds-text-secondary:#9aa3ad;
--cds-chart-grid:rgba(240,239,236,.08);--cds-chart-axis:rgba(240,239,236,.3);--cds-chart-reference:rgba(240,239,236,.45)}}
html,body{margin:0;background:var(--color-bg);color:var(--color-fg);font-family:var(--font-anthropic-sans)}
[hidden]{display:none !important}
.rl-page{max-width:1280px;margin:0 auto;padding:16px 16px 48px;box-sizing:border-box}
.rl-top{display:flex;align-items:center;justify-content:space-between;gap:12px;font-size:12px;color:var(--color-fg-muted);margin:0 2px 10px}
.rl-top b{color:var(--color-fg);font-weight:600}
.rl-top button{font:inherit;font-size:12px;border:1px solid var(--color-border-line);background:var(--color-panel);color:var(--color-fg-muted);border-radius:999px;padding:4px 12px;cursor:pointer}
.dash-skeleton{color:transparent !important;border-radius:6px;background:linear-gradient(90deg,var(--cds-chart-grid),var(--color-border-line),var(--cds-chart-grid));background-size:200% 100%;animation:rlsk 1.2s linear infinite}
@keyframes rlsk{to{background-position:-200% 0}}
.dash-select{font:inherit;font-size:var(--cds-font-size-body);padding:6px 10px;border:1px solid var(--color-border-line);border-radius:8px;background:var(--color-bg);color:var(--color-fg);max-width:100%}
`;
// view-only: hide every control that changes the ad account or saved settings
const FULL_READONLY = `
.tk-actcell,#tbl-campaigns thead th:last-child,#tbl-adgroups thead th:last-child,.tk-refresh-status,.tk-savebar,#post-cards details,.tk-poprow,#tk-actdlg,.tk-actpanelrow{display:none !important}
#tbl-targets input{pointer-events:none;border-color:transparent;background:transparent;color:inherit}
`;
const FULL_COLORS = ['#1d4e89', '#2a78d6', '#1b9aaa', '#62b6e6', '#7fd1ae', '#7a4fb8', '#7a8b99', '#d9c8a0'];

function fullLoadScript(src) {
  return new Promise((ok, no) => { const s = document.createElement('script'); s.src = src; s.onload = ok; s.onerror = () => no(new Error('无法加载 ' + src)); document.head.append(s); });
}
function fullRun(code) { const s = document.createElement('script'); s.textContent = code; document.body.append(s); }

function fullInstallDash(P) {
  const A = P.answers || {}; const ST = P.stores || {};
  const loaders = {}; const calcs = {}; const draws = {}; const onData = [];
  const ds = {}; const memo = new Map(); let cmemo = new Map();
  let params = {}; let started = false; let pending = false;
  const DATASETS = ['accounts', 'campaigns', 'daily', 'mtd', 'ads', 'hourly', 'age', 'country', 'st_campaigns', 'st_adgroups', 'st_ads', 'videos', 'identities',
    'organic', 'posts_e', 'posts_b', 'posts_s', 'yt_daily', 'yt_channels', 'yt_videos', 'yt_posts', 'fb_daily', 'fb_posts', 'fb_posts_all', 'tt_comments', 'targets', 'actionlog', 'comments', 'mkt_calendar'];
  const keyOf = (id, p) => {
    if (['campaigns', 'ads', 'age', 'country'].includes(id)) return id + '__' + p.start + '__' + p.end;
    if (id === 'mtd') return 'mtd__' + p.month_start + '__' + p.end;
    if (id === 'hourly') return 'hourly__' + p.end;
    return id;
  };
  const clone = (x) => JSON.parse(JSON.stringify(x));
  async function loadRaw(id, key) {
    if (id === 'targets' || id === 'mkt_calendar') { const v = ST[id]; return Array.isArray(v) ? clone(v) : (v && Array.isArray(v.rows) ? clone(v.rows) : []); }
    if (id === 'actionlog' || id === 'comments') return [];
    const L = loaders[id]; if (!L) throw new Error('没有 ' + id + ' 的读取方法');
    let ans; let pages = null;
    if (/^posts_/.test(id)) {
      pages = []; for (let i = 1; A[id + '.' + i]; i++) pages.push(clone(A[id + '.' + i]));
      if (!pages.length) throw new Error('快照里没有这份数据');
      ans = pages.shift();
    } else {
      if (!A[key]) throw new Error(/__/.test(key) ? '在线版只存了今天、昨天、近 7 / 14 / 30 天和本月的数据' : '快照里没有这份数据');
      ans = clone(A[key]);
    }
    const call = async () => (pages ? (pages.length ? pages.shift() : { code: 0, data: { video_list: [], has_more: false } }) : clone(A[key]));
    const res = await L.fn({ answer: ans, call, args: { params: {} } });
    return (res && res.rows) || [];
  }
  function want(id, p) {
    const key = keyOf(id, p);
    if (!memo.has(key)) memo.set(key, loadRaw(id, key).then((rows) => ({ status: 'ok', data: rows }), (e) => ({ status: 'error', error: String(e && e.message || e) })));
    return memo.get(key).then((r) => {
      if (r.status === 'ok' && (id === 'daily' || id === 'organic')) return { status: 'ok', data: r.data.filter((x) => x.date >= p.trend_start && x.date <= p.end) };
      return r;
    });
  }
  function data(id) {
    if (calcs[id]) {
      if (cmemo.has(id)) return cmemo.get(id);
      const c = calcs[id]; const ins = (c.inputs || []).map(data); let r;
      if (ins.some((x) => x.status === 'error')) r = { status: 'error', data: null };
      else if (ins.some((x) => x.status !== 'ok')) r = { status: 'loading', data: null };
      else { try { r = { status: 'ok', data: c.fn(...ins.map((x) => x.data)) }; } catch (e) { console.error('calc', id, e); r = { status: 'error', data: null }; } }
      cmemo.set(id, r); return r;
    }
    return ds[id] || { status: 'loading', data: null };
  }
  function runDraw(name) {
    const fn = draws[name]; if (!fn) return;
    document.querySelectorAll('[data-draw="' + name + '"]').forEach((el) => { try { fn(el); } catch (e) { console.error('draw', name, e); } });
  }
  function redraw() {
    cmemo = new Map();
    Object.keys(draws).forEach(runDraw);
    onData.forEach((f) => { try { f(); } catch (e) { console.error(e); } });
  }
  async function refresh() {
    pending = false; const p = Object.assign({}, params);
    let any = false;
    const jobs = DATASETS.map((id) => {
      const key = keyOf(id, p);
      if (!memo.has(key)) { ds[id] = { status: 'loading', data: null }; any = true; }
      return want(id, p).then((r) => { if (JSON.stringify(params) === JSON.stringify(p)) ds[id] = r; });
    });
    if (any) redraw();
    await Promise.all(jobs);
    redraw();
  }
  const schedule = () => { if (!started || pending) return; pending = true; setTimeout(refresh, 0); };
  window.claude = { use: async () => null };
  window.dash = {
    colors: FULL_COLORS.slice(),
    loader: (id, def) => { loaders[id] = def; },
    calc: (id, def) => { calcs[id] = def; },
    draw: (name, fn) => { if (typeof fn === 'function') { draws[name] = fn; if (started) runDraw(name); } else if (started) runDraw(name); },
    data,
    params: () => Object.assign({}, params),
    setParams: (o) => { params = Object.assign({}, params, o || {}); schedule(); },
    onData: (f) => { onData.push(f); },
    refresh: () => {},
    setLink: (name) => { try { history.replaceState(null, '', '#' + name); } catch (e) { /* ignore */ } },
    _start: () => { started = true; refresh(); }
  };
}

async function startFull(P) {
  document.querySelectorAll('style,link[rel=stylesheet]').forEach((n) => n.remove());
  document.body.removeAttribute('class'); document.body.replaceChildren();
  document.title = 'Raylion · TK ads dashboard';
  const st = document.createElement('style'); st.textContent = FULL_TOKENS + P.app.css + FULL_READONLY; document.head.append(st);
  const page = document.createElement('div'); page.className = 'rl-page';
  const top = document.createElement('div'); top.className = 'rl-top';
  const info = document.createElement('span');
  info.append('Raylion 内部看板 · 只读 · 数据更新于 ', Object.assign(document.createElement('b'), { textContent: P.gen }), '（北京时间，每天 9、13、17、21 点更新）');
  const out = document.createElement('button'); out.type = 'button'; out.textContent = '退出';
  out.onclick = () => { try { localStorage.removeItem(KEY); } catch (e) { /* ignore */ } location.hash = ''; location.reload(); };
  top.append(info, out);
  const body = document.createElement('div');
  body.innerHTML = P.app.html.replace(/<script\b[^>]*>[\s\S]*?<\/script>/gi, '').replace(/<link\b[^>]*>/gi, '').replace(/<meta\b[^>]*>/gi, '');
  page.append(top, body); document.body.append(page);
  try { await fullLoadScript(FULL_D3); } catch (e) { info.textContent = '图表组件没有加载成功，请检查网络后刷新。'; return; }
  fullInstallDash(P);
  const [dataJs, actJs, drawJs, uiJs] = P.app.js;
  fullRun(dataJs);
  window.tkToday = () => P.today;
  dash.setParams({ start: P.today, end: P.today, trend_start: window.tkAdd(P.today, -13), month_start: P.today.slice(0, 8) + '01' });
  fullRun(actJs);
  fullRun(drawJs);
  dash.draw('fresh', (el) => { el.textContent = '数据截至 ' + P.gen; el.title = '在线版是定时快照：每天北京时间 9、13、17、21 点更新。'; });
  fullRun(uiJs);
  dash._start();
}
