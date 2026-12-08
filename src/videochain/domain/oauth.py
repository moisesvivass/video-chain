"""How a platform does OAuth: pure data that each adapter declares and `auth.oauth` runs."""

from __future__ import annotations

from collections.abc import Mapping
from dataclasses import dataclass, field
from typing import Literal

# localhost is what worked in practice with Google, TikTok and Pinterest; the server itself listens on 127.0.0.1.
REDIRECT_HOST = "localhost"
REDIRECT_PORT = 8765
REDIRECT_PATH = "/callback"


@dataclass(frozen=True)
class OAuthSpec:
    authorize_url: str
    token_url: str
    scopes: tuple[str, ...]
    pkce: Literal["S256", "hex", None] = "S256"  # TikTok hex-encodes the SHA-256 challenge
    client_id_param: str = "client_id"  # TikTok calls it client_key
    scope_separator: str = " "
    authorize_params: Mapping[str, str] = field(default_factory=dict)
    client_auth: Literal["form", "basic"] = "form"  # Pinterest wants HTTP Basic on its token endpoint

    @property
    def redirect_uri(self) -> str:
        return f"http://{REDIRECT_HOST}:{REDIRECT_PORT}{REDIRECT_PATH}"
