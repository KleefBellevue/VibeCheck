"""Bluesky ingestion via the public AppView (no login needed for public posts).

Docs: https://docs.bsky.app/docs/api/app-bsky-feed-get-author-feed
Endpoints used:
  app.bsky.actor.getProfile       -> did, display name, follower counts
  app.bsky.feed.getAuthorFeed     -> the user's posts and replies (paginated)
"""
from __future__ import annotations

import time

import httpx

APPVIEW = "https://public.api.bsky.app/xrpc"
PAGE_SIZE = 100
PAGE_DELAY_S = 0.25      # be polite; the public AppView is rate limited


class BlueskyError(Exception):
    pass


def _get(client: httpx.Client, method: str, params: dict) -> dict:
    for attempt in range(4):
        r = client.get(f"{APPVIEW}/{method}", params=params)
        if r.status_code == 429:                       # rate limited: back off
            time.sleep(2 ** attempt)
            continue
        if r.status_code >= 400:
            try:
                msg = r.json().get("message", r.text)
            except ValueError:
                msg = r.text
            raise BlueskyError(f"{method}: {r.status_code} {msg}")
        return r.json()
    raise BlueskyError(f"{method}: rate limited, try again later")


def fetch_user(handle: str, max_posts: int = 500) -> tuple[dict, list[dict]]:
    handle = handle.strip().lstrip("@")
    with httpx.Client(timeout=20, headers={"User-Agent": "VibeCheck/1.0"}) as client:
        prof = _get(client, "app.bsky.actor.getProfile", {"actor": handle})
        did = prof["did"]
        posts, cursor = [], None
        while len(posts) < max_posts:
            params = {"actor": did, "limit": PAGE_SIZE, "filter": "posts_with_replies"}
            if cursor:
                params["cursor"] = cursor
            page = _get(client, "app.bsky.feed.getAuthorFeed", params)
            for item in page.get("feed", []):
                post = item["post"]
                if item.get("reason") or post["author"]["did"] != did:
                    continue                                # skip reposts
                rec = post.get("record", {})
                text = rec.get("text", "")
                if not text.strip():
                    continue                                # image-only etc.
                reply = rec.get("reply")
                parent = (item.get("reply") or {}).get("parent") or {}
                parent_rec = parent.get("record") or {}
                posts.append({
                    "uri": post["uri"],
                    "text": text,
                    "created_at": rec.get("createdAt") or post.get("indexedAt"),
                    "is_reply": reply is not None,
                    "reply_to": reply["parent"]["uri"] if reply else None,
                    "parent_text": parent_rec.get("text"),
                    "parent_author": (parent.get("author") or {}).get("handle"),
                })
                if len(posts) >= max_posts:
                    break
            cursor = page.get("cursor")
            if not cursor:
                break
            time.sleep(PAGE_DELAY_S)

    user = {
        "handle": prof["handle"], "did": did,
        "display_name": prof.get("displayName") or prof["handle"],
        "followers": prof.get("followersCount"), "follows": prof.get("followsCount"),
    }
    return user, posts
