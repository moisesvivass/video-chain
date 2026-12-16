"""The setup page, through real HTTP on 127.0.0.1: only its own page can send keys, a secret is never shown back,
and each network says where it stands."""

from __future__ import annotations

from collections.abc import Iterator

import httpx
import pytest

from videochain.config.settings import ConfigError
from videochain.frontend.onboard import NetworkSetup
from videochain.frontend.setup_page import EXPIRES_AFTER, SetupPages, Signing

TYPED = "SENTINEL-TYPED-KEY"


class Clock:
    def __init__(self) -> None:
        self.now = 1000.0

    def __call__(self) -> float:
        return self.now


class World:
    """What the page reads, and the sign-ins it starts."""

    def __init__(self) -> None:
        self.networks = [
            NetworkSetup("youtube", "todo", ("YouTube: client ID", "YouTube: client secret")),
            NetworkSetup("instagram", "ready"),
            NetworkSetup("tiktok", "todo", ("TikTok: client key", "TikTok: client secret")),
        ]
        self.signings: dict[str, Signing] = {}
        self.started: list[tuple[str, str, str]] = []

    def start(self, network: str, client_id: str, secret: str) -> None:
        self.started.append((network, client_id, secret))


@pytest.fixture
def clock() -> Clock:
    return Clock()


@pytest.fixture
def world() -> World:
    return World()


@pytest.fixture
def pages(world: World, clock: Clock) -> Iterator[SetupPages]:
    pages = SetupPages(lambda: world.networks, world.start, world.signings.get, clock=clock)
    yield pages
    pages.close()


def send(pages: SetupPages, url: str, origin: str | None = None, **form: str) -> httpx.Response:
    headers = {"Origin": origin if origin is not None else pages.origin}
    return httpx.post(url, data=form, headers=headers)


def test_the_page_walks_through_each_network_starting_with_youtube(pages: SetupPages) -> None:
    page = httpx.get(pages.open())
    assert page.status_code == 200
    body = page.text
    assert body.index("YouTube") < body.index("Instagram") < body.index("TikTok")
    assert "Start here" in body and "Ready to connect" in body
    assert "https://console.cloud.google.com/auth/overview/personal?clientType=desktop" in body
    assert 'type="password" name="client_secret"' in body
    assert "<script" not in body
    assert "default-src 'none'" in page.headers["Content-Security-Policy"]
    assert page.headers["Cache-Control"] == "no-store"


def test_keys_pasted_on_the_page_start_the_sign_in_and_are_never_shown_back(pages: SetupPages, world: World) -> None:
    url = pages.open()
    answer = send(pages, url, network="youtube", client_id="id.apps", client_secret=TYPED)
    assert answer.status_code == 303 and answer.headers["Location"].endswith("#youtube")
    assert world.started == [("youtube", "id.apps", TYPED)]
    world.signings["youtube"] = Signing("running")
    page = httpx.get(url).text
    assert TYPED not in page and "id.apps" not in page
    assert "Waiting for you to sign in" in page and 'http-equiv="refresh"' in page


def test_a_network_with_its_keys_signs_in_with_one_press(pages: SetupPages, world: World) -> None:
    url = pages.open()
    send(pages, url, network="instagram", client_id="planted.apps", client_secret=TYPED)
    assert world.started == [("instagram", "", "")]


def test_a_missing_key_is_asked_for_and_nothing_starts(pages: SetupPages, world: World) -> None:
    url = pages.open()
    send(pages, url, network="tiktok", client_id="key-only")
    send(pages, url, network="youtube")
    assert not world.started
    page = httpx.get(url).text
    assert "Paste the Client secret." in page
    assert "Paste the Client ID and the Client secret." in page
    send(pages, url, network="tiktok", client_id="k" * 600, client_secret=TYPED)
    assert not world.started and "That does not look like a key" in httpx.get(url).text


def test_only_the_keys_still_missing_are_asked_for(pages: SetupPages, world: World) -> None:
    """A client ID kept from before stays: the person pastes the secret alone, and the kept ID is used."""
    world.networks[0] = NetworkSetup("youtube", "todo", ("YouTube: client secret",))
    url = pages.open()
    page = httpx.get(url).text
    youtube = page[page.index('id="youtube"') : page.index('id="instagram"')]
    assert 'name="client_secret"' in youtube and 'name="client_id"' not in youtube
    send(pages, url, network="youtube", client_id="planted.apps", client_secret=TYPED)
    assert world.started == [("youtube", "", TYPED)]  # a key it did not ask for is not taken


def test_new_keys_wait_while_a_sign_in_is_open(pages: SetupPages, world: World) -> None:
    world.signings["tiktok"] = Signing("running")
    url = pages.open()
    send(pages, url, network="tiktok", client_id="key", client_secret=TYPED)
    assert not world.started
    world.signings.pop("tiktok")
    assert "A sign-in is already open in your browser" in httpx.get(url).text


def test_a_settings_file_that_does_not_load_is_explained(world: World) -> None:
    def broken() -> list[NetworkSetup]:
        raise ConfigError("config.toml is not valid TOML: line 3")

    pages = SetupPages(broken, world.start, world.signings.get)
    try:
        url = pages.open()
        page = httpx.get(url)
        assert page.status_code == 200 and "Config.toml is not valid TOML: line 3." in page.text
        answer = send(pages, url, network="youtube", client_id="id.apps", client_secret=TYPED)
        assert "not valid TOML" in answer.text and TYPED not in answer.text
        assert httpx.get(url.rsplit("/", 1)[0] + "/%C3%A9").status_code == 404  # odd characters: a plain no
    finally:
        pages.close()


def test_only_the_page_itself_can_send_keys(pages: SetupPages, world: World) -> None:
    url = pages.open()
    form = {"network": "youtube", "client_id": "id.apps", "client_secret": TYPED}
    assert send(pages, url, origin="https://evil.example", **form).status_code == 403
    assert httpx.post(url, data=form).status_code == 403  # no Origin at all
    evil = httpx.get(url, headers={"Host": "evil.example"})
    assert evil.status_code == 421 and TYPED not in evil.text
    assert not world.started


def test_an_old_or_wrong_address_shows_nothing(pages: SetupPages, world: World, clock: Clock) -> None:
    old = pages.open()
    new = pages.open()
    assert httpx.get(old).status_code == 404
    assert send(pages, old, network="instagram").status_code == 404
    assert httpx.get(new.rsplit("/", 1)[0] + "/not-the-code").status_code == 404
    assert httpx.get(new).status_code == 200  # a visit keeps it open another hour
    clock.now += EXPIRES_AFTER - 1
    assert httpx.get(new).status_code == 200
    clock.now += EXPIRES_AFTER + 1
    assert httpx.get(new).status_code == 404
    assert not world.started


def test_the_page_says_how_each_sign_in_ended(pages: SetupPages, world: World) -> None:
    world.networks[1] = NetworkSetup("instagram", "connected")
    world.signings["instagram"] = Signing("done", "Connected instagram: Bread at home.")
    world.signings["tiktok"] = Signing("failed", "the sign-in was cancelled in the browser")
    page = httpx.get(pages.open()).text
    assert "Connected instagram: Bread at home." in page
    assert "That did not connect. The sign-in was cancelled in the browser." in page
    assert "You are set up" in page and 'http-equiv="refresh"' not in page


def test_a_network_connected_earlier_says_so_once(pages: SetupPages, world: World) -> None:
    """Live on Dec 16: "Connected" in the head and "YouTube is connected." under it said the same thing twice."""
    world.networks[0] = NetworkSetup(world.networks[0].network, "connected")
    page = httpx.get(pages.open()).text
    assert "is connected." not in page and "Connected" in page


def test_a_form_too_large_is_refused_before_anything_starts(pages: SetupPages, world: World) -> None:
    url = pages.open()
    answer = send(pages, url, network="youtube", client_id="x" * 5000, client_secret=TYPED)
    assert answer.status_code == 400 and not world.started
