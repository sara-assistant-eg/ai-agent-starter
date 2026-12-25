"""Postgres storage for the web chat: sessions, messages and the knowledge base.

The tables live in the `agent` schema of a Supabase project. The connection is
made with a dedicated role that only sees that schema. Everything here fails
soft: if the database is unreachable the chat still answers, it just loses
memory for that turn.
"""

from __future__ import annotations

import os
import uuid
from typing import Any

DSN = os.environ.get("DATABASE_URL") or ""
NAMESPACE = uuid.UUID("6f1c7f9a-1d5f-4f2b-9c3e-2b8a7d4e5c10")


def enabled() -> bool:
    return bool(DSN)


def session_uuid(session: str) -> str:
    """The browser's random id, mapped to a stable uuid for the database."""
    try:
        return str(uuid.UUID(session))
    except (ValueError, AttributeError, TypeError):
        return str(uuid.uuid5(NAMESPACE, str(session or "web")))


def _connect():
    import psycopg2

    conn = psycopg2.connect(DSN, connect_timeout=6)
    conn.autocommit = True
    return conn


def _query(sql: str, params: tuple = (), fetch: bool = False) -> Any:
    conn = None
    try:
        conn = _connect()
        with conn.cursor() as cur:
            cur.execute(sql, params)
            if fetch:
                return cur.fetchall()
            return None
    except Exception as exc:  # noqa: BLE001 - the chat must survive a database hiccup
        print(f"[db] {type(exc).__name__}: {exc}", file=__import__("sys").stderr)
        return None
    finally:
        if conn is not None:
            try:
                conn.close()
            except Exception:  # noqa: BLE001
                pass


EXPORT_TABLES = ("sessions", "messages", "knowledge", "rate_limits")


def export_page(table: str, limit: int = 500, offset: int = 0) -> dict | None:
    """One page of one table, for the one-off migration export. Read-only."""
    if table not in EXPORT_TABLES:
        return None
    import psycopg2.extras

    conn = None
    try:
        conn = _connect()
        with conn.cursor(cursor_factory=psycopg2.extras.RealDictCursor) as cur:
            cur.execute(f"select count(*) as n from agent.{table}")
            total = int(cur.fetchone()["n"])
            cur.execute(
                f"select * from agent.{table} order by 1 limit %s offset %s",
                (max(1, min(limit, 1000)), max(0, offset)),
            )
            rows = [dict(row) for row in cur.fetchall()]
    except Exception as exc:  # noqa: BLE001
        print(f"[db] export {table}: {type(exc).__name__}: {exc}", file=__import__("sys").stderr)
        return None
    finally:
        if conn is not None:
            try:
                conn.close()
            except Exception:  # noqa: BLE001
                pass
    return {"table": table, "total": total, "limit": limit, "offset": offset, "rows": rows}


def touch_session(session: str) -> str | None:
    sid = session_uuid(session)
    _query(
        "insert into agent.sessions (id) values (%s) "
        "on conflict (id) do update set last_seen = now()",
        (sid,),
    )
    return sid


def add_message(session: str, role: str, content: str, meta: dict | None = None) -> None:
    if not content or not content.strip():
        return
    sid = touch_session(session)
    if sid is None:
        return
    import json

    _query(
        "insert into agent.messages (session_id, role, content, meta) values (%s, %s, %s, %s)",
        (sid, role, content[:8000], json.dumps(meta or {})),
    )


def history(session: str, limit: int = 12) -> list[dict[str, str]]:
    sid = session_uuid(session)
    rows = _query(
        "select role, content from agent.messages where session_id = %s "
        "and role in ('user','assistant') order by created_at desc, id desc limit %s",
        (sid, max(1, min(limit, 40))),
        fetch=True,
    ) or []
    return [{"role": role, "content": content} for role, content in reversed(rows)]


def prune(days: int = 7) -> None:
    _query("select agent.prune(%s)", (days,))


def search_knowledge(query: str, limit: int = 4) -> list[dict[str, Any]]:
    if not query or not query.strip():
        return []
    rows = _query(
        "select source_url, title, content, rank from agent.search_knowledge(%s, %s)",
        (query, limit),
        fetch=True,
    ) or []
    return [
        {"source_url": url, "title": title or "", "content": content or "", "rank": float(rank or 0)}
        for url, title, content, rank in rows
    ]


CACHE_NS = "cache:"


def cache_get(key: str) -> dict | None:
    """A stored answer for the same normalised question, if it is under 24h old."""
    import json

    rows = _query(
        "select content, meta from agent.messages where session_id = %s and role = 'assistant' "
        "and created_at > now() - interval '24 hours' order by created_at desc limit 1",
        (session_uuid(CACHE_NS + key),),
        fetch=True,
    ) or []
    if not rows:
        return None
    content, meta = rows[0]
    if isinstance(meta, str):
        try:
            meta = json.loads(meta)
        except Exception:  # noqa: BLE001
            meta = {}
    return {"answer": content, "model": (meta or {}).get("model", "")}


def cache_put(key: str, question: str, answer: str, model: str) -> None:
    import json

    if not answer or not answer.strip():
        return
    sid = touch_session(CACHE_NS + key)
    if sid is None:
        return
    _query(
        "insert into agent.messages (session_id, role, content, meta) values (%s, 'assistant', %s, %s)",
        (sid, answer[:4000], json.dumps({"cache": True, "model": model, "question": question[:300]}, ensure_ascii=False)),
    )


FEEDBACK_NS = "feedback:"


def add_feedback(vote: str, comment: str, question: str, answer: str, model: str, latency: float) -> None:
    """A thumbs vote, stored next to the message it rates. This is the eval loop."""
    import hashlib
    import json

    seed = hashlib.sha256((question + "\x00" + answer[:500]).encode("utf-8")).hexdigest()[:32]
    sid = touch_session(FEEDBACK_NS + seed)
    if sid is None:
        return
    _query(
        "insert into agent.messages (session_id, role, content, meta) values (%s, 'user', %s, %s)",
        (
            sid,
            json.dumps(
                {
                    "vote": "up" if str(vote).lower() in ("up", "1", "👍", "like") else "down",
                    "comment": (comment or "")[:400],
                    "question": (question or "")[:400],
                    "answer": (answer or "")[:800],
                    "model": model or "",
                    "latency": round(float(latency or 0), 2),
                },
                ensure_ascii=False,
            ),
            json.dumps({"feedback": True}),
        ),
    )


def feedback_summary(limit: int = 12) -> dict:
    """Totals plus the worst-rated answers, for /admin."""
    import json

    rows = _query(
        "select content, created_at from agent.messages where role = 'user' "
        "and session_id in (select session_id from agent.messages where meta->>'feedback' = 'true') "
        "order by created_at desc limit 500",
        fetch=True,
    ) or []
    up = down = 0
    worst = []
    for content, created in rows:
        try:
            item = json.loads(content)
        except Exception:  # noqa: BLE001
            continue
        if item.get("vote") == "up":
            up += 1
        else:
            down += 1
            worst.append((created, item))
    return {"up": up, "down": down, "total": up + down, "worst": worst[:limit]}


def list_sessions(limit: int = 100) -> list[dict[str, Any]]:
    rows = _query(
        "select s.id, s.created_at, s.last_seen, count(m.id) as messages, "
        "(select content from agent.messages where session_id = s.id and role = 'user' "
        " order by created_at asc, id asc limit 1) as first_message "
        "from agent.sessions s left join agent.messages m on m.session_id = s.id "
        "group by s.id, s.created_at, s.last_seen order by s.last_seen desc limit %s",
        (limit,),
        fetch=True,
    ) or []
    return [
        {
            "id": str(sid),
            "created_at": created,
            "last_seen": seen,
            "messages": int(count or 0),
            "first_message": first or "",
        }
        for sid, created, seen, count, first in rows
    ]


def transcript(session_id: str, limit: int = 400) -> list[dict[str, Any]]:
    rows = _query(
        "select role, content, created_at, meta from agent.messages "
        "where session_id = %s order by created_at asc, id asc limit %s",
        (session_id, limit),
        fetch=True,
    ) or []
    out = []
    for role, content, created, meta in rows:
        meta = meta or {}
        if isinstance(meta, str):
            try:
                import json

                meta = json.loads(meta)
            except Exception:  # noqa: BLE001
                meta = {}
        out.append({"role": role, "content": content, "created_at": created, "meta": meta})
    return out
