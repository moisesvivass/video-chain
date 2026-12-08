"""Every platform the chain can publish to, with how to build its adapter and how it connects."""

from __future__ import annotations

from collections.abc import Callable
from dataclasses import dataclass
from datetime import datetime

import httpx

from ..domain.oauth import OAuthSpec
from ..domain.ports import Platform, TokenProvider
from . import meta, pinterest, tiktok, youtube
from .facebook import FacebookPlatform
from .instagram import InstagramPlatform
from .pinterest import PinterestPlatform
from .tiktok import TikTokPlatform
from .youtube import YouTubePlatform

type Factory = Callable[[httpx.Client, TokenProvider, str, Callable[[], datetime]], Platform]


@dataclass(frozen=True)
class Kit:
    build: Factory
    oauth: OAuthSpec
    app: str  # the developer app (and so the client secret) it uses: Facebook and Instagram share Meta's
    page_tokens: bool = False  # one login yields a token per Facebook Page and linked Instagram account


KITS: dict[str, Kit] = {
    "youtube": Kit(YouTubePlatform, youtube.OAUTH, "youtube"),
    "tiktok": Kit(TikTokPlatform, tiktok.OAUTH, "tiktok"),
    "pinterest": Kit(PinterestPlatform, pinterest.OAUTH, "pinterest"),
    "facebook": Kit(FacebookPlatform, meta.OAUTH, "meta", page_tokens=True),
    "instagram": Kit(InstagramPlatform, meta.OAUTH, "meta", page_tokens=True),
}
