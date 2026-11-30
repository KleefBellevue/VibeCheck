// Port of app/scorer.py. Keep the two in sync: tests/test_parity.py runs
// both on tests/parity_cases.json and fails if they disagree.
// Note: match start/end here are UTF-16 offsets (JS strings), Python's are
// code points; they differ only after emoji, and are only used to highlight.
(function (root) {
  const L = root.VC_LEXICONS;
  const set = a => new Set(a);
  const TOXIC = L.toxic, FRIENDLY = L.friendly;
  const CONTEXT = Object.fromEntries(Object.entries(L.context_dependent).filter(([k]) => !k.startsWith('_')));
  const NEGATORS = set(L.negators), BREAKERS = set(L.negation_breakers);
  const CANCEL_BEFORE = set(L.negation_cancel_before), CANCEL_AFTER = set(L.negation_cancel_after);
  const INTENSIFIERS = set(L.intensifiers), ARTICLES = set(L.articles);
  const SECOND = set(L.second_person), THIRD = set(L.third_person), FIRST = set(L.first_person);
  const TARGETED = set(L.inherently_targeted), REPORTING = set(L.reporting_verbs);

  const HOSTILE_THRESHOLD = 2.0, FRIENDLY_THRESHOLD = 2.0, INTENSITY_K = 3.0;
  const REPLY_BONUS = 0.5, MENTION_BONUS = 0.3, CONTEXT_STRONG_TOXIC = 2.0;

  const LEXICON = new Map();   // "w1 w2" -> [category, base, term]
  for (const [t, w] of Object.entries(TOXIC)) LEXICON.set(t.split(/\s+/).join(' '), ['toxic', +w, t]);
  for (const [t, v] of Object.entries(CONTEXT)) LEXICON.set(t.split(/\s+/).join(' '), ['context', +v.weight, t]);
  for (const [t, w] of Object.entries(FRIENDLY)) LEXICON.set(t.split(/\s+/).join(' '), ['friendly', +w, t]);
  const MAX_N = Math.max(...[...LEXICON.keys()].map(k => k.split(' ').length));
  const SINGLE_WORDS = [...new Set([...LEXICON.keys()].filter(k => !k.includes(' ')))].sort();
  const VOCAB = new Set([...[...LEXICON.keys()].flatMap(k => k.split(' ')), ...NEGATORS, ...INTENSIFIERS,
    ...SECOND, ...THIRD, ...FIRST, ...BREAKERS]);
  const RECLAIM_GROUPS = [...new Set(Object.values(CONTEXT).flatMap(v => v.reclaimed_by))].sort();

  const LEET = { '0': 'o', '1': 'i', '3': 'e', '4': 'a', '5': 's', '7': 't', '@': 'a', '$': 's' };
  const URL_RE = /https?:\/\/\S+|www\.\S+/g;
  const MENTION_RE = /(?<![A-Za-z0-9])@[A-Za-z0-9_][A-Za-z0-9_.-]*/g;
  const QUOTE_RE = /["“”]([^"“”\n]{1,300})["“”]/g;
  const BLOCKQUOTE_RE = /^[ \t]*>.*$/gm;
  const TOKEN_RE = /[A-Za-z0-9@$*'’]+/g;
  const BOUNDARY_RE = /[.,;:!?\n]/;

  const spans = (re, text) => [...text.matchAll(re)].map(m => [m.index, m.index + m[0].length]);
  const spanOf = (pos, sps) => sps.find(([a, b]) => a <= pos && pos < b) || null;
  const escRe = c => c.replace(/[.*+?^${}()|[\]\\]/g, '\\$&');

  function normalizeToken(raw) {
    let t = raw.toLowerCase().replace(/’/g, "'").replace(/^'+|'+$/g, '');
    const hasAlpha = /[a-z]/.test(t);
    if (hasAlpha && /[013457@$]/.test(t)) t = t.replace(/[013457@$]/g, c => LEET[c]);
    if (t.includes('*') && hasAlpha) {
      const pat = new RegExp('^' + [...t].map(c => c === '*' ? '[a-z]' : escRe(c)).join('') + '$');
      for (const w of SINGLE_WORDS) if (pat.test(w)) return w;
    }
    t = t.replace(/\*/g, '');
    if (VOCAB.has(t)) return t;
    const two = t.replace(/(.)\1{2,}/g, '$1$1');
    if (VOCAB.has(two)) return two;
    const one = t.replace(/(.)\1{2,}/g, '$1');
    if (VOCAB.has(one)) return one;
    return two;
  }

  function tokenize(text) {
    const urls = spans(URL_RE, text);
    const mentions = spans(MENTION_RE, text).filter(([s]) => !spanOf(s, urls));
    const quotes = spans(QUOTE_RE, text);
    const blocks = spans(BLOCKQUOTE_RE, text);
    const tokens = [], done = new Set();
    let prevEnd = 0;
    for (const m of text.matchAll(TOKEN_RE)) {
      const s = m.index, e = s + m[0].length;
      if (spanOf(s, urls)) continue;
      const boundary = tokens.length ? BOUNDARY_RE.test(text.slice(prevEnd, s)) : false;
      const q = spanOf(s, blocks) ? 'reported' : (spanOf(s, quotes) ? 'quoted' : null);
      const hit = spanOf(s, mentions);
      if (hit) {
        const key = hit.join(':');
        if (!done.has(key)) {
          done.add(key);
          tokens.push({ norm: 'xmentionx', start: hit[0], end: hit[1], caps: false, quote: q, boundary_before: boundary });
          prevEnd = hit[1];
        }
        continue;
      }
      const raw = m[0], norm = normalizeToken(raw);
      if (!norm) continue;
      const letters = raw.match(/[A-Za-z]/g) || [];
      const caps = letters.length >= 3 && letters.every(c => c === c.toUpperCase());
      tokens.push({ norm, start: s, end: e, caps, quote: q, boundary_before: boundary });
      prevEnd = e;
    }
    for (const [qa, qb] of quotes) {
      const idx = tokens.map((t, i) => (qa <= t.start && t.start < qb && t.quote === 'quoted') ? i : -1).filter(i => i >= 0);
      if (!idx.length) continue;
      const before = [];
      for (let j = Math.max(0, idx[0] - 3); j < idx[0]; j++) before.push(tokens[j].norm);
      const kind = (idx.length <= 2 && !before.some(b => REPORTING.has(b))) ? 'scare' : 'reported';
      for (const i of idx) tokens[i].quote = kind;
    }
    return tokens;
  }

  function windowBack(tokens, s, size) {
    const out = [];
    let j = s - 1;
    while (j >= 0 && out.length < size) {
      if (tokens[j + 1].boundary_before || BREAKERS.has(tokens[j].norm)) break;
      out.push(j); j--;
    }
    return out;
  }

  function negated(tokens, s, e) {
    for (const j of windowBack(tokens, s, 3)) {
      if (NEGATORS.has(tokens[j].norm)) {
        const nxt = j + 1 < s ? tokens[j + 1].norm : null;
        if (CANCEL_BEFORE.has(nxt)) return false;
        if (tokens.slice(e, e + 3).some(t => CANCEL_AFTER.has(t.norm))) return false;
        return true;
      }
    }
    return false;
  }

  function intensified(tokens, s, e) {
    if (tokens.slice(s, e).some(t => t.caps)) return true;
    let j = s - 1;
    if (j >= 0 && !tokens[j + 1].boundary_before && ARTICLES.has(tokens[j].norm)) j--;
    return j >= 0 && !tokens[j + 1].boundary_before && INTENSIFIERS.has(tokens[j].norm);
  }

  function target(tokens, s, e, term, base) {
    if (TARGETED.has(term) || base >= 4) return ['you', 1.3];
    const phrase = tokens.slice(s, e).map(t => t.norm);
    const before = windowBack(tokens, s, 4).map(j => tokens[j].norm);
    const after = [];
    for (const t of tokens.slice(e, e + 2)) { if (t.boundary_before) break; after.push(t.norm); }
    if ([...phrase, ...before, ...after].some(t => SECOND.has(t))) return ['you', 1.3];
    if (before.some(t => THIRD.has(t))) return ['person', 1.0];
    if (before.some(t => FIRST.has(t))) return ['self', 0.4];
    return ['thing', 0.5];
  }

  function scorePost(text, isReply = false, selfIdentity = []) {
    const tokens = tokenize(text || '');
    const norms = tokens.map(t => t.norm);
    const matches = [];
    const ident = new Set(selfIdentity || []);
    let i = 0;
    while (i < tokens.length) {
      let matched = false;
      for (let n = Math.min(MAX_N, tokens.length - i); n > 0; n--) {
        const key = norms.slice(i, i + n).join(' ');
        if (!LEXICON.has(key)) continue;
        const [category, base, term] = LEXICON.get(key);
        const s = i, e = i + n;
        const m = { term, category: category === 'friendly' ? 'friendly' : 'toxic', base, weight: base,
          start: tokens[s].start, end: tokens[e - 1].end, negated: false, intensified: false,
          quote: null, target: null, context_dependent: category === 'context', notes: [] };
        m.negated = negated(tokens, s, e);
        m.intensified = intensified(tokens, s, e);
        const qs = new Set(tokens.slice(s, e).map(t => t.quote).filter(Boolean));
        m.quote = qs.has('reported') ? 'reported' : (qs.size ? 'scare' : null);
        let w = base * (m.intensified ? 1.5 : 1.0);
        if (m.category === 'toxic') { const [tg, f] = target(tokens, s, e, term, base); m.target = tg; w *= f; }
        if (m.negated) { w = 0; m.notes.push('negated'); }
        if (m.quote === 'reported') { w = 0; m.notes.push('reported speech / quote'); }
        if (m.quote === 'scare' && m.category === 'friendly') { w = 0; m.notes.push('scare quotes (possible sarcasm)'); }
        m.weight = w;
        matches.push(m);
        i += n; matched = true;
        break;
      }
      if (!matched) i++;
    }

    let plainToxic = 0;
    for (const m of matches) if (m.category === 'toxic' && !m.context_dependent) plainToxic += m.weight;
    let contextFlag = null;
    for (const m of matches) {
      if (!m.context_dependent || m.weight === 0) continue;
      const hostileCtx = m.target === 'you' || plainToxic >= CONTEXT_STRONG_TOXIC;
      const groups = CONTEXT[m.term].reclaimed_by;
      if (hostileCtx) m.notes.push('hostile context: counted in full');
      else if (groups.some(g => ident.has(g))) {
        m.weight = 0; m.notes.push('in-group use (self-identified): not counted'); contextFlag = contextFlag || 'in-group';
      } else { m.weight *= 0.5; m.notes.push('context-dependent: half weight'); contextFlag = 'context-dependent'; }
    }

    let toxicW = 0, friendlyW = 0;
    for (const m of matches) { if (m.category === 'toxic') toxicW += m.weight; else friendlyW += m.weight; }
    const nMentions = norms.filter(t => t === 'xmentionx').length;
    if (friendlyW > 0 && toxicW < 1.0) friendlyW += (isReply ? REPLY_BONUS : 0) + MENTION_BONUS * Math.min(nMentions, 2);

    return {
      toxic_weight: toxicW, friendly_weight: friendlyW,
      toxicity: 100 * (1 - Math.exp(-toxicW / INTENSITY_K)),
      friendliness: 100 * (1 - Math.exp(-friendlyW / INTENSITY_K)),
      hostile: toxicW >= HOSTILE_THRESHOLD, friendly: friendlyW >= FRIENDLY_THRESHOLD,
      context_flag: contextFlag, mentions: nMentions, matches,
    };
  }

  root.VCScore = { scorePost, tokenize, normalizeToken, RECLAIM_GROUPS };
})(globalThis);
