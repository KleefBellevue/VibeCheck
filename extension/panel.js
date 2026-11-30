// Renders the results panel into any element (popup or on-page overlay).
// Uses a shadow root so bsky.app's styles can't leak in or out.
(function (root) {
  const CSS = `
  :host { all: initial; }
  .p { --bg:#f4efe8; --card:#fbf8f3; --ink:#1d1814; --muted:#7b6c60; --line:#e4d9cc; --cream:#e8dccb;
       --tox:#4a3226; --tox-soft:#e6d5c6; --fr:#a5825f; --fr-soft:#efe4d4; --latte:#b08968; --off:#e9e4de;
       font: 14px/1.5 Inter, system-ui, -apple-system, "Segoe UI", sans-serif; color: var(--ink); background: var(--bg);
       padding: 16px; box-sizing: border-box; }
  @media (prefers-color-scheme: dark) { .p { --bg:#141110; --card:#1c1816; --ink:#ece4da; --muted:#a39486; --line:#2f2824;
       --cream:#3a302a; --tox:#d7b38e; --tox-soft:#4a3628; --fr:#8f7259; --fr-soft:#2f2620; --latte:#8c6b50; --off:#2a2522; } }
  * { box-sizing: border-box; }
  .head { display:flex; justify-content:space-between; align-items:flex-start; gap:8px; margin-bottom:10px; }
  .name { font: 600 19px Georgia, "Times New Roman", serif; }
  .muted { color: var(--muted); font-size: 12px; }
  .x { background:none; border:1px solid var(--line); color:var(--muted); border-radius:8px; cursor:pointer; padding:2px 9px; font-size:16px; }
  .card { background: var(--card); border:1px solid var(--line); border-radius:12px; padding:12px 14px; margin-top:10px; }
  h3 { font: 600 11px Inter, system-ui, sans-serif; letter-spacing:.08em; text-transform:uppercase; color:var(--muted); margin:0 0 4px; }
  .big { font: 600 30px/1.1 Georgia, serif; } .big small { font: 400 13px Inter, system-ui, sans-serif; color: var(--muted); }
  .bar { position:relative; height:5px; border-radius:3px; background:var(--cream); margin:10px 0 8px; }
  .bar .r { position:absolute; top:0; bottom:0; border-radius:3px; background:var(--latte); }
  .bar .pt { position:absolute; top:-4px; width:3px; height:13px; border-radius:2px; background:var(--ink); }
  .bar .pr { position:absolute; top:-2px; width:1px; height:9px; background:var(--muted); }
  .ex { border-top:1px solid var(--line); padding:7px 0 2px; font-size:13px; }
  .ex .ctx { color:var(--muted); font-size:11px; border-left:2px solid var(--line); padding-left:6px; margin-bottom:3px; }
  mark { border-radius:3px; padding:0 2px; color:inherit; }
  mark.toxic { background:var(--tox-soft); box-shadow: inset 0 -2px 0 var(--tox); }
  mark.friendly { background:var(--fr-soft); box-shadow: inset 0 -2px 0 var(--fr); }
  mark.c { background:var(--tox-soft); box-shadow: inset 0 -2px 0 var(--latte); }
  mark.off { background:var(--off); text-decoration:line-through; }
  .row { display:flex; justify-content:space-between; padding:4px 0; border-bottom:1px solid var(--line); font-size:13px; }
  .row:last-child { border:0; } .row b { font-weight:600; }
  .grid { display:grid; grid-template-columns:1fr 1fr; gap:10px; } .grid .card { margin-top:0; }
  .foot { margin-top:12px; font-size:11px; color:var(--muted); line-height:1.45; }
  .err { color: var(--tox); }
  svg text { fill: var(--muted); font-size: 9px; font-family: Inter, system-ui, sans-serif; }
  `;

  const esc = s => String(s ?? '').replace(/[&<>"]/g, c => ({ '&': '&amp;', '<': '&lt;', '>': '&gt;', '"': '&quot;' }[c]));
  const fmt = d => new Date(d).toLocaleDateString(undefined, { month: 'short', day: 'numeric', year: 'numeric' });

  function highlight(text, matches) {
    let out = '', i = 0;
    for (const m of [...matches].sort((a, b) => a.start - b.start)) {
      if (m.start < i) continue;
      const cls = m.weight === 0 ? 'off' : m.context_dependent ? 'c' : m.category;
      const why = [m.target && `aimed at ${m.target}`, ...m.notes, `weight ${m.base} → ${+m.weight.toFixed(2)}`].filter(Boolean).join(' · ');
      out += esc(text.slice(i, m.start)) + `<mark class="${cls}" title="${esc(why)}">${esc(text.slice(m.start, m.end))}</mark>`;
      i = m.end;
    }
    return out + esc(text.slice(i));
  }

  function rate(title, s, unit, extra) {
    return `<div class="card"><h3>${title}</h3>
      <div class="big">${Math.round(s.score)}<small>% of posts ${unit}</small></div>
      <div class="muted">90% range ${s.low}–${s.high}% · ${s.k} of ${s.n} posts</div>
      <div class="bar"><div class="r" style="left:${s.low}%;width:${Math.max(s.high - s.low, .8)}%"></div>
        <div class="pr" style="left:${s.prior}%"></div><div class="pt" style="left:calc(${s.score}% - 1.5px)"></div></div>
      <div class="muted">${s.terms.length ? 'Most common: ' + s.terms.map(([t, c]) => `${esc(t)} (${c})`).join(', ') + '. ' : ''}${extra}</div>
      ${s.examples.map(e => `<div class="ex">${e.parent_text ? `<div class="ctx">↳ ${esc(e.parent_text.slice(0, 110))}</div>` : ''}${highlight(e.text, e.score.matches)}
        <div class="muted">${fmt(e.created_at)}${e.is_reply ? ' · reply' : ''}${e.score.context_flag ? ' · ' + e.score.context_flag : ''}</div></div>`).join('')}
    </div>`;
  }

  function sparkline(trend) {
    if (trend.length < 2) return '';
    const W = 300, H = 70, x = i => 4 + i * (W - 8) / (trend.length - 1), y = v => H - 12 - v * (H - 18) / 100;
    const path = k => trend.map((t, i) => `${i ? 'L' : 'M'}${x(i).toFixed(1)},${y(t[k]).toFixed(1)}`).join('');
    return `<svg viewBox="0 0 ${W} ${H}" width="100%" role="img" aria-label="Weekly share of hostile and friendly posts">
      <path d="${path('hostile_pct')}" fill="none" stroke="var(--tox)" stroke-width="2"/>
      <path d="${path('friendly_pct')}" fill="none" stroke="var(--fr)" stroke-width="2" stroke-dasharray="4 3"/>
      <text x="4" y="${H - 1}">${fmt(trend[0].week)}</text><text x="${W - 4}" y="${H - 1}" text-anchor="end">${fmt(trend.at(-1).week)}</text></svg>
      <div class="muted">— % hostile &nbsp; - - % friendly, per week</div>`;
  }

  function hours(byHour) {
    const max = Math.max(...byHour, 1), W = 300, H = 50, bw = W / 24;
    return `<svg viewBox="0 0 ${W} ${H + 10}" width="100%" role="img" aria-label="Posts by hour of day">
      ${byHour.map((v, h) => `<rect x="${h * bw + 1}" y="${H - v / max * H}" width="${bw - 2}" height="${v / max * H}" rx="1.5" fill="var(--latte)"><title>${h}:00 · ${v} posts</title></rect>`).join('')}
      <text x="0" y="${H + 9}">0h</text><text x="${W / 2}" y="${H + 9}" text-anchor="middle">12h</text><text x="${W}" y="${H + 9}" text-anchor="end">23h</text></svg>`;
  }

  async function render(host, handle, { onClose, maxPosts = 300 } = {}) {
    const shadow = host.shadowRoot || host.attachShadow({ mode: 'open' });
    const set = html => shadow.innerHTML = `<style>${CSS}</style><div class="p">${html}</div>`;
    const close = onClose ? `<button class="x" title="Close">×</button>` : '';
    const wire = () => { const b = shadow.querySelector('.x'); if (b) b.onclick = onClose; };
    set(`<div class="head"><div><div class="name">@${esc(handle)}</div><div class="muted">Reading public posts…</div></div>${close}</div>`); wire();
    try {
      const { user, posts } = await root.VCAnalyze.fetchUser(handle, maxPosts, n => {
        const m = shadow.querySelector('.head .muted'); if (m) m.textContent = `Reading public posts… ${n}`; });
      const p = root.VCAnalyze.buildProfile(posts), a = p.activity;
      set(`<div class="head"><div><div class="name">${esc(user.display_name)}</div>
          <div class="muted">@${esc(user.handle)} · ${p.n_posts} recent posts · ${user.followers != null ? user.followers.toLocaleString() : "?"} followers</div></div>${close}</div>
        ${p.n_posts ? `
        ${rate('Toxicity', p.toxicity, 'hostile', p.toxicity.context ? `${p.toxicity.context} posts used context-dependent terms (half weight).` : '')}
        ${rate('Friendliness', p.friendliness, 'friendly', `${Math.round(100 * p.friendliness.replies / p.n_posts)}% of posts are replies.`)}
        <div class="card"><h3>Weekly trend</h3>${sparkline(p.trend)}</div>
        <div class="card"><h3>Activity (statistics, not a score)</h3>
          <div class="row"><span>Posts per week</span><b>${a.posts_per_week}</b></div>
          <div class="row"><span>Weeks active</span><b>${a.active_weeks} of ${a.total_weeks}</b></div>
          <div class="row"><span>Longest silence</span><b>${a.longest_gap_days} days</b></div>
          <div class="row"><span>Usual hour (your time)</span><b>${String(a.peak_hour).padStart(2, '0')}:00</b></div>
          <div style="margin-top:8px">${hours(a.by_hour)}</div></div>` : '<div class="card">No text posts found.</div>'}
        <div class="foot">An estimate of language patterns in recent public posts, not a judgment of character. A word list can't read sarcasm, in-jokes or new slang. Nothing is stored or sent anywhere except Bluesky's public API.</div>`);
      wire();
    } catch (e) {
      set(`<div class="head"><div><div class="name">@${esc(handle)}</div><div class="muted err">${esc(e.message)}</div></div>${close}</div>`); wire();
    }
  }

  root.VCPanel = { render };
})(globalThis);
