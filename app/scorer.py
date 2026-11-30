"""Post-level scorer: weighted dictionary + rule layer. No pretrained models.

extension/scorer.js is a line-for-line port of this file. If you change a
rule here, change it there too; tests/test_parity.py + the node test check
both give identical results on tests/parity_cases.json.

Pipeline for one post:
  1. Find URL, @mention and quoted spans in the raw text.
     A short quote (<= 2 words) NOT preceded by "said/called/wrote..." is a
     scare quote ("genius"), not reported speech.
  2. Tokenize on word boundaries; remember char spans and whether a clause
     boundary (. , ; : ! ? newline) sits right before each token.
  3. Normalize tokens: lowercase, de-leet (idi0t), un-star (f*ck),
     squash stretched letters (stuuupid).
  4. Greedy longest-phrase match across all lexicons ("hope you die" beats
     "hope you").
  5. Per-match rules:
       negation     negator up to 3 tokens back, not crossing a clause
                    boundary or "but"; "not only/just" doesn't negate;
                    "can't thank you enough" isn't negated  -> weight 0
       intensifier  word right before (skipping a/an/the) or ALL CAPS -> x1.5
       targeting    toxic only: at you/@mention x1.3, third person x1.0,
                    oneself x0.4, a thing x0.5 (window stops at boundaries)
       reported     inside reported speech / blockquote -> weight 0
       scare quote  friendly word in scare quotes -> 0 (likely sarcasm);
                    toxic word in scare quotes counts normally
       context-dependent terms: see app/lexicons.json "context_dependent"
  6. Post is HOSTILE if toxic weight >= 2.0, FRIENDLY if friendly weight
     >= 2.0. These yes/no labels feed the user-level Bayesian model.
     Intensity (0-100) = 100 * (1 - exp(-weight / 3)) is for display only.
"""
from __future__ import annotations

import math
import re
from dataclasses import asdict, dataclass, field

from .lexicons import (ARTICLES, CONTEXT_DEPENDENT, FIRST_PERSON, FRIENDLY,
                       INHERENTLY_TARGETED, INTENSIFIERS, NEGATION_BREAKERS,
                       NEGATION_CANCEL_AFTER, NEGATION_CANCEL_BEFORE, NEGATORS,
                       REPORTING_VERBS, SECOND_PERSON, THIRD_PERSON, TOXIC)

HOSTILE_THRESHOLD = 2.0
FRIENDLY_THRESHOLD = 2.0
INTENSITY_K = 3.0
REPLY_BONUS = 0.5      # only added when the post already has friendly words
MENTION_BONUS = 0.3    # per @mention, max 2, same condition
CONTEXT_STRONG_TOXIC = 2.0   # other toxic weight that makes context hostile

LEXICON: dict[tuple[str, ...], tuple[str, float, str]] = {}
for _t, _w in TOXIC.items():
    LEXICON[tuple(_t.split())] = ("toxic", float(_w), _t)
for _t, _v in CONTEXT_DEPENDENT.items():
    LEXICON[tuple(_t.split())] = ("context", float(_v["weight"]), _t)
for _t, _w in FRIENDLY.items():
    LEXICON[tuple(_t.split())] = ("friendly", float(_w), _t)
MAX_N = max(len(k) for k in LEXICON)
SINGLE_WORDS = sorted({k[0] for k in LEXICON if len(k) == 1})
VOCAB = ({t for k in LEXICON for t in k} | NEGATORS | INTENSIFIERS
         | SECOND_PERSON | THIRD_PERSON | FIRST_PERSON | NEGATION_BREAKERS)

LEET = str.maketrans({"0": "o", "1": "i", "3": "e", "4": "a", "5": "s",
                      "7": "t", "@": "a", "$": "s"})
URL_RE = re.compile(r"https?://\S+|www\.\S+")
MENTION_RE = re.compile(r"(?<![A-Za-z0-9])@[A-Za-z0-9_][A-Za-z0-9_.-]*")
QUOTE_RE = re.compile(r"[\"“”]([^\"“”\n]{1,300})[\"“”]")
BLOCKQUOTE_RE = re.compile(r"^[ \t]*>.*$", re.M)
TOKEN_RE = re.compile(r"[A-Za-z0-9@$*'’]+")
BOUNDARY_RE = re.compile(r"[.,;:!?\n]")


@dataclass
class Token:
    norm: str
    start: int
    end: int
    caps: bool
    quote: str | None        # None | "reported" | "scare"
    boundary_before: bool


@dataclass
class Match:
    term: str
    category: str            # toxic | friendly   (context terms -> toxic)
    base: float
    weight: float
    start: int
    end: int
    negated: bool = False
    intensified: bool = False
    quote: str | None = None
    target: str | None = None
    context_dependent: bool = False
    notes: list[str] = field(default_factory=list)


@dataclass
class PostScore:
    toxic_weight: float
    friendly_weight: float
    toxicity: float          # 0-100 intensity, display only
    friendliness: float      # 0-100 intensity, display only
    hostile: bool
    friendly: bool
    context_flag: str | None     # None | "context-dependent" | "in-group"
    mentions: int
    matches: list[Match] = field(default_factory=list)

    def to_dict(self):
        return asdict(self)


def normalize_token(raw: str) -> str:
    t = raw.lower().replace("’", "'").strip("'")
    has_alpha = any("a" <= c <= "z" for c in t)
    if has_alpha and any(c in "013457@$" for c in t):
        t = t.translate(LEET)
    if "*" in t and has_alpha:
        pat = re.compile(re.escape(t).replace(r"\*", "[a-z]"))
        for w in SINGLE_WORDS:
            if pat.fullmatch(w):
                return w
    t = t.replace("*", "")
    if t in VOCAB:
        return t
    two = re.sub(r"(.)\1{2,}", r"\1\1", t)
    if two in VOCAB:
        return two
    one = re.sub(r"(.)\1{2,}", r"\1", t)
    if one in VOCAB:
        return one
    return two


def _span_of(pos, spans):
    for sp in spans:
        if sp[0] <= pos < sp[1]:
            return sp
    return None


def tokenize(text: str) -> list[Token]:
    urls = [m.span() for m in URL_RE.finditer(text)]
    mentions = [m.span() for m in MENTION_RE.finditer(text) if not _span_of(m.start(), urls)]
    quotes = [m.span() for m in QUOTE_RE.finditer(text)]
    blocks = [m.span() for m in BLOCKQUOTE_RE.finditer(text)]

    tokens: list[Token] = []
    done_mentions = set()
    prev_end = 0
    for m in TOKEN_RE.finditer(text):
        s, e = m.span()
        if _span_of(s, urls):
            continue
        boundary = bool(BOUNDARY_RE.search(text, prev_end, s)) if tokens else False
        q = "reported" if _span_of(s, blocks) else ("quoted" if _span_of(s, quotes) else None)
        hit = _span_of(s, mentions)
        if hit:
            if hit not in done_mentions:
                done_mentions.add(hit)
                tokens.append(Token("xmentionx", hit[0], hit[1], False, q, boundary))
                prev_end = hit[1]
            continue
        raw = m.group()
        norm = normalize_token(raw)
        if not norm:
            continue
        letters = [c for c in raw if c.isascii() and c.isalpha()]
        caps = len(letters) >= 3 and all(c.isupper() for c in letters)
        tokens.append(Token(norm, s, e, caps, q, boundary))
        prev_end = e

    # classify each quoted span: scare quote vs reported speech
    for qs in quotes:
        idx = [i for i, t in enumerate(tokens) if qs[0] <= t.start < qs[1] and t.quote == "quoted"]
        if not idx:
            continue
        before = [tokens[j].norm for j in range(max(0, idx[0] - 3), idx[0])]
        kind = "scare" if len(idx) <= 2 and not any(b in REPORTING_VERBS for b in before) \
            else "reported"
        for i in idx:
            tokens[i].quote = kind
    return tokens


def _window_back(tokens, s, size):
    """Up to `size` token indices before s, stopping at a clause boundary."""
    out = []
    j = s - 1
    while j >= 0 and len(out) < size:
        if tokens[j + 1].boundary_before or tokens[j].norm in NEGATION_BREAKERS:
            break
        out.append(j)
        j -= 1
    return out


def _negated(tokens, s, e) -> bool:
    for j in _window_back(tokens, s, 3):
        if tokens[j].norm in NEGATORS:
            nxt = tokens[j + 1].norm if j + 1 < s else None
            if nxt in NEGATION_CANCEL_BEFORE:
                return False
            after = [t.norm for t in tokens[e:e + 3]]
            if any(a in NEGATION_CANCEL_AFTER for a in after):
                return False
            return True
    return False


def _intensified(tokens, s, e) -> bool:
    if any(t.caps for t in tokens[s:e]):
        return True
    j = s - 1
    if j >= 0 and not tokens[j + 1].boundary_before and tokens[j].norm in ARTICLES:
        j -= 1
    return j >= 0 and not tokens[j + 1].boundary_before and tokens[j].norm in INTENSIFIERS


def _target(tokens, s, e, term, base) -> tuple[str, float]:
    if term in INHERENTLY_TARGETED or base >= 4:
        return "you", 1.3
    phrase = [t.norm for t in tokens[s:e]]
    before = [tokens[j].norm for j in _window_back(tokens, s, 4)]
    after = []
    for t in tokens[e:e + 2]:
        if t.boundary_before:
            break
        after.append(t.norm)
    if any(t in SECOND_PERSON for t in phrase + before + after):
        return "you", 1.3
    if any(t in THIRD_PERSON for t in before):
        return "person", 1.0
    if any(t in FIRST_PERSON for t in before):
        return "self", 0.4
    return "thing", 0.5


def score_post(text: str, is_reply: bool = False,
               self_identity: list[str] | None = None) -> PostScore:
    tokens = tokenize(text or "")
    norms = [t.norm for t in tokens]
    matches: list[Match] = []
    self_identity = set(self_identity or [])

    i = 0
    while i < len(tokens):
        for n in range(min(MAX_N, len(tokens) - i), 0, -1):
            key = tuple(norms[i:i + n])
            if key not in LEXICON:
                continue
            category, base, term = LEXICON[key]
            s, e = i, i + n
            m = Match(term, "friendly" if category == "friendly" else "toxic",
                      base, base, tokens[s].start, tokens[e - 1].end,
                      context_dependent=(category == "context"))
            m.negated = _negated(tokens, s, e)
            m.intensified = _intensified(tokens, s, e)
            quotes = {t.quote for t in tokens[s:e]} - {None}
            m.quote = "reported" if "reported" in quotes else ("scare" if quotes else None)
            w = base * (1.5 if m.intensified else 1.0)
            if m.category == "toxic":
                m.target, factor = _target(tokens, s, e, term, base)
                w *= factor
            if m.negated:
                w = 0.0
                m.notes.append("negated")
            if m.quote == "reported":
                w = 0.0
                m.notes.append("reported speech / quote")
            if m.quote == "scare" and m.category == "friendly":
                w = 0.0
                m.notes.append("scare quotes (possible sarcasm)")
            m.weight = w
            matches.append(m)
            i += n
            break
        else:
            i += 1

    # context-dependent terms need the rest of the post first
    plain_toxic = sum(m.weight for m in matches if m.category == "toxic" and not m.context_dependent)
    context_flag = None
    for m in matches:
        if not m.context_dependent or m.weight == 0:
            continue
        hostile_ctx = m.target == "you" or plain_toxic >= CONTEXT_STRONG_TOXIC
        groups = set(CONTEXT_DEPENDENT[m.term]["reclaimed_by"])
        if hostile_ctx:
            m.notes.append("hostile context: counted in full")
        elif groups & self_identity:
            m.weight = 0.0
            m.notes.append("in-group use (self-identified): not counted")
            context_flag = context_flag or "in-group"
        else:
            m.weight *= 0.5
            m.notes.append("context-dependent: half weight")
            context_flag = "context-dependent"

    toxic_w = sum(m.weight for m in matches if m.category == "toxic")
    friendly_w = sum(m.weight for m in matches if m.category == "friendly")
    n_mentions = norms.count("xmentionx")
    if friendly_w > 0 and toxic_w < 1.0:
        friendly_w += (REPLY_BONUS if is_reply else 0) + MENTION_BONUS * min(n_mentions, 2)

    return PostScore(
        toxic_weight=toxic_w,
        friendly_weight=friendly_w,
        toxicity=100 * (1 - math.exp(-toxic_w / INTENSITY_K)),
        friendliness=100 * (1 - math.exp(-friendly_w / INTENSITY_K)),
        hostile=toxic_w >= HOSTILE_THRESHOLD,
        friendly=friendly_w >= FRIENDLY_THRESHOLD,
        context_flag=context_flag,
        mentions=n_mentions,
        matches=matches,
    )
