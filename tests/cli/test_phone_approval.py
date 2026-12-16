"""The phone's page (decision 0007), over real HTTP: each threat the decision says is stopped has a test."""

from __future__ import annotations

import re
from collections.abc import Iterator
from pathlib import Path

import httpx
import pytest

from tests.cli.test_cli import run
from videochain.config.settings import load
from videochain.frontend.phone_approval import COOKIE, PhonePages
from videochain.frontend.wiring import chain_for

HOST = "my-pc.tail1234.ts.net"
VIA_TAILSCALE = {"Host": HOST, "Tailscale-User-Login": "moi@example.com"}
PHONE = f"https://{HOST}"


@pytest.fixture
def waiting(home: Path, clip: Path) -> Path:
    """A video whose post waits for the person's yes."""
    assert run(home, "add", str(clip), "--to", "local", "--notes", "Fresh bread") == 0
    assert run(home, "draft", "1") == 0
    return home


@pytest.fixture
def pages(waiting: Path) -> Iterator[tuple[PhonePages, list[int]]]:
    sent: list[int] = []
    phone = PhonePages(waiting, HOST, 0, sent.append)
    phone.start()
    yield phone, sent
    phone.close()


def at(phone: PhonePages, path: str) -> str:
    return f"http://127.0.0.1:{phone.port}{path}"


def computer(phone: PhonePages) -> dict[str, str]:
    return {"Host": f"127.0.0.1:{phone.port}", "Origin": phone.local_origin}


def pair(phone: PhonePages, name: str = "Moi's phone") -> str:
    """Pair a phone the way a person does, and return its key."""
    shown = httpx.post(at(phone, "/pair"), headers=computer(phone), data={"go": "1"}).text
    code = re.search(r"/pair\?code=([A-Za-z0-9_\-]+)", shown)
    assert code is not None and "<svg" in shown  # the QR code
    form = httpx.get(at(phone, f"/pair?code={code.group(1)}"), headers=VIA_TAILSCALE)
    assert form.status_code == 200 and "Pair this phone" in form.text
    answer = httpx.post(
        at(phone, "/pair"), headers={**VIA_TAILSCALE, "Origin": PHONE}, data={"code": code.group(1), "name": name}
    )
    assert answer.status_code == 303
    cookie = answer.headers["Set-Cookie"]
    for part in ("Secure", "HttpOnly", "SameSite=Strict", "Path=/"):
        assert part in cookie
    return cookie.split(";", 1)[0].split("=", 1)[1]


def with_key(key: str) -> dict[str, str]:
    return {**VIA_TAILSCALE, "Cookie": f"{COOKIE}={key}"}


def digest_of(page: str) -> str:
    return page.split('name="digest" value="', 1)[1].split('"', 1)[0]


def state(home: Path, target: int) -> str:
    with chain_for(load(home)) as ctx:
        return ctx.targets.get(target).state.value


def test_a_paired_phone_sees_the_post_and_approves_it(pages: tuple[PhonePages, list[int]], waiting: Path) -> None:
    phone, sent = pages
    key = pair(phone)
    listed = httpx.get(at(phone, "/"), headers=with_key(key))
    assert listed.status_code == 200 and "Waiting for your yes" in listed.text and "Fresh bread" in listed.text
    assert httpx.get(at(phone, "/video/1"), headers=with_key(key)).content[:12]  # the film plays
    answer = httpx.post(
        at(phone, "/approve"),
        headers={**with_key(key), "Origin": PHONE},
        data={"post": "1", "digest": digest_of(listed.text), "decision": "approve"},
    )
    assert "approved. It goes out by itself." in answer.text
    assert sent == [1] and state(waiting, 1) == "approved"
    with chain_for(load(waiting)) as ctx:
        approved = [e for e in ctx.events.for_target(1) if e.kind == "approve"]
    assert approved[-1].detail["via"] == "phone 1: Moi's phone (moi@example.com)"
    again = httpx.post(
        at(phone, "/approve"),
        headers={**with_key(key), "Origin": PHONE},
        data={"post": "1", "digest": digest_of(listed.text), "decision": "approve"},
    )
    assert "Nothing was approved" in again.text and sent == [1]  # a second press changes nothing


def test_a_leaked_address_opens_nothing(pages: tuple[PhonePages, list[int]], waiting: Path) -> None:
    phone, sent = pages
    key = pair(phone)
    digest = digest_of(httpx.get(at(phone, "/"), headers=with_key(key)).text)
    for headers in (VIA_TAILSCALE, {**VIA_TAILSCALE, "Cookie": f"{COOKIE}=an-agent-key-or-a-guess"}):
        assert httpx.get(at(phone, "/"), headers=headers).status_code == 401
        assert httpx.get(at(phone, "/video/1"), headers=headers).status_code == 401
        refused = httpx.post(
            at(phone, "/approve"), headers={**headers, "Origin": PHONE}, data={"post": "1", "digest": digest}
        )
        assert refused.status_code == 401
    assert sent == [] and state(waiting, 1) == "drafted"


def test_the_open_internet_and_other_sites_are_refused(pages: tuple[PhonePages, list[int]], waiting: Path) -> None:
    phone, sent = pages
    key = pair(phone)
    digest = digest_of(httpx.get(at(phone, "/"), headers=with_key(key)).text)
    funnel = {"Host": HOST, "Cookie": f"{COOKIE}={key}"}  # Funnel (public) never adds the Tailscale user
    assert httpx.get(at(phone, "/"), headers=funnel).status_code == 421
    rebound = {**with_key(key), "Host": "evil.example"}
    assert httpx.get(at(phone, "/"), headers=rebound).status_code == 421
    other_site = httpx.post(
        at(phone, "/approve"),
        headers={**with_key(key), "Origin": "https://evil.example"},
        data={"post": "1", "digest": digest},
    )
    assert other_site.status_code == 403 and sent == [] and state(waiting, 1) == "drafted"


def test_only_the_person_at_the_computer_pairs_or_removes_a_phone(pages: tuple[PhonePages, list[int]]) -> None:
    phone, _ = pages
    assert "Your phones" in httpx.get(at(phone, "/"), headers=computer(phone)).text
    proxied = {**computer(phone), "X-Forwarded-For": "100.64.0.2"}
    assert httpx.post(at(phone, "/pair"), headers=proxied, data={"go": "1"}).status_code == 421
    via_phone = {**VIA_TAILSCALE, "Origin": PHONE}
    assert "<svg" not in httpx.post(at(phone, "/pair"), headers=via_phone, data={"code": "x", "name": "y"}).text
    other_site = {**computer(phone), "Origin": "https://evil.example"}
    assert httpx.post(at(phone, "/pair"), headers=other_site, data={"go": "1"}).status_code == 403
    key = pair(phone)
    listed = httpx.get(at(phone, "/"), headers=computer(phone)).text
    assert "Moi&#x27;s phone" in listed
    removed = httpx.post(at(phone, "/remove"), headers=computer(phone), data={"device": "1"})
    assert "cannot approve anything now" in removed.text
    assert httpx.get(at(phone, "/"), headers=with_key(key)).status_code == 401


def test_a_copied_pairing_code_works_once(pages: tuple[PhonePages, list[int]]) -> None:
    phone, _ = pages
    shown = httpx.post(at(phone, "/pair"), headers=computer(phone), data={"go": "1"}).text
    code = re.search(r"/pair\?code=([A-Za-z0-9_\-]+)", shown)
    assert code is not None
    data = {"code": code.group(1), "name": "first"}
    assert httpx.post(at(phone, "/pair"), headers={**VIA_TAILSCALE, "Origin": PHONE}, data=data).status_code == 303
    second = httpx.post(at(phone, "/pair"), headers={**VIA_TAILSCALE, "Origin": PHONE}, data=data)
    assert second.status_code == 403 and "Set-Cookie" not in second.headers
    spent = httpx.get(at(phone, f"/pair?code={code.group(1)}"), headers=VIA_TAILSCALE)
    assert spent.status_code == 410 and "has run out" in spent.text and "<form" not in spent.text


def test_a_post_changed_after_the_phone_showed_it_is_not_approved(
    pages: tuple[PhonePages, list[int]], waiting: Path
) -> None:
    phone, sent = pages
    key = pair(phone)
    digest = digest_of(httpx.get(at(phone, "/"), headers=with_key(key)).text)
    assert run(waiting, "edit", "1", "--text", "Changed after the phone looked") == 0
    answer = httpx.post(
        at(phone, "/approve"), headers={**with_key(key), "Origin": PHONE}, data={"post": "1", "digest": digest}
    )
    assert "Nothing was approved" in answer.text and sent == [] and state(waiting, 1) == "drafted"


def test_localhost_tries_the_phone_page_on_this_computer_without_tailscale(waiting: Path) -> None:
    phone = PhonePages(waiting, "localhost", 0, lambda _: None)
    phone.start()
    try:
        page = httpx.get(at(phone, "/"), headers={"Host": f"localhost:{phone.port}"})
        assert page.status_code == 401 and "not paired" in page.text
        assert phone.phone_origin == f"http://localhost:{phone.port}"
    finally:
        phone.close()


def test_pair_a_phone_works_from_a_real_form_with_an_empty_body(pages: tuple[PhonePages, list[int]]) -> None:
    phone, _ = pages
    headers = {**computer(phone), "Content-Type": "application/x-www-form-urlencoded"}
    shown = httpx.post(at(phone, "/pair"), headers=headers, content=b"")
    assert shown.status_code == 200 and "<svg" in shown.text


def test_the_phone_host_is_a_bare_name() -> None:
    from videochain.frontend.phone_approval import phone_host

    assert phone_host(" https://My-PC.tail1234.ts.net/ ") == "my-pc.tail1234.ts.net"
    for wrong in ("my-pc.ts.net:443", "my pc", "https://x.ts.net/path", ""):
        with pytest.raises(ValueError, match="this computer's name only"):
            phone_host(wrong)


def test_the_agenda_points_to_the_phone_only_while_its_page_is_served(
    pages: tuple[PhonePages, list[int]], waiting: Path, tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    from videochain.frontend.agenda import agenda_text

    phone, _ = pages
    monkeypatch.setenv("VIDEOCHAIN_VIDEOS", str(tmp_path / "none"))
    with chain_for(load(waiting)) as ctx:
        assert "paired phone" not in agenda_text(load(waiting), ctx, tmp_path / "none")
    pair(phone)
    with chain_for(load(waiting)) as ctx:
        assert "paired phone" in agenda_text(load(waiting), ctx, tmp_path / "none")
    phone.close()
    with chain_for(load(waiting)) as ctx:
        assert "paired phone" not in agenda_text(load(waiting), ctx, tmp_path / "none")
