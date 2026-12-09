import base64
import hashlib
import socket
import threading
import time
import warnings
from collections.abc import Callable
from datetime import timedelta
from typing import Any
from urllib.parse import parse_qs, urlparse

import httpx
import pytest

from tests.factories import NOW
from videochain.auth import oauth
from videochain.auth.tokens import TokenSet
from videochain.domain.errors import ErrorKind, PlatformError
from videochain.domain.oauth import OAuthSpec

SPEC = OAuthSpec(
    authorize_url="https://auth.example/authorize", token_url="https://auth.example/token", scopes=("a", "b")
)
TIKTOK = OAuthSpec(
    authorize_url="https://www.tiktok.com/v2/auth/authorize/",
    token_url="https://open.tiktokapis.com/v2/oauth/token/",
    scopes=("user.info.basic", "video.publish"),
    pkce="hex",
    client_id_param="client_key",
    scope_separator=",",
)


def test_pkce_s256_is_base64url_of_the_sha256() -> None:
    verifier, challenge = oauth.pkce_pair("S256")
    assert verifier is not None
    expected = base64.urlsafe_b64encode(hashlib.sha256(verifier.encode()).digest()).rstrip(b"=").decode()
    assert challenge == expected


def test_pkce_hex_for_tiktok() -> None:
    verifier, challenge = oauth.pkce_pair("hex")
    assert verifier is not None
    assert challenge == hashlib.sha256(verifier.encode()).hexdigest()


def test_authorize_url_uses_the_platform_names() -> None:
    query = parse_qs(urlparse(oauth.authorize_url(TIKTOK, "key1", "st", "ch")).query)
    assert query["client_key"] == ["key1"]
    assert query["scope"] == ["user.info.basic,video.publish"]
    assert query["redirect_uri"] == ["http://localhost:8765/callback"]
    assert query["code_challenge_method"] == ["S256"]


@pytest.fixture(scope="module", autouse=True)
def first_loopback_connection() -> None:
    """Experiment for macOS CI, where only a process's first loopback connection hung (ConnectTimeout, Dec 9
    2026) while every later one worked. Opens and connects a throwaway listener before the tests, and warns
    with the time it took, so the CI log shows whether the first connection is the slow one."""
    started = time.monotonic()
    with socket.socket() as listener:
        listener.bind(("127.0.0.1", 0))
        listener.listen()
        try:
            socket.create_connection(listener.getsockname(), timeout=60).close()
            outcome = "connected"
        except OSError as exc:
            outcome = f"{type(exc).__name__}: {exc}"
    took = time.monotonic() - started
    if took > 1 or outcome != "connected":
        warnings.warn(f"first loopback connection: {outcome} after {took:.1f} s", stacklevel=1)


def free_port() -> int:
    with socket.socket() as s:
        s.bind(("127.0.0.1", 0))
        return int(s.getsockname()[1])


QUICK = timedelta(seconds=30)  # a test that would wait 5 minutes fails in 30 s, with the helper's reason


def retry(action: Callable[[], object], label: str, seconds: float = 20) -> bool:
    """Run `action` until it gets through to the server under test; a cold CI runner can take seconds.
    Prints why it gave up (pytest shows it if the test fails); a failure no retry can fix ends it at once."""
    deadline = time.monotonic() + seconds
    while True:
        try:
            action()
            return True
        except (OSError, httpx.TransportError) as exc:
            if time.monotonic() > deadline:
                print(f"{label} gave up after {seconds} s: {type(exc).__name__}: {exc}")
                return False
            time.sleep(0.05)
        except Exception as exc:
            print(f"{label} failed: {type(exc).__name__}: {exc}")
            return False


def later(action: Callable[[], object]) -> None:
    """Run `action` from another thread once the server under test is listening."""
    threading.Thread(target=retry, args=(action, "later"), daemon=True).start()


def hit_later(*urls: str) -> None:
    """Request each URL in order, from another thread; each is retried on its own, never replayed."""

    def go() -> None:
        for url in urls:
            # trust_env=False: a proxy set on the machine must not intercept a loopback request
            if not retry(lambda u=url: httpx.get(u, timeout=5, trust_env=False), f"hit_later {url}"):
                return

    threading.Thread(target=go, daemon=True).start()


def test_the_loopback_server_returns_the_code() -> None:
    port = free_port()
    hit_later(f"http://127.0.0.1:{port}/callback?code=C1&state=S1")
    assert oauth.wait_for_code("S1", timeout=QUICK, port=port) == "C1"


def test_a_wrong_state_is_ignored_and_the_wait_goes_on() -> None:
    port = free_port()
    hit_later(
        f"http://127.0.0.1:{port}/callback?code=EVIL&state=OLD", f"http://127.0.0.1:{port}/callback?code=C1&state=S1"
    )
    assert oauth.wait_for_code("S1", timeout=QUICK, port=port) == "C1"


def test_only_a_wrong_state_times_out() -> None:
    port = free_port()
    hit_later(f"http://127.0.0.1:{port}/callback?code=EVIL&state=OLD")
    with pytest.raises(PlatformError, match="in time"):
        oauth.wait_for_code("S1", timeout=timedelta(milliseconds=500), port=port)


def test_a_refusal_from_the_platform_is_reported() -> None:
    port = free_port()
    hit_later(f"http://127.0.0.1:{port}/callback?error=access_denied&state=S1")
    with pytest.raises(PlatformError, match="access_denied"):
        oauth.wait_for_code("S1", timeout=QUICK, port=port)


def test_a_stray_request_does_not_end_the_wait() -> None:
    port = free_port()
    hit_later(f"http://127.0.0.1:{port}/favicon.ico", f"http://127.0.0.1:{port}/callback?code=C1&state=S1")
    assert oauth.wait_for_code("S1", timeout=QUICK, port=port) == "C1"


def test_a_silent_connection_does_not_block_the_callback() -> None:
    port = free_port()
    idle: list[socket.socket] = []
    later(lambda: idle.append(socket.create_connection(("127.0.0.1", port))))  # connects, then says nothing
    hit_later(f"http://127.0.0.1:{port}/callback?code=C1&state=S1")
    try:
        assert oauth.wait_for_code("S1", timeout=QUICK, port=port) == "C1"
    finally:
        for s in idle:
            s.close()


def test_no_answer_times_out_with_a_clear_message() -> None:
    with pytest.raises(PlatformError, match="in time"):
        oauth.wait_for_code("S1", timeout=timedelta(milliseconds=200), port=free_port())


def test_a_busy_port_says_so() -> None:
    with socket.socket() as taken:
        taken.bind(("127.0.0.1", 0))
        taken.listen()
        port = int(taken.getsockname()[1])
        with pytest.raises(PlatformError, match="in use"):
            oauth.wait_for_code("S1", timeout=QUICK, port=port)


def token_server(seen: list[dict[str, Any]], body: dict[str, Any]) -> httpx.Client:
    def handle(request: httpx.Request) -> httpx.Response:
        seen.append({k: v[0] for k, v in parse_qs(request.content.decode()).items()})
        return httpx.Response(200, json=body)

    return httpx.Client(transport=httpx.MockTransport(handle))


def test_connect_exchanges_the_code_with_the_verifier() -> None:
    seen: list[dict[str, Any]] = []
    http = token_server(seen, {"access_token": "A", "refresh_token": "R", "expires_in": 3600})
    data = oauth.connect(
        SPEC, "cid", "csecret", http, lambda: NOW, open_browser=lambda url: None, wait=lambda state: "CODE"
    )
    assert data["access_token"] == "A"
    form = seen[0]
    assert (form["code"], form["grant_type"], form["client_secret"]) == ("CODE", "authorization_code", "csecret")
    assert len(form["code_verifier"]) >= 43


def connect_with(body: dict[str, Any]) -> dict[str, Any]:
    http = token_server([], body)
    return oauth.connect(SPEC, "cid", None, http, lambda: NOW, open_browser=lambda url: None, wait=lambda s: "CODE")


@pytest.mark.parametrize("scope", ["a b", "a,b", "b,a,extra"])
def test_connect_accepts_every_requested_scope_in_any_separator(scope: str) -> None:
    assert connect_with({"access_token": "A", "scope": scope})["access_token"] == "A"


def test_connect_refuses_a_login_that_unticked_a_scope() -> None:
    with pytest.raises(PlatformError) as err:
        connect_with({"access_token": "A", "scope": "a"})
    assert err.value.kind is ErrorKind.AUTH and "b" in err.value.reason


def test_connect_without_a_scope_field_cannot_tell_and_goes_on() -> None:
    assert connect_with({"access_token": "A"})["access_token"] == "A"


def test_tokens_from_reads_expiry_and_extras() -> None:
    tokens = oauth.tokens_from({"access_token": "A", "expires_in": 60, "open_id": "u1"}, NOW)
    assert tokens.expires_at is not None
    assert (tokens.expires_at - NOW).total_seconds() == 60
    assert tokens.extra == {"open_id": "u1"}


def test_refresh_keeps_the_old_refresh_token_when_not_rotated() -> None:
    seen: list[dict[str, Any]] = []
    http = token_server(seen, {"access_token": "A2", "expires_in": 3600})
    fresh = oauth.refresh(SPEC, "cid", None, http, TokenSet("A1", "R1", NOW), NOW)
    assert (fresh.access_token, fresh.refresh_token) == ("A2", "R1")
    assert seen[0]["grant_type"] == "refresh_token"


def test_a_token_error_never_echoes_the_response_body() -> None:
    http = httpx.Client(transport=httpx.MockTransport(lambda r: httpx.Response(400, json={"secret": "SENTINEL"})))
    with pytest.raises(PlatformError) as err:
        oauth.post_token(http, SPEC, {}, "cid", "SENTINEL-SECRET")
    assert "SENTINEL" not in str(err.value)


@pytest.mark.parametrize(
    ("status", "body", "says"),
    [
        (401, {"error": "invalid_client", "error_description": "Unauthorized"}, "--new-secret"),
        (401, {}, "--new-secret"),  # a 401 with no code is still a client-authentication failure
        (400, {"error": "invalid_grant"}, "connect again"),
        (200, {"error": "invalid_client"}, "--new-secret"),  # some platforms answer errors with 200
        (500, ["not", "an", "object"], "HTTP 500"),  # a body that is not a JSON object
    ],
)
def test_a_failed_token_request_says_what_to_do(status: int, body: object, says: str) -> None:
    http = httpx.Client(transport=httpx.MockTransport(lambda r: httpx.Response(status, json=body)))
    with pytest.raises(PlatformError) as err:
        oauth.post_token(http, SPEC, {"code": "c"}, "cid", "SENTINEL-SECRET")
    assert err.value.kind is ErrorKind.AUTH and says in err.value.reason
    assert "SENTINEL-SECRET" not in err.value.reason


def test_the_loopback_server_also_answers_on_ipv6_where_it_exists() -> None:
    if not socket.has_ipv6:
        pytest.skip("no IPv6 on this machine")
    try:
        with socket.socket(socket.AF_INET6) as probe:
            probe.bind(("::1", 0))
    except OSError:
        pytest.skip("no IPv6 loopback on this machine")
    port = free_port()
    hit_later(f"http://[::1]:{port}/callback?code=C6&state=S6")
    assert oauth.wait_for_code("S6", timeout=QUICK, port=port) == "C6"
