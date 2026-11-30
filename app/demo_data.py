"""Synthetic demo users so the app works with no network access.
All text here is invented; handles end in .demo so they're obviously fake."""
from __future__ import annotations

import random
from datetime import datetime, timedelta, timezone

NEUTRAL = [
    "Finally finished the reading for this week.",
    "Coffee first, then problem sets.",
    "Anyone else watching the game tonight?",
    "New blog post is up, link in bio.",
    "Rainy day in Cambridge again.",
    "Trying a new pasta recipe tonight.",
    "The bus was late again this morning.",
    "Reorganized my bookshelf by color, no regrets.",
    "This movie is stupid but I can't stop watching it.",
    "I'm such an idiot, left my keys at home again.",
]
FRIENDLY = [
    "Thanks so much for sharing this, really helpful!",
    "Great point, I hadn't thought about it that way.",
    "Congrats on the new job!! So happy for you",
    "Hope you feel better soon, take care",
    "Well said. I agree completely.",
    "You got this, rooting for you!",
    "Appreciate it, thank you!",
    "This is such a beautiful photo, love this",
    "Happy to help if you need anything",
    "Good luck on the exam tomorrow!",
]
HOSTILE = [
    "you're an idiot if you believe that",
    "shut up, nobody asked",
    "what a clueless take, total moron energy",
    "@someone.bsky.social stfu you absolute clown",
    "this is garbage and so are you",
    "You are SO stupid it's unreal",
    "get lost, loser",
    "imagine being this pathetic lol",
    "you're not an idiot, you're just wrong",   # negated insult
    "He literally said \"you idiot\" to me, rude",  # quoted
    "idi0t take as usual",
]

PERSONAS = {
    "sunny.demo": ("Sunny (demo)", {"friendly": .55, "neutral": .43, "hostile": .02}, 160, .6),
    "grumpy.demo": ("Grumpy (demo)", {"friendly": .08, "neutral": .45, "hostile": .47}, 120, .55),
    "average.demo": ("Average (demo)", {"friendly": .25, "neutral": .65, "hostile": .10}, 80, .35),
    "quiet.demo": ("Quiet (demo)", {"friendly": .25, "neutral": .70, "hostile": .05}, 6, .2),
}


def make_demo_users(seed: int = 7) -> list[tuple[dict, list[dict]]]:
    rng = random.Random(seed)
    now = datetime(2026, 11, 28, 18, tzinfo=timezone.utc)
    out = []
    for handle, (name, mix, n, reply_rate) in PERSONAS.items():
        posts = []
        for i in range(n):
            # grumpy gets friendlier over time, to make the trend line visible
            m = dict(mix)
            if handle == "grumpy.demo":
                frac = i / n
                m = {"friendly": .05 + .3 * frac, "neutral": .45, "hostile": .5 - .3 * frac}
            kind = rng.choices(list(m), weights=list(m.values()))[0]
            pool = {"friendly": FRIENDLY, "neutral": NEUTRAL, "hostile": HOSTILE}[kind]
            days_ago = (n - i) * (84 / n) + rng.uniform(-1, 1)
            hour = int(rng.gauss(21 if handle == "grumpy.demo" else 14, 3)) % 24
            ts = (now - timedelta(days=days_ago)).replace(hour=hour, minute=rng.randint(0, 59))
            is_reply = kind != "neutral" and rng.random() < reply_rate + .3
            posts.append({
                "uri": f"demo://{handle}/{i}", "text": rng.choice(pool),
                "created_at": ts.isoformat(), "is_reply": is_reply,
            })
        user = {"handle": handle, "did": None, "display_name": name,
                "followers": rng.randint(20, 900), "follows": rng.randint(20, 500)}
        out.append((user, posts))
    return out
