import hashlib
import json
import os
import re
import secrets
import sqlite3
import time
from contextlib import contextmanager
from pathlib import Path

from fastapi import HTTPException

from . import ingest, models

SCHEMA = """
CREATE TABLE IF NOT EXISTS users(
 id INTEGER PRIMARY KEY, name TEXT UNIQUE COLLATE NOCASE, role TEXT, secret TEXT);
CREATE TABLE IF NOT EXISTS sessions(
 token TEXT PRIMARY KEY, uid INTEGER, expiry INTEGER);
CREATE TABLE IF NOT EXISTS docs(
 id INTEGER PRIMARY KEY AUTOINCREMENT, owner INTEGER, name TEXT, series TEXT COLLATE NOCASE,
 revision INTEGER, access TEXT, unit TEXT, pages TEXT, ocr TEXT, created INTEGER,
 UNIQUE(owner,series,revision));
CREATE TABLE IF NOT EXISTS chunks(
 id INTEGER PRIMARY KEY, doc INTEGER REFERENCES docs ON DELETE CASCADE,
 page INTEGER, quote TEXT, embedding BLOB);
CREATE INDEX IF NOT EXISTS chunks_doc ON chunks(doc);
CREATE TABLE IF NOT EXISTS turns(
 id INTEGER PRIMARY KEY AUTOINCREMENT, uid INTEGER, thread TEXT, query TEXT, result TEXT, created INTEGER);
CREATE INDEX IF NOT EXISTS turns_user ON turns(uid,thread);
CREATE TABLE IF NOT EXISTS usage(
 uid INTEGER, created INTEGER, mode TEXT, elapsed INTEGER, tokens INTEGER, cost REAL);
"""
ACL = "(owner=? OR access='workspace')"


@contextmanager
def db():
    path = Path(os.getenv("QUILL_DATA", models.ROOT / "data"))
    path.mkdir(exist_ok=True, parents=True, mode=0o700)
    con = sqlite3.connect(path / "quill.sqlite3", timeout=15)
    con.row_factory = sqlite3.Row
    con.execute("PRAGMA foreign_keys=ON")
    con.execute("PRAGMA secure_delete=ON")
    try:
        with con:
            yield con
    finally:
        con.close()


def init():
    with db() as c:
        c.execute("PRAGMA journal_mode=WAL")
        c.executescript(SCHEMA)


def hashpw(pw, salt):
    return hashlib.scrypt(
        pw.encode(), salt=bytes.fromhex(salt), n=2**15, r=8, p=1, maxmem=64 * 1024**2
    ).hex()


def create(c, name, pw, role):
    if not re.fullmatch(r"[A-Za-z0-9_.-]{3,32}", name) or len(pw) < 12:
        raise HTTPException(
            422,
            "Use a 3–32 character username (letters, digits, . _ -) and 12+ character password.",
        )
    salt = secrets.token_hex(16)
    try:
        return c.execute(
            "INSERT INTO users(name,role,secret) VALUES(?,?,?)",
            (name, role, salt + ":" + hashpw(pw, salt)),
        ).lastrowid
    except sqlite3.IntegrityError:
        raise HTTPException(409, "That username is taken.")


def digest(token):
    return hashlib.sha256(token.encode()).hexdigest()


def authorized(c, uid, did):
    r = c.execute("SELECT * FROM docs WHERE id=? AND " + ACL, (did, uid)).fetchone()
    if not r:
        raise HTTPException(404, "Document unavailable.")
    return r


def catalog(c, uid):
    rows = c.execute(
        "SELECT id,owner,name,series,revision,access,unit,json_array_length(pages) AS length,ocr,created FROM docs WHERE "
        + ACL
        + " ORDER BY revision DESC,id DESC",
        (uid,),
    )
    seen = set()
    out = []
    for row in rows:
        r = dict(row)
        key = (r["owner"], r["series"].lower())
        r.update(
            latest=key not in seen, ocr=json.loads(r["ocr"]), mine=r.pop("owner") == uid
        )
        seen.add(key)
        out.append(r)
    return out


def index(name, body, series="", revision=1, access="private"):
    name = Path(name.replace("\\", "/")).name[:180]
    pages, ocr, unit = ingest.parse(name, body)
    pieces = list(ingest.passages(pages))
    if not pieces or len(pieces) > 1200:
        raise ValueError("Use 1–1,200 passages per file.")
    vectors = models.infer([text for _, text in pieces])
    return (
        name,
        series.strip() or Path(name).stem,
        revision,
        access,
        unit,
        json.dumps(pages),
        json.dumps(ocr),
    ), [(n, t, v.tobytes()) for (n, t), v in zip(pieces, vectors)]


def save(c, uid, data):
    meta, pieces = data
    try:
        did = c.execute(
            "INSERT INTO docs(owner,name,series,revision,access,unit,pages,ocr,created) VALUES(?,?,?,?,?,?,?,?,?)",
            (uid, *meta, int(time.time())),
        ).lastrowid
    except sqlite3.IntegrityError:
        raise HTTPException(
            409, "This series and revision already exist. Use another revision number."
        )
    c.executemany(
        "INSERT INTO chunks(doc,page,quote,embedding) VALUES(?,?,?,?)",
        [(did, *p) for p in pieces],
    )
    return did


def demo():
    for p in sorted((models.ROOT / "samples").glob("*")):
        travel = p.name.startswith("Travel")
        yield index(
            p.name,
            p.read_bytes(),
            "Travel Policy" if travel else "",
            int(p.stem[-4:]) if travel else 1,
            "private" if p.name.startswith("Finance") else "workspace",
        )


def sources(c, uid, ids):
    if not ids:
        return []
    return [
        dict(r)
        for r in c.execute(
            """SELECT chunks.id AS cid,doc,page,quote,embedding,docs.name,docs.unit,docs.revision
      FROM chunks JOIN docs ON docs.id=chunks.doc WHERE """
            + ACL
            + " AND docs.id IN (SELECT value FROM json_each(?)) ORDER BY chunks.id",
            (uid, json.dumps(ids)),
        )
    ]


def purge(c, did):
    # Forget entire conversations referencing a revoked document, including follow-ups.
    c.execute(
        """DELETE FROM turns WHERE thread IN (
        SELECT t.thread FROM turns t,json_each(t.result,'$.sources') s
        WHERE json_extract(s.value,'$.doc')=?)""",
        (did,),
    )
