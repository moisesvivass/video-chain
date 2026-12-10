import stat
import sys
from collections.abc import Iterator
from contextlib import contextmanager
from datetime import timedelta
from pathlib import Path

import pytest

from tests.factories import NOW
from tests.fakes import FixedClock, MemoryStore
from videochain.auth.secrets import FileStore, secret_name
from videochain.auth.tokens import StoredTokens, TokenSet
from videochain.domain.errors import ErrorKind, PlatformError


def test_file_store_round_trip(tmp_path: Path) -> None:
    store = FileStore(tmp_path / "secrets.json")
    store.set("a", "1")
    store.set("b", "2")
    store.delete("a")
    assert (store.get("a"), store.get("b"), store.names()) == (None, "2", ["b"])


@pytest.mark.skipif(sys.platform == "win32", reason="POSIX file modes")
def test_file_store_is_owner_only(tmp_path: Path) -> None:
    store = FileStore(tmp_path / "secrets.json")
    store.set("a", "1")
    assert stat.S_IMODE(store.path.stat().st_mode) == 0o600


def test_secret_names_follow_one_scheme() -> None:
    assert secret_name("youtube", "UC1", "token") == "youtube:UC1:token"


def test_token_repr_never_shows_values() -> None:
    tokens = TokenSet(access_token="SENTINEL-ACCESS", refresh_token="SENTINEL-REFRESH", extra={"k": "SENTINEL-X"})
    assert "SENTINEL" not in repr(tokens)


def test_token_json_round_trip() -> None:
    tokens = TokenSet("a", "r", NOW, {"open_id": "x"})
    assert TokenSet.from_json(tokens.to_json()) == tokens


def provider(refresh: object = None) -> tuple[StoredTokens, FixedClock]:
    clock = FixedClock()
    refreshers = {"tiktok": refresh} if refresh else {}
    return StoredTokens(MemoryStore(), clock, refreshers), clock  # type: ignore[arg-type]


def test_a_missing_token_is_an_auth_error_that_says_what_to_run() -> None:
    tokens, _ = provider()
    with pytest.raises(PlatformError) as err:
        tokens.access_token("tiktok", "me")
    assert err.value.kind is ErrorKind.AUTH
    assert err.value.reason == "tiktok is not connected: connect tiktok first"  # no command: it reaches a chat


def test_a_fresh_token_is_returned_as_is() -> None:
    tokens, _ = provider()
    tokens.save("tiktok", "me", TokenSet("a1", "r1", NOW + timedelta(hours=1)))
    assert tokens.access_token("tiktok", "me") == "a1"


def test_an_expiring_token_is_refreshed_and_the_rotated_one_saved() -> None:
    calls: list[TokenSet] = []

    def refresh(old: TokenSet) -> TokenSet:
        calls.append(old)
        return TokenSet("a2", "r2", NOW + timedelta(hours=2))

    tokens, _ = provider(refresh)
    tokens.save("tiktok", "me", TokenSet("a1", "r1", NOW + timedelta(minutes=2)))
    assert tokens.access_token("tiktok", "me") == "a2"
    assert len(calls) == 1
    saved = tokens.load("tiktok", "me")
    assert saved is not None
    assert saved.refresh_token == "r2"


def test_an_expired_token_without_refresh_is_an_auth_error() -> None:
    tokens, clock = provider()
    tokens.save("tiktok", "me", TokenSet("a1", None, NOW + timedelta(hours=1)))
    clock.advance(timedelta(hours=2))
    with pytest.raises(PlatformError) as err:
        tokens.access_token("tiktok", "me")
    assert err.value.kind is ErrorKind.AUTH
    assert err.value.reason == "the tiktok sign-in expired: connect tiktok again"


def test_a_refresh_done_by_another_process_while_waiting_is_used_not_repeated() -> None:
    calls: list[TokenSet] = []

    def refresh(old: TokenSet) -> TokenSet:
        calls.append(old)
        return TokenSet("a3", "r3", NOW + timedelta(hours=2))

    store = MemoryStore()

    @contextmanager
    def other_process_refreshed_first() -> Iterator[None]:
        tokens.save("tiktok", "me", TokenSet("a2", "r2", NOW + timedelta(hours=2)))
        yield

    tokens = StoredTokens(store, FixedClock(), {"tiktok": refresh}, guard=other_process_refreshed_first)
    tokens.save("tiktok", "me", TokenSet("a1", "r1", NOW + timedelta(minutes=2)))
    assert tokens.access_token("tiktok", "me") == "a2"
    assert calls == []
