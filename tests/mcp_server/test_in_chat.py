"""The screens inside the chat (MCP Apps): the tools name them, the server serves them, and the answers carry the
data they draw, while the text stays whole for every chat app that shows no screens."""

from __future__ import annotations

import re
from pathlib import Path
from typing import Any

import pytest
from mcp_types import TextResourceContents

from tests.cli.test_cli import as_person, run
from tests.mcp_server.test_server import call, session, text
from videochain.config.settings import load
from videochain.domain.states import State
from videochain.frontend import in_chat
from videochain.frontend.chat_views import DASHBOARD, LOOKS_RIGHT, MIME_TYPE, POST_CARD, view_document
from videochain.frontend.page_look import DARK, LIGHT
from videochain.frontend.wiring import chain_for
from videochain.mcp.server import build


def test_status_and_show_name_their_screen(home: Path) -> None:
    tools = {t.name: t for t in session(build(home), lambda client: client.list_tools()).tools}
    assert tools["status"].meta == {"ui": {"resourceUri": DASHBOARD}, "ui/resourceUri": DASHBOARD}
    assert tools["show"].meta == {"ui": {"resourceUri": POST_CARD}, "ui/resourceUri": POST_CARD}
    assert tools["approve"].meta is None  # the approval keeps its own page and card: no screen decides


def test_the_server_serves_both_screens_as_mcp_apps(home: Path) -> None:
    listed = {str(r.uri): r for r in session(build(home), lambda client: client.list_resources()).resources}
    for uri in (POST_CARD, DASHBOARD):
        assert listed[uri].mime_type == MIME_TYPE
        read = session(build(home), lambda client, uri=uri: client.read_resource(uri))
        (content,) = read.contents
        assert isinstance(content, TextResourceContents)
        assert content.mime_type == MIME_TYPE
        assert content.text == view_document(uri)


@pytest.mark.parametrize("uri", [POST_CARD, DASHBOARD])
def test_a_screen_needs_nothing_from_the_internet_and_only_draws(uri: str) -> None:
    page = view_document(uri)
    assert page.startswith("<!doctype html>")
    assert not re.search(r"https?://", page)  # works under the default policy: no outside script, style or font
    assert "<script src" not in page and "<link" not in page
    assert "tools/call" not in page  # it never calls a tool: least of all one that approves or publishes
    assert "ui/initialize" in page and "ui/notifications/initialized" in page
    assert page.count("innerHTML") == 2  # only the marks and icons, which are the server's own constants


def test_the_setup_inside_a_screen_cannot_close_its_script() -> None:
    page = view_document(POST_CARD)
    setup = page.split('id="setup">', 1)[1].split("</script>", 1)[0]
    assert "</" not in setup and LOOKS_RIGHT in setup


def add_two(home: Path, clip: Path) -> None:
    posts: list[dict[str, Any]] = [
        {"network": "local", "title": "Bread <b>at</b> home", "text": "Crust\nand crumb", "tags": ["bread"]},
    ]
    added = call(home, "add", file=str(clip), posts=posts, notes="Bread")
    assert not added.is_error, text(added)


def test_show_draws_the_card_with_the_post_as_it_goes_out(home: Path, clip: Path) -> None:
    add_two(home, clip)
    shown = call(home, "show", target=1)
    assert not shown.is_error
    assert "What would be published" in text(shown)  # the text is as it was, for apps without screens
    card = shown.structured_content
    assert card["view"] == "post" and card["video"] == "clip.mp4"
    (post,) = card["posts"]
    assert post["platform"] == "local" and post["drafted"] and post["group"] == "needs"
    assert post["title"] == "Bread <b>at</b> home"  # as written: the screen shows it as text
    assert post["text"] == "Crust\nand crumb" and post["state"] == "Waiting for your approval"
    assert post["problems"] == [] and post["when"] == "Right away"
    assert shown.meta is not None and shown.meta["videochain/still"].startswith("data:image/jpeg;base64,")


def test_status_draws_the_dashboard_as_posts_move_along(
    home: Path, clip: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    empty = call(home, "status").structured_content
    assert empty == {"view": "dashboard", "counts": {"needs": 0, "going": 0, "posted": 0}, "videos": []}

    add_two(home, clip)
    waiting = call(home, "status")
    assert "target" in text(waiting)  # the table, as before
    assert waiting.structured_content["counts"] == {"needs": 1, "going": 0, "posted": 0}
    (video,) = waiting.structured_content["videos"]
    assert video["video"] == "clip.mp4"  # never the folder it is in: that names this computer's user
    (row,) = video["targets"]
    assert row["title"] == "Bread <b>at</b> home" and row["state"] == "Waiting for your approval"

    as_person(monkeypatch)
    assert run(home, "approve", "1") == 0
    assert not call(home, "publish", targets=[1]).is_error
    done = call(home, "status").structured_content
    assert done["counts"] == {"needs": 0, "going": 0, "posted": 1}
    assert done["videos"][0]["targets"][0]["group"] == "posted"


def test_a_cancelled_post_leaves_both_screens(home: Path, clip: Path) -> None:
    add_two(home, clip)
    assert not call(home, "cancel", target=1).is_error
    assert call(home, "status").structured_content["videos"] == []
    assert call(home, "show", target=1).structured_content["posts"] == []


def test_a_video_that_is_gone_still_gets_its_card_without_a_picture(home: Path, clip: Path) -> None:
    add_two(home, clip)
    clip.unlink()
    shown = call(home, "show", target=1)
    assert not shown.is_error and "videochain/still" not in (shown.meta or {})
    assert shown.structured_content["posts"][0]["title"] == "Bread <b>at</b> home"


def test_the_screens_wear_the_pages_colours() -> None:
    page = view_document(DASHBOARD)
    assert LIGHT in page and DARK in page and "@LIGHT@" not in page


def test_a_public_post_says_everyone_before_and_after_it_goes_out(
    home: Path, clip: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    posts = [{"network": "local", "text": "Bread", "visibility": "public"}]
    assert not call(home, "add", file=str(clip), posts=posts).is_error
    assert call(home, "show", target=1).structured_content["posts"][0]["public"] is True
    as_person(monkeypatch)
    assert run(home, "approve", "1") == 0
    assert not call(home, "publish", targets=[1]).is_error
    (posted,) = call(home, "show", target=1).structured_content["posts"]
    assert posted["group"] == "posted" and posted["public"] is True and posted["who"] == "Everyone"


def test_a_post_whose_review_cannot_be_worked_out_says_why_and_offers_no_approval(
    home: Path, clip: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    add_two(home, clip)

    def broken(*_: object) -> None:
        raise RuntimeError("the network's client broke")

    monkeypatch.setattr(in_chat, "review_screen", broken)
    with chain_for(load(home)) as ctx:
        (card,) = in_chat.post_card(load(home), ctx, 1)["posts"]
    assert card["drafted"] and card["problems"] == ["It could not be checked (RuntimeError): ask in the chat"]


def test_a_post_still_being_written_needs_nothing_from_the_person() -> None:
    assert in_chat.group(State.NEW) == "going" and in_chat.group(State.DRAFTED) == "needs"
