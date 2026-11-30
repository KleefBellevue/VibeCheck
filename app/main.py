"""FastAPI app. Run:  .venv/Scripts/python -m uvicorn app.main:app --reload"""
from __future__ import annotations

from pathlib import Path

from fastapi import FastAPI, HTTPException
from fastapi.responses import FileResponse
from pydantic import BaseModel, Field

from . import db
from .bluesky import BlueskyError, fetch_user
from .demo_data import make_demo_users
from .lexicons import RECLAIM_GROUPS
from .profile import build_profile, population_prior
from .scorer import score_post

STATIC = Path(__file__).parent / "static"
app = FastAPI(title="VibeCheck")


class IngestRequest(BaseModel):
    handle: str = Field(..., examples=["bsky.app"])
    max_posts: int = Field(500, ge=1, le=3000)


class TextRequest(BaseModel):
    text: str
    is_reply: bool = False
    self_identity: list[str] = []


class IdentityRequest(BaseModel):
    groups: list[str] = []


@app.get("/")
def index():
    return FileResponse(STATIC / "index.html")


@app.post("/api/ingest")
def ingest(req: IngestRequest):
    try:
        user, posts = fetch_user(req.handle, req.max_posts)
    except BlueskyError as e:
        raise HTTPException(400, str(e))
    except Exception as e:  # network errors etc.
        raise HTTPException(502, f"Could not reach Bluesky: {e}")
    with db.connect() as con:
        db.upsert_user(con, user["handle"], did=user["did"],
                       display_name=user["display_name"], followers=user["followers"],
                       follows=user["follows"], source="bluesky")
        db.insert_posts(con, user["handle"], posts)
    return {"handle": user["handle"], "posts_fetched": len(posts)}


@app.post("/api/demo")
def load_demo():
    with db.connect() as con:
        for user, posts in make_demo_users():
            db.delete_user(con, user["handle"])
            db.upsert_user(con, user["handle"], display_name=user["display_name"],
                           followers=user["followers"], follows=user["follows"],
                           source="demo")
            db.insert_posts(con, user["handle"], posts)
    return {"loaded": [u["handle"] for u, _ in make_demo_users()]}


@app.get("/api/users")
def users():
    with db.connect() as con:
        return db.list_users(con)


@app.get("/api/users/{handle}/profile")
def profile(handle: str, tz: str | None = None):
    with db.connect() as con:
        user = db.get_user(con, handle)
        if not user:
            raise HTTPException(404, "Unknown user")
        posts = db.get_posts(con, handle)
        prior = population_prior(list(db.real_users_posts(con).values()))
    return {"user": user, **build_profile(posts, prior, user["self_identity"], tz)}


@app.get("/api/users/{handle}/posts")
def analyzed_posts(handle: str):
    """Exactly what was analyzed, with each post's scores."""
    with db.connect() as con:
        user = db.get_user(con, handle) or {}
        posts = db.get_posts(con, handle)
    ident = user.get("self_identity", [])
    return [dict(p, score=score_post(p["text"], p["is_reply"], ident).to_dict()) for p in posts]


@app.get("/api/reclaim-groups")
def reclaim_groups():
    return RECLAIM_GROUPS


@app.put("/api/users/{handle}/identity")
def set_identity(handle: str, req: IdentityRequest):
    """Opt-in self-identification. Meant ONLY for the account owner viewing their
    own profile (enforced once login exists). Never inferred."""
    bad = set(req.groups) - set(RECLAIM_GROUPS)
    if bad:
        raise HTTPException(400, f"Unknown groups: {sorted(bad)}")
    with db.connect() as con:
        if not db.get_user(con, handle):
            raise HTTPException(404, "Unknown user")
        db.set_self_identity(con, handle, req.groups)
    return {"self_identity": sorted(set(req.groups))}


@app.delete("/api/users/{handle}")
def delete(handle: str):
    with db.connect() as con:
        n = db.delete_user(con, handle)
    return {"deleted_posts": n}


@app.post("/api/score")
def score_text(req: TextRequest):
    return score_post(req.text, req.is_reply, req.self_identity).to_dict()
