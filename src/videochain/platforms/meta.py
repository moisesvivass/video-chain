"""What Facebook Page Reels and Instagram Reels share: the Graph API version, its error table, the rupload
upload and one Facebook Login for Business app that can publish to both.

Facts: docs/platforms/facebook.md and docs/platforms/instagram.md."""

from __future__ import annotations

import json
import time
from collections.abc import Callable, Iterator, Mapping
from dataclasses import dataclass, field
from datetime import UTC, datetime, timedelta
from pathlib import Path
from typing import Any

import httpx

from ..domain.errors import ErrorKind, PlatformError
from ..domain.oauth import OAuthSpec
from ..domain.ports import TokenProvider
from ._http import REASON_MAX, Api, FileFrom, bearer, json_body, named, reason_of, retry_after

GRAPH_VERSION = "v27.0"
GRAPH = f"https://graph.facebook.com/{GRAPH_VERSION}"
RUPLOAD = "https://rupload.facebook.com"

OAUTH = OAuthSpec(
    authorize_url=f"https://www.facebook.com/{GRAPH_VERSION}/dialog/oauth",
    token_url=f"{GRAPH}/oauth/access_token",
    scopes=(
        "pages_show_list",  # find the Page and its token (GET /me/accounts)
        "pages_read_engagement",  # read the Page's videos back
        "pages_manage_posts",  # publish Reels to the Page
        "instagram_basic",  # read the linked Instagram account and its media
        "instagram_content_publish",  # publish Instagram Reels
        "business_management",  # added by Meta to every Page app; needed for Pages held in a business portfolio
    ),
    pkce=None,  # UNVERIFIED: PKCE is not documented for the manual flow; the code exchange uses the app secret
    scope_separator=",",
    authorize_params={"auth_type": "rerequest"},  # ask again for a permission the person declined before
)

# Graph error table. A subcode is more specific than its code, so it wins.
_BY_SUBCODE: Mapping[int, ErrorKind] = {
    # Facebook Login
    458: ErrorKind.AUTH,
    459: ErrorKind.AUTH,
    460: ErrorKind.AUTH,
    463: ErrorKind.AUTH,
    464: ErrorKind.AUTH,
    467: ErrorKind.AUTH,
    492: ErrorKind.AUTH,
    # Facebook Reels specs
    1363040: ErrorKind.INVALID,
    1363127: ErrorKind.INVALID,
    1363128: ErrorKind.INVALID,
    1363129: ErrorKind.INVALID,
    # Instagram publishing
    2207001: ErrorKind.TRANSIENT,
    2207003: ErrorKind.TRANSIENT,
    2207008: ErrorKind.TRANSIENT,
    2207027: ErrorKind.TRANSIENT,  # not ready: the adapter polls again
    2207032: ErrorKind.TRANSIENT,
    2207053: ErrorKind.TRANSIENT,
    2207042: ErrorKind.LIMIT,
    2207006: ErrorKind.AUTH,
    2207050: ErrorKind.AUTH,
    2207010: ErrorKind.INVALID,
    2207020: ErrorKind.INVALID,
    2207023: ErrorKind.INVALID,
    2207026: ErrorKind.INVALID,
    2207040: ErrorKind.INVALID,
    2207052: ErrorKind.INVALID,
    2207057: ErrorKind.INVALID,
    2207051: ErrorKind.UNCERTAIN,  # treated as spam: never retried automatically
}
_BY_CODE: Mapping[int, ErrorKind] = {
    1: ErrorKind.TRANSIENT,
    2: ErrorKind.TRANSIENT,
    6000: ErrorKind.TRANSIENT,
    9007: ErrorKind.TRANSIENT,
    4: ErrorKind.LIMIT,
    9: ErrorKind.LIMIT,
    17: ErrorKind.LIMIT,
    32: ErrorKind.LIMIT,  # UNVERIFIED for Instagram
    341: ErrorKind.LIMIT,
    368: ErrorKind.LIMIT,
    613: ErrorKind.LIMIT,  # UNVERIFIED for Instagram
    80001: ErrorKind.LIMIT,
    80002: ErrorKind.LIMIT,  # Instagram
    3: ErrorKind.AUTH,
    10: ErrorKind.AUTH,
    25: ErrorKind.AUTH,
    102: ErrorKind.AUTH,
    190: ErrorKind.AUTH,
    100: ErrorKind.INVALID,
    104: ErrorKind.INVALID,
    352: ErrorKind.INVALID,
    506: ErrorKind.INVALID,
    9004: ErrorKind.INVALID,
    36004: ErrorKind.INVALID,
}
# rupload answers with `debug_info.type` instead of a Graph error. UNVERIFIED: the exact body shape.
_BY_UPLOAD_TYPE: Mapping[str, ErrorKind] = {
    "OffsetInvalidError": ErrorKind.TRANSIENT,
    "PartialRequestError": ErrorKind.TRANSIENT,
    "ProcessingFailedError": ErrorKind.UNCERTAIN,
}


def kind_of(code: int | None, subcode: int | None) -> ErrorKind | None:
    """The table's row for a Graph error code and subcode, or None."""
    if subcode is not None and subcode in _BY_SUBCODE:
        return _BY_SUBCODE[subcode]
    if code is None:
        return None
    if 200 <= code <= 299:  # a permission is missing
        return ErrorKind.AUTH
    return _BY_CODE.get(code)


def _int(value: object) -> int | None:
    return value if isinstance(value, int) else None


def _regain_at(response: httpx.Response, now: datetime) -> datetime | None:
    """When Meta says access comes back: the Business Use Case header (minutes), else Retry-After."""
    try:
        usage = json.loads(response.headers.get("X-Business-Use-Case-Usage", "{}"))
        minutes = max(
            (int(row.get("estimated_time_to_regain_access", 0)) for rows in usage.values() for row in rows),
            default=0,
        )
    except (ValueError, TypeError, AttributeError):
        minutes = 0
    return now + timedelta(minutes=minutes) if minutes > 0 else retry_after(response, now)


def classify(response: httpx.Response, now: datetime) -> PlatformError | None:
    """The Graph error table as an `Api` classifier. Unknown errors fall back to the HTTP status; a success
    body carries neither `error` nor `debug_info`, so it classifies as None."""
    body = json_body(response)
    debug = body.get("debug_info")
    if isinstance(debug, dict) and debug.get("type") in _BY_UPLOAD_TYPE:
        reason = f"HTTP {response.status_code}: {debug['type']}: {debug.get('message', '')}"
        return PlatformError(_BY_UPLOAD_TYPE[debug["type"]], reason[:REASON_MAX])
    error = body.get("error")
    if not isinstance(error, dict):
        return None
    kind = kind_of(_int(error.get("code")), _int(error.get("error_subcode")))
    if kind is None and error.get("is_transient") is True:
        kind = ErrorKind.TRANSIENT
    if kind is None:
        return None
    when = _regain_at(response, now) if kind is ErrorKind.LIMIT else None
    return PlatformError(kind, reason_of(response), when)


def rupload(api: Api, url: str, token: str, path: Path, offset: int = 0) -> None:
    """Send a local file (from `offset`) to a rupload session that already exists. It creates nothing, so a
    failure changes nothing durable; a transient one is raised at once rather than resending the whole file,
    and the next run resumes (Facebook from the bytes it reports, Instagram from 0)."""
    size = path.stat().st_size
    headers = {
        "Authorization": f"OAuth {token}",
        "offset": str(offset),
        "file_size": str(size),
        "Content-Length": str(size - offset),
    }
    api.call("POST", url, idempotent=True, retry=False, headers=headers, content=FileFrom(path, offset))


def graph_time(value: object) -> datetime | None:
    """A Graph timestamp ("2026-12-08T12:00:00+0000") or unix seconds, as an aware datetime."""
    if isinstance(value, int) and value > 0:
        return datetime.fromtimestamp(value, tz=UTC)
    if isinstance(value, str) and value:
        return datetime.fromisoformat(value)
    return None


def pages(api: Api, url: str, params: dict[str, str], headers: dict[str, str]) -> Iterator[dict[str, Any]]:
    """Every item of a Graph edge, following `paging.cursors.after` (never `paging.next`, whose URL carries
    the token). UNVERIFIED: standard cursor paging on these edges."""
    after: str | None = None
    while True:
        query = params | ({"after": after} if after else {})
        page = api.json("GET", url, idempotent=True, params=query, headers=headers)
        yield from page.get("data", [])
        paging = page.get("paging", {})
        after = paging.get("cursors", {}).get("after")
        if not after or "next" not in paging:
            return


@dataclass(frozen=True)
class PageAccess:
    """A Page the person manages, its Page token, and the Instagram account linked to it, if any."""

    page_id: str
    name: str
    token: str = field(repr=False)
    instagram_id: str | None


class GraphPlatform:
    """What the Facebook and Instagram adapters share: the Graph `Api`, the account's token and a field read."""

    name: str

    def __init__(
        self,
        http: httpx.Client,
        tokens: TokenProvider,
        account_id: str,
        now: Callable[[], datetime],
        sleep: Callable[[float], None] = time.sleep,
    ) -> None:
        self.http, self.tokens, self.account_id, self.now = http, tokens, account_id, now
        self.api = Api(http, classify, now, sleep)

    def account_name(self) -> str:
        query, auth = {"fields": "name,username"}, bearer(self._token())
        found = self.api.json(
            "GET", f"{GRAPH}/{self.account_id}", idempotent=True, retry=False, params=query, headers=auth
        )
        return named(found.get("name"), found.get("username"))

    def _token(self) -> str:
        return self.tokens.access_token(self.name, self.account_id)

    def _get(self, url: str, fields: str, **params: str) -> dict[str, Any]:
        query = {"fields": fields, **params}
        return self.api.json("GET", url, idempotent=True, params=query, headers=bearer(self._token()))


def granted(api: Api, user_token: str) -> list[str]:
    """The permissions the person actually granted: the login dialog lets them untick any."""
    items = pages(api, f"{GRAPH}/me/permissions", {}, bearer(user_token))
    return [str(item["permission"]) for item in items if item.get("status") == "granted"]


def page_access(api: Api, user_token: str) -> list[PageAccess]:
    """The Pages behind a long-lived user token. Page tokens obtained this way do not expire."""
    fields = {"fields": "id,name,access_token,instagram_business_account"}
    return [
        PageAccess(
            page_id=str(item["id"]),
            name=str(item.get("name", "")),
            token=str(item["access_token"]),
            instagram_id=str(item["instagram_business_account"]["id"])
            if item.get("instagram_business_account")
            else None,
        )
        for item in pages(api, f"{GRAPH}/me/accounts", fields, bearer(user_token))
        if item.get("access_token")
    ]
