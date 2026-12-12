"""Which agent made the request being served, over HTTP: the gate sets it, the tools read it."""

from __future__ import annotations

from contextvars import ContextVar

AGENT: ContextVar[str | None] = ContextVar("videochain_agent", default=None)
