"""Cloudflare D1 storage backend.

D1 is SQLite behind an HTTP API: there is no Python driver, so every call here
is one POST to /accounts/{account}/d1/database/{db}/query. The public functions
mirror api/db.py exactly, so the chat code does not know which one it is using.

Two rules shape this file:
  * D1 rejects BEGIN/COMMIT, and the REST API's parameter shape for
    semicolon-joined batches is undocumented (it silently wrote nothing when
    given a list of per-statement arrays). So every write here is ONE statement
    with ONE parameter list, which D1 runs atomically on its own. Where the
    Postgres path does an upsert-then-insert, the upsert is issued first as its
    own statement and the row insert second, exactly like api/db.py.
  * SQLite has no jsonb and no timestamptz: meta is TEXT holding JSON, and times
    are ISO strings from datetime('now').
"""

from __future__ import annotations

import hashlib
import json
import os
import urllib.error
import urllib.request
import uuid

ACCOUNT = (os.environ.get("CLOUDFLARE_ACCOUNT_ID") or "").strip()
DATABASE = (os.environ.get("CLOUDFLARE_D1_DATABASE_ID") or "").strip()
TOKEN = (os.environ.get("CLOUDFLARE_API_TOKEN") or "").strip()
NAMESPACE = uuid.UUID("6f1c7f9a-1d5f-4f2b-9c3e-2b8a7d4e5c10")
CACHE_NS = "cache:"
FEEDBACK_NS = "feedback:"


def enabled() -> bool:
    return bool(ACCOUNT and DATABASE and TOKEN)


def session_uuid(session: str) -> str:
    try:
        return str(uuid.UUID(session))
    except (ValueError, AttributeError, TypeError):
        return str(uuid.uuid5(NAMESPACE, str(session or "web")))


def _post(sql: str, params=None):
    """One request, one statement, one flat parameter list."""
    body: dict = {"sql": sql}
    if params is not None:
        body["params"] = params
    req = urllib.request.Request(
        f"https://api.cloudflare.com/client/v4/accounts/{ACCOUNT}/d1/database/{DATABASE}/query",
        data=json.dumps(body).encode("utf-8"),
        headers={"Authorization": f"Bearer {TOKEN}", "Content-Type": "application/json"},
    )
    try:
        with urllib.request.urlopen(req, timeout=20) as response:
            payload = json.loads(response.read().decode("utf-8"))
    except Exception as exc:  # noqa: BLE001 - the chat must survive a database hiccup
        print(f"[d1] {type(exc).__name__}: {exc}", file=__import__("sys").stderr)
        return None
    if not payload.get("success"):
        print(f"[d1] error: {payload.get('errors')}", file=__import__("sys").stderr)
        return None
    return payload.get("result") or []


def _rows(sql: str, params=None) -> list[dict]:
    result = _post(sql, params)
    if not result:
        return []
    first = result[0] if isinstance(result, list) else result
    if not isinstance(first, dict):
        return []
    return first.get("results") or []


# -- sessions and messages ------------------------------------------------
def touch_session(session: str) -> str | None:
    sid = session_uuid(session)
    ok = _post(
        "insert into sessions (id, created_at, last_seen) values (?, datetime('now'), datetime('now')) "
        "on conflict(id) do update set last_seen = datetime('now')",
        [sid],
    )
    return sid if ok is not None else None


def add_message(session: str, role: str, content: str, meta: dict | None = None) -> None:
    if not content or not content.strip():
        return
    sid = touch_session(session)
    if not sid:
        return
    _post(
        "insert into messages (session_id, role, content, meta) values (?, ?, ?, ?)",
        [sid, role, content[:8000], json.dumps(meta or {}, ensure_ascii=False)],
    )


def history(session: str, limit: int = 12) -> list[dict[str, str]]:
    rows = _rows(
        "select role, content from messages where session_id = ? and role in ('user','assistant') "
        "order by created_at desc, id desc limit ?",
        [session_uuid(session), max(1, min(limit, 40))],
    )
    return [{"role": r["role"], "content": r["content"]} for r in reversed(rows)]


def prune(days: int = 7) -> None:
    cutoff = f"-{max(1, int(days))} days"
    _post(
        "delete from messages where session_id in "
        "(select id from sessions where last_seen < datetime('now', ?))",
        [cutoff],
    )
    _post("delete from sessions where last_seen < datetime('now', ?)", [cutoff])


# -- knowledge: keyword search, not vectors -------------------------------
def search_knowledge(query: str, limit: int = 4) -> list[dict]:
    terms = [t for t in (query or "").split() if len(t) > 2][:6]
    if not terms:
        return []
    where = " or ".join(["content like ?"] * len(terms))
    params = [f"%{t}%" for t in terms]
    params.append(max(1, min(limit, 10)))
    rows = _rows(
        f"select source_url, title, content from knowledge where {where} "
        "order by length(content) asc limit ?",
        params,
    )
    return [
        {"source_url": r.get("source_url") or "", "title": r.get("title") or "",
         "content": r.get("content") or "", "rank": 0.0}
        for r in rows
    ]


# -- admin views ---------------------------------------------------------
def list_sessions(limit: int = 100) -> list[dict]:
    rows = _rows(
        "select s.id, s.created_at, s.last_seen, "
        "(select count(*) from messages m where m.session_id = s.id) as messages, "
        "(select content from messages m where m.session_id = s.id and m.role = 'user' "
        " order by m.created_at asc, m.id asc limit 1) as first_message "
        "from sessions s where exists (select 1 from messages m2 where m2.session_id = s.id "
        "and coalesce(json_extract(m2.meta, '$.cache'), 0) = 0 "
        "and coalesce(json_extract(m2.meta, '$.feedback'), 0) = 0) "
        "order by s.last_seen desc limit ?",
        [max(1, min(limit, 500))],
    )
    return [
        {"id": r["id"], "created_at": r["created_at"], "last_seen": r["last_seen"],
         "messages": int(r.get("messages") or 0), "first_message": r.get("first_message") or ""}
        for r in rows
    ]


def transcript(session_id: str, limit: int = 400) -> list[dict]:
    rows = _rows(
        "select role, content, created_at, meta from messages where session_id = ? "
        "order by created_at asc, id asc limit ?",
        [session_id, max(1, min(limit, 1000))],
    )
    out = []
    for r in rows:
        meta = r.get("meta") or "{}"
        if isinstance(meta, str):
            try:
                meta = json.loads(meta)
            except Exception:  # noqa: BLE001
                meta = {}
        out.append({"role": r["role"], "content": r["content"],
                    "created_at": r["created_at"], "meta": meta})
    return out


# -- cache ---------------------------------------------------------------
def cache_get(key: str) -> dict | None:
    rows = _rows(
        "select content, meta from messages where session_id = ? and role = 'assistant' "
        "and created_at > datetime('now', '-24 hours') order by created_at desc limit 1",
        [session_uuid(CACHE_NS + key)],
    )
    if not rows:
        return None
    meta = rows[0].get("meta") or "{}"
    if isinstance(meta, str):
        try:
            meta = json.loads(meta)
        except Exception:  # noqa: BLE001
            meta = {}
    return {"answer": rows[0]["content"], "model": (meta or {}).get("model", "")}


def cache_put(key: str, question: str, answer: str, model: str) -> None:
    if not answer or not answer.strip():
        return
    sid = touch_session(CACHE_NS + key)
    if not sid:
        return
    _post(
        "insert into messages (session_id, role, content, meta) values (?, 'assistant', ?, ?)",
        [sid, answer[:4000],
         json.dumps({"cache": True, "model": model, "question": question[:300]}, ensure_ascii=False)],
    )


# -- feedback ------------------------------------------------------------
def add_feedback(vote: str, comment: str, question: str, answer: str, model: str, latency: float) -> None:
    seed = hashlib.sha256((question + "\x00" + answer[:500]).encode("utf-8")).hexdigest()[:32]
    sid = touch_session(FEEDBACK_NS + seed)
    payload = json.dumps({
        "vote": "up" if str(vote).lower() in ("up", "1", "👍", "like") else "down",
        "comment": (comment or "")[:400],
        "question": (question or "")[:400],
        "answer": (answer or "")[:800],
        "model": model or "",
        "latency": round(float(latency or 0), 2),
    }, ensure_ascii=False)
    if not sid:
        return
    _post(
        "insert into messages (session_id, role, content, meta) values (?, 'user', ?, ?)",
        [sid, payload, json.dumps({"feedback": True})],
    )


def feedback_summary(limit: int = 12) -> dict:
    rows = _rows(
        "select content, created_at from messages where role = 'user' "
        "and json_extract(meta, '$.feedback') = 1 order by created_at desc limit 500"
    )
    up = down = 0
    worst = []
    for row in rows:
        try:
            item = json.loads(row["content"])
        except Exception:  # noqa: BLE001
            continue
        if item.get("vote") == "up":
            up += 1
        else:
            down += 1
            worst.append((row["created_at"], item))
    return {"up": up, "down": down, "total": up + down, "worst": worst[:limit]}


# -- atomic rate limit ---------------------------------------------------
def rate_limit_hit(ip_hash: str, limit: int) -> int | None:
    """One statement: bump and read in the same breath, so two requests cannot both pass."""
    rows = _rows(
        "insert into rate_limits (ip_hash, day, count) values (?, date('now'), 1) "
        "on conflict(ip_hash, day) do update set count = count + 1, updated_at = datetime('now') "
        "returning count",
        [ip_hash],
    )
    if not rows:
        return None
    return int(rows[0].get("count") or 0)
