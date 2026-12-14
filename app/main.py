import json
import os
import re
import secrets
import threading
import time
from collections import defaultdict
from contextlib import asynccontextmanager
from typing import Literal

from fastapi import (
    Depends,
    FastAPI,
    File,
    Form,
    HTTPException,
    Request,
    Response,
    UploadFile,
)
from fastapi.middleware.trustedhost import TrustedHostMiddleware
from fastapi.responses import FileResponse, JSONResponse
from fastapi.staticfiles import StaticFiles
from pydantic import BaseModel, Field

from . import ingest, models, search, store

WEB = models.ROOT / "app" / "static"


@asynccontextmanager
async def lifespan(app):
    models.check()
    if search.provider() == "on-device":
        from .local import engine

        engine()
    store.init()
    yield


app = FastAPI(
    title="Quill Document Intelligence",
    version="1.0.0",
    lifespan=lifespan,
    docs_url=None,
    redoc_url=None,
)
app.add_middleware(
    TrustedHostMiddleware,
    allowed_hosts=os.getenv("QUILL_HOSTS", "localhost,127.0.0.1,testserver").split(","),
)
attempts = defaultdict(list)
mutex = threading.Lock()


@app.middleware("http")
async def protection(request: Request, call_next):
    if request.method not in ("GET", "HEAD"):
        if (
            request.headers.get("X-Quill") != "1"
            or request.headers.get("sec-fetch-site") == "cross-site"
        ):
            return JSONResponse({"detail": "Missing same-origin request header."}, 403)
        if int(request.headers.get("content-length", "0")) > ingest.LIMIT + 65536:
            return JSONResponse({"detail": "File exceeds 10 MB."}, 413)
    r = await call_next(request)
    r.headers["Cache-Control"] = "no-store"
    r.headers["X-Content-Type-Options"] = "nosniff"
    r.headers["Content-Security-Policy"] = (
        "default-src 'self'; frame-ancestors 'none'; base-uri 'none'; object-src 'none'; form-action 'self'"
    )
    return r


class Login(BaseModel):
    name: str = Field(min_length=1, max_length=32)
    password: str = Field(min_length=1, max_length=256)


class Member(Login):
    role: Literal["reader", "editor"] = "reader"


class Question(BaseModel):
    question: str = Field(min_length=1, max_length=600)
    doc: int | None = None
    thread: str | None = Field(default=None, max_length=64)
    versions: bool = False


class Sharing(BaseModel):
    access: Literal["private", "workspace"]


def identity(request: Request):
    with store.db() as c:
        row = c.execute(
            "SELECT users.id,name,role FROM users JOIN sessions ON users.id=sessions.uid WHERE token=? AND expiry>?",
            (store.digest(request.cookies.get("quill", "")), time.time()),
        ).fetchone()
        if not row:
            raise HTTPException(401, "Please sign in.")
        return dict(row)


def admin(u=Depends(identity)):
    if u["role"] != "admin":
        raise HTTPException(403, "Administrator access required.")
    return u


def writer(u=Depends(identity)):
    if u["role"] == "reader":
        raise HTTPException(403, "Editor access required.")
    return u


def issue(c, uid, response):
    token = secrets.token_urlsafe(32)
    c.execute("DELETE FROM sessions WHERE expiry<=?", (time.time(),))
    c.execute(
        "INSERT INTO sessions VALUES(?,?,?)",
        (store.digest(token), uid, int(time.time()) + 28800),
    )
    response.set_cookie(
        "quill",
        token,
        max_age=28800,
        httponly=True,
        samesite="strict",
        secure=os.getenv("QUILL_HTTPS") == "1",
    )
    return {"ok": True}


@app.get("/")
def home():
    return FileResponse(WEB / "index.html")


@app.get("/health")
def health():
    return {"ok": True}


@app.get("/api/status")
def status(request: Request):
    with store.db() as c:
        setup = c.execute("SELECT COUNT(*) FROM users").fetchone()[0] == 0
    try:
        user = identity(request)
    except HTTPException:
        user = None
    return {"setup": setup, "user": user, "llm": bool(search.provider())}


@app.post("/api/setup")
def setup(data: Login, response: Response):
    with store.db() as c:
        c.execute("BEGIN IMMEDIATE")
        if c.execute("SELECT 1 FROM users").fetchone():
            raise HTTPException(409, "Already configured.")
        return issue(c, store.create(c, data.name, data.password, "admin"), response)


@app.post("/api/login")
def login(data: Login, request: Request, response: Response):
    ip = request.client.host if request.client else "local"
    now = time.monotonic()
    with mutex:
        attempts[ip] = [t for t in attempts[ip] if now - t < 60]
        if len(attempts[ip]) >= 10:
            raise HTTPException(429, "Wait a minute and try again.")
        attempts[ip].append(now)
    with store.db() as c:
        r = c.execute("SELECT * FROM users WHERE name=?", (data.name,)).fetchone()
        salt, pw = r["secret"].split(":") if r else ("00" * 16, "00" * 64)
        if not secrets.compare_digest(pw, store.hashpw(data.password, salt)) or not r:
            raise HTTPException(401, "Incorrect username or password.")
        with mutex:
            attempts.pop(ip, None)
        return issue(c, r["id"], response)


@app.post("/api/logout")
def logout(request: Request, response: Response):
    with store.db() as c:
        c.execute(
            "DELETE FROM sessions WHERE token=?",
            (store.digest(request.cookies.get("quill", "")),),
        )
    response.delete_cookie("quill")
    return {"ok": True}


@app.get("/api/users")
def users(u=Depends(admin)):
    with store.db() as c:
        return [dict(r) for r in c.execute("SELECT id,name,role FROM users")]


@app.post("/api/users")
def add(data: Member, u=Depends(admin)):
    with store.db() as c:
        return {"id": store.create(c, data.name, data.password, data.role)}


@app.post("/api/demo")
def demo(u=Depends(admin)):
    with store.db() as c:
        found = {
            (r[0], r[1])
            for r in c.execute(
                "SELECT series,revision FROM docs WHERE owner=?", (u["id"],)
            )
        }
    data = [d for d in store.demo() if d[0][1:3] not in found]
    with store.db() as c:
        return {"ids": [store.save(c, u["id"], d) for d in data]}


@app.get("/api/documents")
def documents(u=Depends(identity)):
    with store.db() as c:
        return store.catalog(c, u["id"])


@app.post("/api/documents")
def upload(
    file: UploadFile = File(),
    series: str = Form("", max_length=120),
    revision: int = Form(1, ge=1, le=999999),
    access: Literal["workspace", "private"] = Form("private"),
    u=Depends(writer),
):
    try:
        doc = store.index(
            file.filename or "unknown",
            file.file.read(ingest.LIMIT + 1),
            series,
            revision,
            access,
        )
    except (ValueError, UnicodeError) as exc:
        raise HTTPException(422, str(exc)[:180])
    except Exception:
        raise HTTPException(
            422,
            "Cannot read this document. Check its format, size and password protection.",
        )
    with store.db() as c:
        return {"id": store.save(c, u["id"], doc)}


@app.get("/api/documents/{did}")
def read(did: int, u=Depends(identity)):
    with store.db() as c:
        r = store.authorized(c, u["id"], did)
        return {
            "name": r["name"],
            "unit": r["unit"],
            "pages": json.loads(r["pages"]),
            "ocr": json.loads(r["ocr"]),
        }


def own(c, u, did):
    if store.authorized(c, u["id"], did)["owner"] != u["id"]:
        raise HTTPException(403, "Owner access required.")


@app.patch("/api/documents/{did}")
def share(did: int, data: Sharing, u=Depends(writer)):
    with store.db() as c:
        c.execute("BEGIN IMMEDIATE")
        own(c, u, did)
        c.execute("UPDATE docs SET access=? WHERE id=?", (data.access, did))
        if data.access == "private":
            store.purge(c, did)
        return {"ok": True}


@app.delete("/api/documents/{did}")
def remove(did: int, u=Depends(writer)):
    with store.db() as c:
        c.execute("BEGIN IMMEDIATE")
        own(c, u, did)
        store.purge(c, did)
        c.execute("DELETE FROM docs WHERE id=?", (did,))
        return {"ok": True}


@app.get("/api/summary/{did}")
def summary(did: int, u=Depends(identity)):
    with store.db() as c:
        store.authorized(c, u["id"], did)
        return search.summarize(store.sources(c, u["id"], [did]))


@app.get("/api/compare")
def compare(left: int, right: int, u=Depends(identity)):
    if left == right:
        raise HTTPException(422, "Choose different documents.")
    with store.db() as c:
        for did in (left, right):
            store.authorized(c, u["id"], did)
        return search.compare(
            *[store.sources(c, u["id"], [did]) for did in (left, right)]
        )


def scope(c, uid, data, q):
    if data.doc is not None:
        store.authorized(c, uid, data.doc)
        return [data.doc]
    docs = store.catalog(c, uid)
    years = set(re.findall(r"\b(?:19|20)\d{2}\b", q))
    if years and not data.versions:
        return [
            r["id"]
            for r in docs
            if str(r["revision"]) in years or (r["latest"] and r["revision"] < 1900)
        ]
    return [r["id"] for r in docs if data.versions or r["latest"]]


@app.post("/api/search")
def find_passages(data: Question, u=Depends(identity)):
    q = data.question.strip()
    if not q:
        raise HTTPException(422, "Enter a search phrase.")
    with store.db() as c:
        ids = scope(c, u["id"], data, q)
        rows = store.sources(c, u["id"], ids)
        return [search.public(r) for r in search.rank(q, rows)[:5]]


@app.post("/api/ask")
def ask(data: Question, u=Depends(identity)):
    start = time.perf_counter()
    uid = u["id"]
    q = data.question.strip()
    if not q:
        raise HTTPException(422, "Enter a question.")
    thread = data.thread or secrets.token_hex(16)
    resolved = q
    with store.db() as c:
        if data.thread:
            prev = c.execute(
                "SELECT query FROM turns WHERE uid=? AND thread=? ORDER BY id DESC LIMIT 1",
                (uid, thread),
            ).fetchone()
            if not prev:
                raise HTTPException(404, "Conversation unavailable. Start a new chat.")
            if re.search(
                r"\b(it|that|those|them|this|there|they)\b|^(what about|and |how about)",
                q,
                re.I,
            ):
                resolved = re.sub(r"\b(?:19|20)\d{2}\b", "", prev["query"]) + " " + q
        ids = scope(c, uid, data, resolved)
        rows = store.sources(c, uid, ids)
    output = search.answer(resolved, rows)
    output.update(
        thread=thread, question=q, elapsed=round(1000 * (time.perf_counter() - start))
    )
    with store.db() as c:
        c.execute("BEGIN IMMEDIATE")
        for ref in output["sources"]:
            store.authorized(c, uid, ref["doc"])
        if (
            data.thread
            and not c.execute(
                "SELECT 1 FROM turns WHERE uid=? AND thread=?", (uid, thread)
            ).fetchone()
        ):
            raise HTTPException(409, "The conversation was removed.")
        now = int(time.time())
        c.execute(
            "INSERT INTO turns(uid,thread,query,result,created) VALUES(?,?,?,?,?)",
            (uid, thread, q, json.dumps(output), now),
        )
        c.execute(
            "INSERT INTO usage VALUES(?,?,?,?,?,?)",
            (
                uid,
                now,
                output["mode"],
                output["elapsed"],
                output["tokens"],
                output["cost"],
            ),
        )
    return output


@app.get("/api/history")
def history(u=Depends(identity)):
    with store.db() as c:
        return [
            dict(r)
            for r in c.execute(
                "SELECT thread,query,created FROM turns WHERE id IN (SELECT MIN(id) FROM turns WHERE uid=? GROUP BY thread) ORDER BY id DESC LIMIT 50",
                (u["id"],),
            )
        ]


@app.get("/api/history/{thread}")
def turns(thread: str, u=Depends(identity)):
    with store.db() as c:
        results = [
            json.loads(r[0])
            for r in c.execute(
                "SELECT result FROM turns WHERE uid=? AND thread=? ORDER BY id",
                (u["id"], thread),
            )
        ]
        for r in results:
            for src in r["sources"]:
                store.authorized(c, u["id"], src["doc"])
        return results


@app.delete("/api/history/{thread}")
def forget(thread: str, u=Depends(identity)):
    with store.db() as c:
        c.execute("DELETE FROM turns WHERE uid=? AND thread=?", (u["id"], thread))
        return {"ok": True}


@app.get("/api/usage")
def usage(u=Depends(identity)):
    with store.db() as c:
        return [
            dict(r)
            for r in c.execute(
                "SELECT mode,COUNT(*) AS calls,ROUND(AVG(elapsed)) AS ms,SUM(tokens) AS tokens,CASE WHEN COUNT(cost)=COUNT(*) THEN SUM(cost) END AS cost FROM usage WHERE uid=? GROUP BY mode",
                (u["id"],),
            )
        ]


app.mount("/static", StaticFiles(directory=WEB), name="static")
