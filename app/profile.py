"""User-level results: Bayesian rates, activity statistics, trends, examples.

Toxicity / friendliness = estimated SHARE of a user's posts that are hostile
/ friendly (0-100), from a Beta-binomial model:
    prior     Beta(mu * S, (1 - mu) * S), mu = population share, S = 10
    data      k hostile posts out of n
    posterior Beta(mu*S + k, (1-mu)*S + n - k)
Score = posterior mean; interval = 90% credible interval. A user with few
posts stays near mu with a wide interval.

Activity is reported as plain statistics, not a score (posting a lot is
neither good nor bad).
"""
from __future__ import annotations

import random
from collections import Counter, defaultdict
from datetime import datetime, timedelta, timezone
from statistics import median
from zoneinfo import ZoneInfo, ZoneInfoNotFoundError

from .scorer import score_post

DEFAULT_PRIOR = {"toxicity": 0.05, "friendliness": 0.25, "source": "default guess"}
PRIOR_STRENGTH = 10
CREDIBLE_MASS = 0.90
MIN_USERS_FOR_PRIOR = 5


def beta_posterior(k: int, n: int, prior_mean: float, strength: float = PRIOR_STRENGTH) -> dict:
    a = prior_mean * strength + k
    b = (1 - prior_mean) * strength + (n - k)
    rng = random.Random(42)
    draws = sorted(rng.betavariate(a, b) for _ in range(4000))
    lo = draws[int((1 - CREDIBLE_MASS) / 2 * len(draws))]
    hi = draws[int((1 + CREDIBLE_MASS) / 2 * len(draws)) - 1]
    return {"score": round(100 * a / (a + b), 1), "low": round(100 * lo, 1),
            "high": round(100 * hi, 1), "k": k, "n": n,
            "raw_rate": round(100 * k / n, 1) if n else None,
            "prior": round(100 * prior_mean, 1)}


def parse_ts(ts: str) -> datetime:
    dt = datetime.fromisoformat(ts.replace("Z", "+00:00"))
    return dt if dt.tzinfo else dt.replace(tzinfo=timezone.utc)


def _tz(name: str | None):
    try:
        return ZoneInfo(name) if name else timezone.utc
    except (ZoneInfoNotFoundError, ValueError):
        return timezone.utc


def activity_stats(times: list[datetime], tz_name: str | None = None) -> dict:
    tz = _tz(tz_name)
    if not times:
        return {"n": 0, "summary": "No posts to analyze.", "timezone": str(tz)}
    times = sorted(t.astimezone(tz) for t in times)
    span_days = max((times[-1] - times[0]).total_seconds() / 86400, 1.0)
    weeks_span = max(span_days / 7, 1.0)
    ppw = len(times) / weeks_span
    week_keys = {(t - timedelta(days=t.weekday())).date() for t in times}
    total_weeks = int(span_days // 7) + 1
    gaps = [(b - a).total_seconds() / 86400 for a, b in zip(times, times[1:])]
    hours = Counter(t.hour for t in times)
    days = Counter(t.strftime("%a") for t in times)
    peak = hours.most_common(1)[0][0]
    return {
        "n": len(times), "timezone": str(tz),
        "posts_per_week": round(ppw, 1),
        "active_weeks": len(week_keys), "total_weeks": total_weeks,
        "longest_gap_days": round(max(gaps), 1) if gaps else 0.0,
        "median_gap_hours": round(median(gaps) * 24, 1) if gaps else 0.0,
        "first_post": times[0].isoformat(), "last_post": times[-1].isoformat(),
        "peak_hour": peak,
        "by_hour": [hours.get(h, 0) for h in range(24)],
        "by_weekday": {d: days.get(d, 0) for d in ["Mon", "Tue", "Wed", "Thu", "Fri", "Sat", "Sun"]},
        "summary": (f"{len(times)} posts over {span_days:.0f} days (about {ppw:.1f} a week). "
                    f"Active in {len(week_keys)} of {total_weeks} weeks; longest silence "
                    f"{max(gaps) if gaps else 0:.1f} days; usually posts around {peak:02d}:00."),
    }


def _example(p, sc, attr):
    return {"uri": p.get("uri"), "text": p["text"], "created_at": p["created_at"],
            "is_reply": p["is_reply"], "parent_text": p.get("parent_text"),
            "parent_author": p.get("parent_author"),
            "value": round(getattr(sc, attr)), "context_flag": sc.context_flag,
            "matches": [m.__dict__ for m in sc.matches]}


def _top(scored, attr, flag):
    seen, out = set(), []
    for p, s in sorted(scored, key=lambda x: -getattr(x[1], attr)):
        if getattr(s, attr) <= 0 or len(out) == 4:
            break
        if p["text"] not in seen and (getattr(s, flag) or len(out) < 2):
            seen.add(p["text"])
            out.append(_example(p, s, attr))
    return out


def build_profile(posts: list[dict], prior: dict | None = None,
                  self_identity: list[str] | None = None, tz_name: str | None = None) -> dict:
    prior = prior or DEFAULT_PRIOR
    scored = [(p, score_post(p["text"], p["is_reply"], self_identity)) for p in posts]
    n = len(scored)
    k_tox = sum(s.hostile for _, s in scored)
    k_fr = sum(s.friendly for _, s in scored)
    tox = beta_posterior(k_tox, n, prior["toxicity"])
    fr = beta_posterior(k_fr, n, prior["friendliness"])

    tox_terms, fr_terms, targets, ignored = Counter(), Counter(), Counter(), Counter()
    for _, s in scored:
        for m in s.matches:
            for note in m.notes:
                ignored[note.split(":")[0]] += 1
            if m.weight <= 0:
                continue
            if m.category == "toxic":
                tox_terms[m.term] += 1
                targets[m.target] += 1
            else:
                fr_terms[m.term] += 1
    ctx = Counter(s.context_flag for _, s in scored if s.context_flag)
    replies = sum(p["is_reply"] for p, _ in scored)

    def low_n(prior_pct):
        return (f" Only {n} posts, so this leans on the population average ({prior_pct:.0f}%) "
                f"and the range is wide." if n < 30 else "")

    tox["explanation"] = (
        f"{k_tox} of {n} posts were hostile (an estimated {tox['score']:.0f}% of their posts). "
        + (f"Most common: {', '.join(f'{t} ({c})' for t, c in tox_terms.most_common(4))}. "
           if tox_terms else "No hostile terms matched. ")
        + (f"{targets['you']} matches were aimed at someone directly. " if targets["you"] else "")
        + (f"{ctx['context-dependent']} posts used context-dependent terms (counted at half weight). "
           if ctx["context-dependent"] else "")
        + (f"{ctx['in-group']} in-group uses were not counted (self-identified). "
           if ctx["in-group"] else "")
        + (f"Ignored: {ignored['negated']} negated, {ignored['reported speech / quote']} quoted."
           if ignored["negated"] or ignored["reported speech / quote"] else "")
        + low_n(tox["prior"]))
    fr["explanation"] = (
        f"{k_fr} of {n} posts were friendly or supportive (an estimated {fr['score']:.0f}%). "
        + (f"Most common: {', '.join(f'{t} ({c})' for t, c in fr_terms.most_common(4))}. "
           if fr_terms else "No friendly terms matched. ")
        + f"{replies / max(n, 1):.0%} of posts are replies."
        + (f" {ignored['scare quotes (possible sarcasm)']} friendly words in scare quotes were "
           f"treated as sarcasm." if ignored["scare quotes (possible sarcasm)"] else "")
        + low_n(fr["prior"]))
    tox["examples"] = _top(scored, "toxicity", "hostile")
    fr["examples"] = _top(scored, "friendliness", "friendly")

    tz = _tz(tz_name)
    weeks = defaultdict(list)
    for p, s in scored:
        t = parse_ts(p["created_at"]).astimezone(tz)
        weeks[(t - timedelta(days=t.weekday())).date().isoformat()].append(s)
    trend = [{"week": w, "posts": len(v),
              "hostile_pct": round(100 * sum(s.hostile for s in v) / len(v), 1),
              "friendly_pct": round(100 * sum(s.friendly for s in v) / len(v), 1)}
             for w, v in sorted(weeks.items())]

    breakdown = []
    for label, flag in (("Original posts", False), ("Replies", True)):
        grp = [s for p, s in scored if p["is_reply"] == flag]
        if grp:
            breakdown.append({"group": label, "posts": len(grp),
                              "hostile_pct": round(100 * sum(s.hostile for s in grp) / len(grp), 1),
                              "friendly_pct": round(100 * sum(s.friendly for s in grp) / len(grp), 1)})

    return {"n_posts": n, "toxicity": tox, "friendliness": fr,
            "activity": activity_stats([parse_ts(p["created_at"]) for p in posts], tz_name),
            "trend": trend, "breakdown": breakdown,
            "prior": prior, "self_identity": self_identity or []}


def population_prior(real_users_posts: list[list[dict]]) -> dict:
    """Average share of hostile / friendly posts across REAL users (demo users
    excluded by the caller). Falls back to defaults until enough users."""
    rates = [(sum(score_post(p["text"], p["is_reply"]).hostile for p in ps) / len(ps),
              sum(score_post(p["text"], p["is_reply"]).friendly for p in ps) / len(ps))
             for ps in real_users_posts if ps]
    if len(rates) < MIN_USERS_FOR_PRIOR:
        return dict(DEFAULT_PRIOR)
    clamp = lambda x: min(max(x, 0.01), 0.99)
    return {"toxicity": clamp(sum(r[0] for r in rates) / len(rates)),
            "friendliness": clamp(sum(r[1] for r in rates) / len(rates)),
            "source": f"average of {len(rates)} users"}
