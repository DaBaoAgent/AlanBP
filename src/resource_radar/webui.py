"""Static CSS/JS assets embedded into the generated site (no build step, no CDN)."""

STYLE = r"""
:root {
  --bg: #f6f7fb; --panel: #ffffff; --text: #18202f; --muted: #5b6475;
  --line: #e2e6ef; --accent: #2563eb; --accent-soft: #e8efff;
  --ok: #15803d; --ok-bg: #dcfce7; --dead: #b91c1c; --dead-bg: #fee2e2;
  --unknown: #64748b; --unknown-bg: #e2e8f0; --shadow: 0 1px 2px rgba(16, 24, 40, .06), 0 4px 12px rgba(16, 24, 40, .05);
}
@media (prefers-color-scheme: dark) {
  :root {
    --bg: #0f1420; --panel: #171e2e; --text: #e6ebf5; --muted: #98a3b8;
    --line: #273146; --accent: #7aa7ff; --accent-soft: #1c2b4d;
    --ok: #86efac; --ok-bg: #12351f; --dead: #fca5a5; --dead-bg: #3f1717;
    --unknown: #cbd5e1; --unknown-bg: #2a3448; --shadow: none;
  }
  .badge.score { background: #4a3712; color: #fcd34d; }
}
* { box-sizing: border-box; }
html { -webkit-text-size-adjust: 100%; }
body { margin: 0; background: var(--bg); color: var(--text); font: 15px/1.65 -apple-system, BlinkMacSystemFont, "Segoe UI", "PingFang SC", "Microsoft YaHei", "Noto Sans SC", sans-serif; }
a { color: var(--accent); text-decoration: none; }
a:hover { text-decoration: underline; }
.wrap { max-width: 1080px; margin: 0 auto; padding: 0 18px; }
.top { background: var(--panel); border-bottom: 1px solid var(--line); position: sticky; top: 0; z-index: 5; }
.top .wrap { display: flex; align-items: center; justify-content: space-between; height: 56px; gap: 12px; }
.brand { font-weight: 700; font-size: 17px; color: var(--text); letter-spacing: .2px; white-space: nowrap; }
.brand span { color: var(--muted); font-weight: 500; font-size: 13px; margin-left: 4px; }
nav { display: flex; gap: 14px; font-size: 14px; flex-wrap: wrap; }
nav a { color: var(--muted); }
nav a:hover, nav a.active { color: var(--accent); text-decoration: none; }
main { padding: 22px 0 48px; }
.hero { padding: 26px 0 10px; }
.hero h1 { margin: 0 0 6px; font-size: clamp(22px, 3.4vw, 32px); line-height: 1.25; }
.hero p { margin: 0; color: var(--muted); }
.chips { display: flex; flex-wrap: wrap; gap: 8px; margin-top: 14px; }
.chip { background: var(--panel); border: 1px solid var(--line); border-radius: 999px; padding: 3px 11px; font-size: 12.5px; color: var(--muted); }
.chip b { color: var(--text); font-weight: 600; }
.panel { background: var(--panel); border: 1px solid var(--line); border-radius: 14px; box-shadow: var(--shadow); padding: 16px; }
.searchbar { position: sticky; top: 56px; z-index: 4; margin: 16px 0 12px; }
.searchbar form { display: flex; gap: 8px; }
input[type="search"], select { font: inherit; color: var(--text); background: var(--bg); border: 1px solid var(--line); border-radius: 10px; padding: 9px 11px; }
input[type="search"] { flex: 1; min-width: 0; }
input[type="search"]:focus, select:focus { outline: 2px solid var(--accent); outline-offset: 1px; border-color: transparent; }
button { font: inherit; cursor: pointer; border: 0; border-radius: 10px; padding: 9px 16px; background: var(--accent); color: #fff; font-weight: 600; }
button:hover { filter: brightness(1.06); }
.filters { display: grid; grid-template-columns: repeat(4, minmax(0, 1fr)); gap: 8px; margin-top: 10px; }
.filters label { display: flex; flex-direction: column; gap: 4px; font-size: 12px; color: var(--muted); }
.filters select { width: 100%; padding: 7px 9px; }
.statline { display: flex; justify-content: space-between; align-items: baseline; gap: 12px; margin: 14px 2px 10px; color: var(--muted); font-size: 13px; flex-wrap: wrap; }
.statline strong { color: var(--text); }
.card { background: var(--panel); border: 1px solid var(--line); border-radius: 12px; padding: 13px 15px; margin-bottom: 10px; box-shadow: var(--shadow); }
.card h3 { margin: 0 0 4px; font-size: 16px; line-height: 1.4; display: flex; flex-wrap: wrap; align-items: center; gap: 6px; }
.card h3 a { color: var(--text); }
.card h3 a:hover { color: var(--accent); }
.card .desc { margin: 0 0 8px; color: var(--muted); font-size: 13.5px; word-break: break-word; }
.meta { display: flex; flex-wrap: wrap; gap: 6px 10px; font-size: 12.5px; color: var(--muted); align-items: center; }
.badge { display: inline-block; border-radius: 999px; padding: 1px 8px; font-size: 12px; background: var(--accent-soft); color: var(--accent); white-space: nowrap; font-weight: 500; }
.badge.ok { background: var(--ok-bg); color: var(--ok); }
.badge.dead { background: var(--dead-bg); color: var(--dead); }
.badge.unknown { background: var(--unknown-bg); color: var(--unknown); }
.badge.plain { background: transparent; border: 1px solid var(--line); color: var(--muted); }
.badge.score { background: #fef3c7; color: #92400e; }
.badge.reported_broken { background: var(--dead-bg); color: var(--dead); }
.actions { display: flex; flex-wrap: wrap; gap: 8px; margin: 10px 0 4px; }
.btn-ghost { display: inline-block; background: var(--panel); border: 1px solid var(--line); border-radius: 10px; padding: 6px 12px; font-size: 13px; color: var(--accent); }
.btn-ghost:hover { border-color: var(--accent); text-decoration: none; }
.hero-links { margin-top: 10px; font-size: 13.5px; }
.stars { color: #b45309; }
#more { display: block; margin: 14px auto 0; background: var(--panel); color: var(--accent); border: 1px solid var(--line); }
.empty { text-align: center; color: var(--muted); padding: 36px 12px; }
.grid { display: grid; grid-template-columns: repeat(auto-fill, minmax(230px, 1fr)); gap: 12px; margin-top: 14px; }
.tile { display: block; background: var(--panel); border: 1px solid var(--line); border-radius: 12px; padding: 14px; color: var(--text); box-shadow: var(--shadow); }
.tile:hover { border-color: var(--accent); text-decoration: none; }
.tile strong { display: block; font-size: 15px; margin-bottom: 2px; }
.tile span { color: var(--muted); font-size: 12.5px; }
.tile .count { float: right; color: var(--accent); font-variant-numeric: tabular-nums; }
.crumbs { font-size: 13px; color: var(--muted); margin-bottom: 8px; }
.detail h1 { font-size: clamp(21px, 3vw, 28px); margin: 4px 0 8px; line-height: 1.3; }
.detail .url { display: inline-block; max-width: 100%; word-break: break-all; margin-bottom: 12px; }
.detail .desc { color: var(--muted); margin: 0 0 14px; }
.facts { display: grid; grid-template-columns: repeat(auto-fill, minmax(200px, 1fr)); gap: 10px; margin: 14px 0; }
.fact { background: var(--panel); border: 1px solid var(--line); border-radius: 10px; padding: 9px 12px; }
.fact span { display: block; font-size: 12px; color: var(--muted); }
.fact b { font-weight: 600; word-break: break-word; }
table { width: 100%; border-collapse: collapse; background: var(--panel); border: 1px solid var(--line); border-radius: 12px; overflow: hidden; font-size: 13.5px; }
th, td { text-align: left; padding: 8px 11px; border-bottom: 1px solid var(--line); vertical-align: top; word-break: break-word; }
th { background: var(--bg); font-weight: 600; color: var(--muted); font-size: 12.5px; }
tr:last-child td { border-bottom: 0; }
.list { margin-top: 12px; }
.list .row { display: block; background: var(--panel); border: 1px solid var(--line); border-radius: 10px; padding: 10px 13px; margin-bottom: 8px; color: var(--text); box-shadow: var(--shadow); }
.list .row:hover { border-color: var(--accent); text-decoration: none; }
.list .row strong { font-weight: 600; }
.list .row p { margin: 2px 0 4px; color: var(--muted); font-size: 13px; }
.note { color: var(--muted); font-size: 12.5px; margin-top: 22px; }
footer { border-top: 1px solid var(--line); padding: 18px 0 30px; color: var(--muted); font-size: 12.5px; }
@media (max-width: 720px) {
  .filters { grid-template-columns: repeat(2, minmax(0, 1fr)); }
  .searchbar { position: static; }
  .top .wrap { height: auto; padding: 10px 18px; flex-wrap: wrap; }
  .brand span { display: none; }
  .facts { grid-template-columns: 1fr 1fr; }
  th:nth-child(3), td:nth-child(3) { display: none; }
}
"""

APP_JS = r"""
(function () {
  'use strict';
  var PAGE = 40;
  var state = { query: '', category: '', source: '', status: '', sort: 'relevance', shown: 0, matches: [] };
  var meta = null, items = [], hay = [], sourceIds = {};
  var $ = function (id) { return document.getElementById(id); };
  function esc(s) {
    return String(s == null ? '' : s).replace(/[&<>"']/g, function (c) {
      return { '&': '&amp;', '<': '&lt;', '>': '&gt;', '"': '&quot;', "'": '&#39;' }[c];
    });
  }
  function fmtNum(n) { return n == null ? '—' : Number(n).toLocaleString('zh-CN'); }
  function fmtDate(ts) { if (!ts) return ''; try { return new Date(Number(ts) * 1000).toISOString().slice(0, 10); } catch (e) { return ''; } }
  function host(url) { try { return new URL(url).hostname.replace(/^www\./, ''); } catch (e) { return url; } }
  function catLabel(key) { var c = meta.categories.find(function (x) { return x.key === key; }); return c ? c.label : key; }
  function srcLabel(idx) { var s = meta.sources[idx]; return s ? s.label : ''; }

  function fillSelects() {
    var cat = $('f-category'), src = $('f-source'), st = $('f-status');
    meta.categories.forEach(function (c) {
      var o = document.createElement('option'); o.value = c.key; o.textContent = c.label + '（' + fmtNum(c.count) + '）'; cat.appendChild(o);
    });
    meta.sources.forEach(function (s, i) {
      sourceIds[s.key] = i;
      if (!s.count) return;
      var o = document.createElement('option'); o.value = s.key; o.textContent = s.label + '（' + fmtNum(s.count) + '）'; src.appendChild(o);
    });
    st.innerHTML = '<option value="">全部状态</option><option value="ok">可访问</option><option value="unknown">未检查</option><option value="dead">疑似失效</option><option value="reported_broken">被举报失效</option>';
  }

  function applyUrl() {
    var p = new URLSearchParams(location.search);
    state.query = p.get('q') || '';
    state.category = p.get('category') || '';
    state.source = p.get('source') || '';
    state.status = p.get('status') || '';
    state.sort = p.get('sort') || 'relevance';
    $('q').value = state.query;
    $('f-category').value = state.category;
    $('f-source').value = state.source;
    $('f-status').value = state.status;
    $('f-sort').value = state.sort;
  }

  function syncUrl() {
    var p = new URLSearchParams();
    if (state.query) p.set('q', state.query);
    if (state.category) p.set('category', state.category);
    if (state.source) p.set('source', state.source);
    if (state.status) p.set('status', state.status);
    if (state.sort && state.sort !== 'relevance') p.set('sort', state.sort);
    var qs = p.toString();
    history.replaceState(null, '', qs ? '?' + qs : location.pathname);
  }

  function loadShards() {
    var shards = meta.shards || [];
    var done = 0;
    $('status').textContent = '正在加载索引 0/' + shards.length + ' …';
    shards.forEach(function (name, idx) {
      fetch('data/' + name, { cache: 'force-cache' }).then(function (r) { return r.json(); }).then(function (data) {
        items[idx] = data.rows;
        done += 1;
        if (done < shards.length) $('status').textContent = '正在加载索引 ' + done + '/' + shards.length + ' …';
        if (done === shards.length) finishLoad();
      }).catch(function () {
        $('status').textContent = '分片 ' + name + ' 加载失败，请刷新重试';
      });
    });
  }

  function finishLoad() {
    var flat = [];
    for (var s = 0; s < items.length; s++) {
      var chunk = items[s] || [];
      for (var i = 0; i < chunk.length; i++) flat.push(chunk[i]);
    }
    items = flat;
    hay = new Array(items.length);
    for (var k = 0; k < items.length; k++) {
      var r = items[k];
      var srcs = '';
      var arr = r[5] || [];
      for (var j = 0; j < arr.length; j++) srcs += ' ' + (meta.sources[arr[j]] ? meta.sources[arr[j]].key : '');
      hay[k] = ((r[1] || '') + ' ' + (r[2] || '') + ' ' + (r[4] || '') + ' ' + (r[3] || '') + srcs).toLowerCase().replace(/\s+/g, '');
    }
    $('status').textContent = '索引就绪，共 ' + fmtNum(items.length) + ' 条资源';
    run();
  }

  function search() {
    var q = state.query.toLowerCase().replace(/\s+/g, '');
    var tokens = (state.query.toLowerCase().match(/[a-z0-9][a-z0-9+#.\-]*|[\u4e00-\u9fff]+/g) || []);
    var srcIdx = state.source ? sourceIds[state.source] : -1;
    var out = [];
    for (var i = 0; i < items.length; i++) {
      var r = items[i];
      if (state.category && r[4] !== state.category) continue;
      if (state.status && r[6] !== state.status) continue;
      if (srcIdx >= 0 && (r[5] || []).indexOf(srcIdx) < 0) continue;
      var score = 0;
      if (tokens.length && hay[i].indexOf(tokens[0]) < 0) continue;
      var ok = true;
      for (var t = 0; t < tokens.length; t++) {
        if (hay[i].indexOf(tokens[t]) < 0) { ok = false; break; }
        if ((r[1] || '').toLowerCase().replace(/\s+/g, '').indexOf(tokens[t]) >= 0) score += 4; else score += 1;
      }
      if (!ok) continue;
      if (q) {
        var titleFlat = (r[1] || '').toLowerCase().replace(/\s+/g, '');
        if (titleFlat.indexOf(q) >= 0) score += 8; else if (hay[i].indexOf(q) >= 0) score += 3;
      }
      score += 2 * Math.min((r[5] || []).length - 1, 3);
      if (r[6] === 'dead') score -= 6;
      out.push({ row: r, i: i, score: score });
    }
    var sort = state.sort;
    out.sort(function (a, b) {
      if (sort === 'score') return ((b.row[14] || 0) - (a.row[14] || 0)) || (b.score - a.score) || (b.row[1] || '').localeCompare(a.row[1] || '', 'zh-CN');
      if (sort === 'stars') return ((b.row[7] == null ? -1 : b.row[7]) - (a.row[7] == null ? -1 : a.row[7])) || (b.score - a.score) || (b.row[1] || '').localeCompare(a.row[1] || '', 'zh-CN');
      if (sort === 'sources') return ((b.row[5] || []).length - (a.row[5] || []).length) || (b.score - a.score) || (b.row[1] || '').localeCompare(a.row[1] || '', 'zh-CN');
      if (sort === 'title') return (a.row[1] || '').localeCompare(b.row[1] || '', 'zh-CN') || (b.score - a.score);
      return ((b.score * 4 + (b.row[14] || 0)) - (a.score * 4 + (a.row[14] || 0))) || (b.row[1] || '').localeCompare(a.row[1] || '', 'zh-CN');
    });
    return out;
  }

  function card(item) {
    var r = item.row;
    var id = esc(r[0]);
    var cat = esc(r[4]);
    var status = r[6] || 'unknown';
    var statusLabel = status === 'ok' ? '可访问' : status === 'dead' ? '疑似失效' : status === 'reported_broken' ? '被举报失效' : '未检查';
    var srcs = (r[5] || []).map(function (idx) {
      var s = meta.sources[idx];
      return s ? '<a class="badge plain" href="src/' + esc(s.key) + '.html" data-src="' + idx + '">' + esc(s.label) + '</a>' : '';
    }).join(' ');
    var stars = r[7] == null ? '' : '<span class="stars">★ ' + fmtNum(r[7]) + '</span>';
    var license = r[8] ? '<span>协议 ' + esc(r[8]) + '</span>' : '';
    var free = r[10] ? '<span>' + esc(r[10]) + '</span>' : '';
    var checked = r[12] ? '<span>检查于 ' + esc(fmtDate(r[12])) + '</span>' : '';
    var quality = r[14] ? '<span class="badge score">评分 ' + esc(r[14]) + '</span>' : '';
    return '<article class="card">' +
      '<h3><a href="r/' + id + '.html">' + esc(r[1]) + '</a>' +
      '<a class="badge" href="cat/' + cat + '.html">' + esc(catLabel(r[4])) + '</a>' +
      '<span class="badge ' + esc(status) + '">' + statusLabel + '</span>' + quality + '</h3>' +
      (r[2] ? '<p class="desc">' + esc(r[2]) + '</p>' : '') +
      '<div class="meta"><span>' + esc(host(r[3])) + '</span>' + stars + license + free + srcs + checked + '</div>' +
      '</article>';
  }

  function render(more) {
    var box = $('results');
    var start = more ? state.shown : 0;
    var end = Math.min(state.matches.length, start + PAGE);
    var html = '';
    for (var k = start; k < end; k++) html += card(state.matches[k]);
    if (more) box.insertAdjacentHTML('beforeend', html);
    else box.innerHTML = html || '<div class="empty panel">没有匹配的资源。换个关键词，或放宽筛选条件试试。</div>';
    state.shown = end;
    var rest = state.matches.length - state.shown;
    $('more').hidden = rest <= 0;
    $('more').textContent = '加载更多（还有 ' + fmtNum(rest) + ' 条）';
    $('count').innerHTML = '匹配 <strong>' + fmtNum(state.matches.length) + '</strong> 条（共 ' + fmtNum(items.length) + ' 条索引）';
  }

  var timer = null;
  function schedule() {
    clearTimeout(timer);
    timer = setTimeout(run, 110);
  }
  function run() {
    if (!meta) return;
    state.query = $('q').value.trim();
    state.category = $('f-category').value;
    state.source = $('f-source').value;
    state.status = $('f-status').value;
    state.sort = $('f-sort').value;
    syncUrl();
    if (!hay.length) { $('count').textContent = '索引加载中…'; return; }
    state.matches = search();
    render(false);
    window.scrollTo({ top: 0, behavior: 'instant' in window ? 'instant' : 'auto' });
  }

  function boot() {
    fetch('data/meta.json').then(function (r) { return r.json(); }).then(function (data) {
      meta = data;
      fillSelects();
      applyUrl();
      $('hero-stats').innerHTML =
        '<span class="chip">资源 <b>' + fmtNum(meta.resources) + '</b></span>' +
        '<span class="chip">来源 <b>' + fmtNum(meta.sources.length) + '</b></span>' +
        '<span class="chip">分类 <b>' + fmtNum(meta.categories.length) + '</b></span>' +
        '<span class="chip">已探活 <b>' + fmtNum(meta.checked || 0) + '</b>' +
        (meta.last_checked ? ' · 最近 ' + esc(fmtDate(meta.last_checked)) : '') + '</span>' +
        '<span class="chip">平均质量分 <b>' + (meta.avg_score == null ? '—' : esc(meta.avg_score)) + '</b></span>' +
        '<span class="chip">数据快照 <b>' + esc(meta.generated_at) + '</b></span>';
      $('q').addEventListener('input', schedule);
      ['f-category', 'f-source', 'f-status', 'f-sort'].forEach(function (id) { $(id).addEventListener('change', run); });
      $('search-form').addEventListener('submit', function (e) { e.preventDefault(); run(); });
      $('more').addEventListener('click', function () { render(true); });
      loadShards();
    }).catch(function () { $('status').textContent = '加载索引元数据失败'; });
  }
  if (document.readyState === 'loading') document.addEventListener('DOMContentLoaded', boot); else boot();
})();
"""
