"""Pick the storage backend at runtime: DB_BACKEND=d1 for Cloudflare, anything else for Postgres.

Keeping both behind one module is what makes the cutover a flag flip instead of a
rebuild: the chat and admin code import `store` and never care which one answers.
"""

from __future__ import annotations

import importlib
import os

BACKEND = (os.environ.get("DB_BACKEND") or "postgres").strip().lower()
_MODULE = "d1" if BACKEND == "d1" else "db"
_backend = importlib.import_module(_MODULE)


def __getattr__(name):
    return getattr(_backend, name)
