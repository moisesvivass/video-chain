"""Recognise credentials by their shape, so the chain can refuse one put where it does not belong.

Best effort, never proof: a value that matches nothing may still be secret. It is a guardrail for honest
mistakes (a secret pasted into the settings file), not a scanner for attacks. Names only are reported;
a matched value is never returned or printed."""

from __future__ import annotations

import re

# Shapes published by each provider, or seen in their docs. Prefix plus enough length to avoid words.
_SHAPES: tuple[tuple[str, re.Pattern[str]], ...] = (
    ("a Google client secret", re.compile(r"GOCSPX-[A-Za-z0-9_-]{10,}")),
    ("a Google access token", re.compile(r"ya29\.[A-Za-z0-9_-]{20,}")),
    ("a Google refresh token", re.compile(r"1//0[A-Za-z0-9_-]{20,}")),
    ("an Anthropic API key", re.compile(r"sk-ant-[A-Za-z0-9_-]{20,}")),
    ("a Meta access token", re.compile(r"\bEAA[A-Za-z0-9]{30,}")),
    ("an Instagram access token", re.compile(r"\bIG(?:AA|QV)[A-Za-z0-9_-]{30,}")),
    ("a TikTok token", re.compile(r"\b(?:act|rft)\.[A-Za-z0-9!*_-]{20,}")),
    ("a Pinterest token", re.compile(r"\bpina_[A-Za-z0-9]{20,}")),
    ("a GitHub token", re.compile(r"\bgh[pousr]_[A-Za-z0-9]{30,}")),
    ("a private key", re.compile(r"-----BEGIN [A-Z ]*PRIVATE KEY-----")),
)


def secret_kind(text: str) -> str | None:
    """What kind of credential `text` contains, by shape, or None."""
    for kind, shape in _SHAPES:
        if shape.search(text):
            return kind
    return None


def paste_problem(pasted: str, client_id: str = "") -> str | None:
    """Why a pasted secret is surely wrong, in words that never repeat it; None if it may be right."""
    if not pasted:
        return "nothing was pasted"
    if any(ch.isspace() for ch in pasted):
        return "it contains spaces or line breaks: copy the secret alone"
    if client_id and pasted == client_id:
        return "that is the client ID, not the client secret"
    return None
