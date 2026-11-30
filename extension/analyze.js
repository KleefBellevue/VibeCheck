// Fetches a Bluesky user's public posts and builds a profile in the browser.
// Mirrors app/bluesky.py + app/profile.py. Nothing is stored anywhere.
(function (root) {
  const APPVIEW = 'https://public.api.bsky.app/xrpc';
  const DEFAULT_PRIOR = { toxicity: 0.05, friendliness: 0.25 };
  const STRENGTH = 10;

  async function xrpc(method, params) {
    const url = `${APPVIEW}/${method}?` + new URLSearchParams(params);
    for (let attempt = 0; attempt < 4; attempt++) {
      const r = await fetch(url);
      if (r.status === 429) { await new Promise(res => setTimeout(res, 1000 * 2 ** attempt)); continue; }
      const j = await r.json().catch(() => ({}));
      if (!r.ok) throw new Error(j.message || `${method} failed (${r.status})`);
      return j;
    }
    throw new Error('Bluesky rate limit hit, try again in a minute');
  }

  async function fetchUser(handle, maxPosts = 300, onProgress = () => {}) {
    handle = handle.trim().replace(/^@/, '');
    const prof = await xrpc('app.bsky.actor.getProfile', { actor: handle });
    const posts = [];
    let cursor;
    while (posts.length < maxPosts) {
      const params = { actor: prof.did, limit: 100, filter: 'posts_with_replies' };
      if (cursor) params.cursor = cursor;
      const page = await xrpc('app.bsky.feed.getAuthorFeed', params);
      for (const item of page.feed || []) {
        const post = item.post;
        if (item.reason || post.author.did !== prof.did) continue;
        const rec = post.record || {};
        if (!(rec.text || '').trim()) continue;
        const parent = (item.reply && item.reply.parent) || {};
        posts.push({ uri: post.uri, text: rec.text, created_at: rec.createdAt || post.indexedAt,
          is_reply: !!rec.reply, parent_text: (parent.record || {}).text || null,
          parent_author: (parent.author || {}).handle || null });
        if (posts.length >= maxPosts) break;
      }
      onProgress(posts.length);
      cursor = page.cursor;
      if (!cursor) break;
      await new Promise(res => setTimeout(res, 250));
    }
    return { user: { handle: prof.handle, display_name: prof.displayName || prof.handle,
      followers: prof.followersCount, follows: prof.followsCount, avatar: prof.avatar }, posts };
  }

  // --- Beta posterior via seeded Gamma sampling (Marsaglia-Tsang) ---
  function rng(seed) { return () => { seed |= 0; seed = seed + 0x6D2B79F5 | 0; let t = Math.imul(seed ^ seed >>> 15, 1 | seed);
    t = t + Math.imul(t ^ t >>> 7, 61 | t) ^ t; return ((t ^ t >>> 14) >>> 0) / 4294967296; }; }
  function normal(r) { let u = 0, v = 0; while (!u) u = r(); while (!v) v = r(); return Math.sqrt(-2 * Math.log(u)) * Math.cos(2 * Math.PI * v); }
  function gamma(a, r) {
    if (a < 1) return gamma(a + 1, r) * Math.pow(r(), 1 / a);
    const d = a - 1 / 3, c = 1 / Math.sqrt(9 * d);
    for (;;) { let x, v; do { x = normal(r); v = 1 + c * x; } while (v <= 0); v = v * v * v;
      const u = r(); if (Math.log(u) < 0.5 * x * x + d - d * v + d * Math.log(v)) return d * v; }
  }
  function betaPosterior(k, n, mu) {
    const a = mu * STRENGTH + k, b = (1 - mu) * STRENGTH + (n - k), r = rng(42);
    const draws = Array.from({ length: 4000 }, () => { const x = gamma(a, r); return x / (x + gamma(b, r)); }).sort((p, q) => p - q);
    const r1 = x => Math.round(x * 1000) / 10;
    return { score: r1(a / (a + b)), low: r1(draws[200]), high: r1(draws[3799]), k, n,
      raw_rate: n ? r1(k / n) : null, prior: r1(mu) };
  }

  function weekStart(d) { const x = new Date(d); x.setHours(0, 0, 0, 0); x.setDate(x.getDate() - ((x.getDay() + 6) % 7)); return x; }

  function activity(times) {
    if (!times.length) return { n: 0 };
    times = times.slice().sort((a, b) => a - b);
    const spanDays = Math.max((times.at(-1) - times[0]) / 864e5, 1);
    const ppw = times.length / Math.max(spanDays / 7, 1);
    const weeks = new Set(times.map(t => +weekStart(t)));
    const gaps = times.slice(1).map((t, i) => (t - times[i]) / 864e5);
    const byHour = Array(24).fill(0); times.forEach(t => byHour[t.getHours()]++);
    const sorted = gaps.slice().sort((a, b) => a - b);
    const med = sorted.length ? (sorted.length % 2 ? sorted[(sorted.length - 1) / 2] : (sorted[sorted.length / 2 - 1] + sorted[sorted.length / 2]) / 2) : 0;
    return { n: times.length, posts_per_week: +ppw.toFixed(1), active_weeks: weeks.size,
      total_weeks: Math.floor(spanDays / 7) + 1, longest_gap_days: gaps.length ? +Math.max(...gaps).toFixed(1) : 0,
      median_gap_hours: +(med * 24).toFixed(1), peak_hour: byHour.indexOf(Math.max(...byHour)), by_hour: byHour,
      first_post: times[0], last_post: times.at(-1) };
  }

  function buildProfile(posts) {
    const scored = posts.map(p => [p, root.VCScore.scorePost(p.text, p.is_reply)]);
    const n = scored.length;
    const kT = scored.filter(([, s]) => s.hostile).length, kF = scored.filter(([, s]) => s.friendly).length;
    const top = (attr, flag) => {
      const seen = new Set(), out = [];
      for (const [p, s] of scored.slice().sort((a, b) => b[1][attr] - a[1][attr])) {
        if (s[attr] <= 0 || out.length === 3) break;
        if (!seen.has(p.text) && (s[flag] || out.length < 1)) { seen.add(p.text); out.push({ ...p, score: s }); }
      }
      return out;
    };
    const termCount = cat => { const c = {}; for (const [, s] of scored) for (const m of s.matches)
      if (m.weight > 0 && m.category === cat) c[m.term] = (c[m.term] || 0) + 1;
      return Object.entries(c).sort((a, b) => b[1] - a[1]).slice(0, 4); };
    const weeks = new Map();
    for (const [p, s] of scored) { const k = +weekStart(new Date(p.created_at)); if (!weeks.has(k)) weeks.set(k, []); weeks.get(k).push(s); }
    const trend = [...weeks.entries()].sort((a, b) => a[0] - b[0]).map(([w, v]) => ({ week: new Date(w), posts: v.length,
      hostile_pct: 100 * v.filter(s => s.hostile).length / v.length, friendly_pct: 100 * v.filter(s => s.friendly).length / v.length }));
    return { n_posts: n,
      toxicity: { ...betaPosterior(kT, n, DEFAULT_PRIOR.toxicity), terms: termCount('toxic'), examples: top('toxicity', 'hostile'),
        context: scored.filter(([, s]) => s.context_flag).length },
      friendliness: { ...betaPosterior(kF, n, DEFAULT_PRIOR.friendliness), terms: termCount('friendly'), examples: top('friendliness', 'friendly'),
        replies: scored.filter(([p]) => p.is_reply).length },
      activity: activity(posts.map(p => new Date(p.created_at))), trend };
  }

  root.VCAnalyze = { fetchUser, buildProfile };
})(globalThis);
