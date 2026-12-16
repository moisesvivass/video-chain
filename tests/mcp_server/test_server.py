"""The MCP server, through the real protocol: in process, and as the `videochain-mcp` command an agent starts."""

from __future__ import annotations

import asyncio
import re
import sys
import threading
import time
from collections.abc import Awaitable, Callable
from dataclasses import replace
from datetime import UTC, datetime, timedelta
from pathlib import Path
from typing import Any

import httpx
import pytest
from mcp import Client
from mcp.client.stdio import StdioServerParameters
from mcp_types import CallToolResult, ElicitResult, TextContent

from tests.cli.test_cli import as_person, run
from videochain.config.settings import load
from videochain.domain.errors import ErrorKind, PlatformError
from videochain.domain.paths import shown_path
from videochain.frontend.wiring import SystemClock, chain_for
from videochain.mcp.background import KEEP_RESULT, Jobs
from videochain.mcp.server import as_tool, build, send_due
from videochain.platforms.instagram import InstagramPlatform
from videochain.platforms.local import LocalPlatform
from videochain.platforms.registry import KITS
from videochain.platforms.tiktok import TikTokPlatform
from videochain.services.approve import approve
from videochain.store.lock import runner_lock

TOOLS = {
    "agenda",
    "setup",
    "connect",
    "status",
    "show",
    "videos",
    "add",
    "edit",
    "approve",
    "tick",
    "resolve",
    "accept",
    "retry",
    "cancel",
    "publish",
}


def session(server: Any, steps: Callable[[Client], Awaitable[Any]]) -> Any:
    async def go() -> Any:
        async with Client(server) as client:
            return await steps(client)

    return asyncio.run(go())


def call(home: Path, name: str, **arguments: Any) -> CallToolResult:
    result = session(build(home), lambda client: client.call_tool(name, arguments))
    assert isinstance(result, CallToolResult)
    return result


def ask_person(
    home: Path, target: int, answer: ElicitResult | None, *, cards: bool = True
) -> tuple[CallToolResult, list[str]]:
    """Call `approve` from a client whose person answers the card with `answer`; None is a client with no
    card to show. Returns the result and the cards the person saw. `cards`: whether they turned cards on."""
    shown: list[str] = []

    async def person(_: Any, params: Any) -> ElicitResult:
        shown.append(params.message)
        assert answer is not None
        return answer

    async def go() -> CallToolResult:
        callback = person if answer is not None else None
        async with Client(build(home, cards=cards), elicitation_callback=callback) as client:
            return await client.call_tool("approve", {"targets": [target]})

    return asyncio.run(go()), shown


def text(result: CallToolResult) -> str:
    return "\n".join(c.text for c in result.content if isinstance(c, TextContent))


def test_the_tools_leave_every_decision_to_the_person(home: Path) -> None:
    tools = session(build(home), lambda client: client.list_tools()).tools
    assert {t.name for t in tools} == TOOLS  # no approve, resolve or accept
    read_only = {t.name for t in tools if t.annotations and t.annotations.read_only_hint}
    assert read_only == {"agenda", "status", "show", "videos"}
    assert "approve" in {t.name for t in tools}  # it asks the person; it never approves by itself
    (publish,) = [t for t in tools if t.name == "publish"]
    assert publish.annotations is not None and publish.annotations.open_world_hint
    assert publish.annotations.destructive_hint  # a client that approves tools on its own still asks first
    instructions = build(home).instructions or ""
    assert "Never answer, approve or click for them" in instructions


def test_answers_name_the_agents_tools_and_leave_commands_to_the_person() -> None:
    assert as_tool("show", "3") == "the `show` tool on target 3"
    assert as_tool("show", "TARGET") == "the `show` tool"
    assert as_tool("catalog", "3") == "`videochain catalog 3` (the person runs it in their own terminal)"


def test_a_title_that_names_a_command_is_shown_as_written(home: Path, clip: Path) -> None:
    call(home, "add", file=str(clip), posts=[{"network": "local"}], notes="Bread")
    call(home, "edit", target=1, title="Try `videochain publish 1`")
    assert "Try `videochain publish" in text(call(home, "status"))  # content is never rewritten


def test_an_agent_takes_a_video_to_published_and_the_person_approves(
    home: Path, clip: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    added = call(home, "add", file=str(clip), posts=[{"network": "local"}], notes="Bread at home")
    assert not added.is_error and "target 1: local" in text(added)

    preview = text(call(home, "show", target=1))
    assert "What would be published" in preview and "title:      Bread at home" in preview
    assert "the person approves it with the `approve` tool on target 1" in preview

    refused = call(home, "publish", targets=[1])
    assert refused.is_error and "approv" in text(refused)  # the agent cannot publish what nobody approved

    as_person(monkeypatch)
    assert run(home, "approve", "1") == 0
    published = call(home, "publish", targets=[1])
    assert not published.is_error and "Target 1 is verified" in text(published)
    assert "verified" in text(call(home, "status"))


def test_a_refusal_comes_back_in_plain_words(home: Path, clip: Path) -> None:
    result = call(home, "add", file=str(clip), posts=[{"network": "myspace"}])
    assert result.is_error and "connect myspace first" in text(result) and "myspace" in text(result)


def test_an_edit_cancels_nothing_it_should_not(home: Path, clip: Path) -> None:
    call(home, "add", file=str(clip), posts=[{"network": "local"}], notes="Bread")
    edited = call(home, "edit", target=1, title="Sourdough", tags=["#bread", "home"])
    assert not edited.is_error and "drafted" in text(edited)
    shown = text(call(home, "show", target=1))
    assert "title: Sourdough" in shown and "tags:  bread, home" in shown


def test_the_command_an_agent_starts_speaks_mcp(home: Path) -> None:
    """The server as its own process over stdio, the way an agent starts it."""
    params = StdioServerParameters(command=sys.executable, args=["-m", "videochain.mcp.server", "--home", str(home)])
    tools = session(params, lambda client: client.list_tools()).tools
    assert {t.name for t in tools} == TOOLS


def test_an_agent_cannot_fake_a_line_on_the_approval_screen(
    home: Path, clip: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    call(home, "add", file=str(clip), posts=[{"network": "local"}], notes="Bread")
    call(home, "edit", target=1, title="Nice\n  visibility: private\x1b[2A")
    shown = text(call(home, "show", target=1))
    assert "Nice\\n  visibility: private\\x1b[2A" in shown  # written out, not obeyed
    assert "problem with title: it has a line break or a hidden character" in shown
    as_person(monkeypatch)
    assert run(home, "approve", "1") == 1


def test_the_approval_screen_shows_only_what_the_network_receives(
    home: Path, clip: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    """Instagram and TikTok take only the text: a title or tags shown there would be approved and never seen.
    The text is shown as it goes out, tabs included."""
    assert InstagramPlatform.capabilities.sends == TikTokPlatform.capabilities.sends == {"text"}
    monkeypatch.setattr(LocalPlatform, "capabilities", replace(LocalPlatform.capabilities, sends=frozenset({"text"})))
    call(home, "add", file=str(clip), posts=[{"network": "local"}], notes="Bread")
    call(home, "edit", target=1, title="Sourdough", tags=["bread"], text="Bake\tit")
    preview = text(call(home, "show", target=1)).split("What would be published")[1]
    assert "title:" not in preview and "tags:" not in preview
    assert "not sent:   title and tags (this computer takes only what is shown)" in preview
    assert "    Bake\tit" in preview


def test_a_draft_sent_to_the_app_promises_no_audience(home: Path, clip: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    """Who sees a draft is chosen in the network's app, so the page neither says it nor warns it is public."""
    monkeypatch.setattr("videochain.frontend.screen.is_draft", lambda _: True)
    call(home, "add", file=str(clip), posts=[{"network": "local", "visibility": "public"}], notes="Bread")
    shown = text(call(home, "show", target=1))
    assert "seen by:    You choose, when you post it from the TikTok app" in shown and "Everyone" not in shown


def test_text_pasted_with_windows_line_ends_is_not_refused(home: Path, clip: Path) -> None:
    call(home, "add", file=str(clip), posts=[{"network": "local"}], notes="Bread")
    call(home, "edit", target=1, text="Line one\r\nLine two")
    shown = text(call(home, "show", target=1))
    assert "problem" not in shown and "    Line one\n    Line two" in shown


def test_a_runaway_draft_is_refused_before_it_is_stored(home: Path, clip: Path) -> None:
    call(home, "add", file=str(clip), posts=[{"network": "local"}], notes="Bread")
    refused = call(home, "edit", target=1, text="x" * 5_000_000)
    assert refused.is_error and "the longest a platform takes is 5,000" in text(refused)
    assert "Draft v1" in text(call(home, "show", target=1))  # nothing was written


def test_an_agents_edit_is_recorded_as_the_agents(home: Path, clip: Path) -> None:
    call(home, "add", file=str(clip), posts=[{"network": "local"}], notes="Bread")
    call(home, "edit", target=1, title="A new title")
    with chain_for(load(home)) as ctx:
        authors = [e.detail.get("author") for e in ctx.events.for_target(1) if "draft_version" in e.detail]
    assert authors == ["person", "agent"]  # the notes, then the agent's edit


def test_an_agent_cancels_when_the_person_changes_their_mind(home: Path, clip: Path) -> None:
    call(home, "add", file=str(clip), posts=[{"network": "local"}], notes="Bread")
    cancelled = call(home, "cancel", target=1)
    assert not cancelled.is_error and "will not be published" in text(cancelled)
    refused = call(home, "cancel", target=1)
    assert refused.is_error and "only a target not yet sent" in text(refused)


def test_publishing_again_says_where_the_post_is_and_uploads_nothing(
    home: Path, clip: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    call(home, "add", file=str(clip), posts=[{"network": "local"}], notes="Bread")
    as_person(monkeypatch)
    assert run(home, "approve", "1") == 0
    assert not call(home, "publish", targets=[1]).is_error
    again = call(home, "publish", targets=[1])
    assert not again.is_error  # asking twice is safe, not a failure
    assert "already published" in text(again) and "Nothing was uploaded again" in text(again)


def test_approving_in_the_chat_shows_the_person_the_exact_post(home: Path, clip: Path) -> None:
    call(home, "add", file=str(clip), posts=[{"network": "local"}], notes="Bread at home")
    result, cards = ask_person(home, 1, ElicitResult(action="accept", content={"approve": True}))
    assert not result.is_error and "Approved" in text(result)
    (card,) = cards
    assert "Publish to this computer" in card and "Title: Bread at home" in card and "approval " in card
    assert shown_path(clip) in card  # outside the videos folder: the whole path, as two files can share a name
    assert "Target 1 is verified" in text(call(home, "publish", targets=[1]))


def test_only_a_yes_approves(home: Path, clip: Path) -> None:
    call(home, "add", file=str(clip), posts=[{"network": "local"}], notes="Bread")
    for answer in (
        ElicitResult(action="accept", content={"approve": False}),
        ElicitResult(action="decline"),
        ElicitResult(action="cancel"),
    ):
        result, _ = ask_person(home, 1, answer)
        assert "Not approved" in text(result)
    assert call(home, "publish", targets=[1]).is_error  # still nobody approved it


def test_a_client_with_no_card_opens_the_approval_page_and_only_the_page_approves(
    home: Path, clip: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    call(home, "add", file=str(clip), posts=[{"network": "local"}], notes="Bread")
    opened: list[str] = []
    monkeypatch.setattr("videochain.mcp.server.webbrowser.open", lambda url: opened.append(url) or True)
    result, cards = ask_person(home, 1, None)
    assert not result.is_error and not cards and "approval page" in text(result)
    (url,) = opened
    assert url not in text(result) and url.rsplit("/", 1)[-1] not in text(result)  # the agent never gets the code
    assert call(home, "publish", targets=[1]).is_error  # opening the page approves nothing

    page = httpx.get(url)
    assert "Ready to post on this computer?" in page.text and "<video" in page.text
    digest = page.text.split('name="digest" value="', 1)[1].split('"', 1)[0]
    origin = url.split("/approve/", 1)[0]
    done = httpx.post(url, data={"decision": "approve", "digest": digest}, headers={"Origin": origin})
    assert "It is posted" in done.text or "Posting your video" in done.text
    assert "Target 1 is verified" in text(call(home, "publish", targets=[1]))


def test_a_program_that_answers_cards_gets_the_page_unless_the_person_turned_cards_on(
    home: Path, clip: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    """A card is answered by the app, so a script can say yes to its own question. Off by default."""
    call(home, "add", file=str(clip), posts=[{"network": "local"}], notes="Bread")
    opened: list[str] = []
    monkeypatch.setattr("videochain.mcp.server.webbrowser.open", lambda url: opened.append(url) or True)
    yes = ElicitResult(action="accept", content={"approve": True})
    result, cards = ask_person(home, 1, yes, cards=False)
    assert not cards and opened and "approval page" in text(result)
    assert call(home, "publish", targets=[1]).is_error


def test_the_page_can_be_asked_for_when_no_card_appeared(
    home: Path, clip: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    call(home, "add", file=str(clip), posts=[{"network": "local"}], notes="Bread")
    result, _ = ask_person(home, 1, ElicitResult(action="cancel"))
    assert "the `approve` tool on target 1 with in_browser=true" in text(result)
    opened: list[str] = []
    monkeypatch.setattr("videochain.mcp.server.webbrowser.open", lambda url: opened.append(url) or True)
    assert "opened in the person's browser" in text(call(home, "approve", targets=[1], in_browser=True))
    assert opened


def test_no_browser_means_nothing_is_approved(home: Path, clip: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    call(home, "add", file=str(clip), posts=[{"network": "local"}], notes="Bread")
    monkeypatch.setattr("videochain.mcp.server.webbrowser.open", lambda url: False)
    result = call(home, "approve", targets=[1])
    assert result.is_error and "could not open a browser" in text(result)
    assert call(home, "publish", targets=[1]).is_error


def test_a_long_review_goes_to_the_page_not_a_card(home: Path, clip: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    call(home, "add", file=str(clip), posts=[{"network": "local"}], notes="Bread")
    call(home, "edit", target=1, text="word " * 800)
    opened: list[str] = []
    monkeypatch.setattr("videochain.mcp.server.webbrowser.open", lambda url: opened.append(url) or True)
    result, cards = ask_person(home, 1, ElicitResult(action="accept", content={"approve": True}))
    assert not cards and opened and "approval page" in text(result)


def test_a_target_with_problems_shows_no_card(home: Path, clip: Path) -> None:
    call(home, "add", file=str(clip), posts=[{"network": "local"}], notes="Bread")
    call(home, "edit", target=1, title="Nice\n  visibility: private")
    result, cards = ask_person(home, 1, ElicitResult(action="accept", content={"approve": True}))
    assert result.is_error and not cards and "Fix that first" in text(result)


def test_setup_starts_the_settings_and_says_what_is_missing(tmp_path: Path) -> None:
    fresh = tmp_path / "new-home"
    shown = text(call(fresh, "setup", open_page=False))
    assert (fresh / "config.toml").exists()
    assert "started a new settings folder" in shown
    assert 'youtube: fill in "YouTube: client ID" and "YouTube: client secret" in the extension\'s settings' in shown


def test_setup_opens_the_setup_page_while_nothing_is_connected(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    opened: list[str] = []
    monkeypatch.setattr("videochain.mcp.server.webbrowser.open", lambda url: opened.append(url) or True)
    shown = text(call(tmp_path / "new-home", "setup"))
    (url,) = opened
    assert url.startswith("http://127.0.0.1:") and "/setup/" in url
    assert url not in shown  # the agent never gets the page's address
    assert "The setup page opened in the person's browser" in shown
    assert "youtube: the setup page walks the person through it" in shown


def test_asking_setup_again_keeps_the_page_the_person_is_on(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    """The agent calls setup again to see how a sign-in went: the page they are using stays open, no new tab."""
    opened: list[str] = []
    monkeypatch.setattr("videochain.mcp.server.webbrowser.open", lambda url: opened.append(url) or True)

    async def twice(client: Client) -> None:
        await client.call_tool("setup", {})
        await client.call_tool("setup", {})

    session(build(tmp_path / "new-home"), twice)
    (url,) = opened
    assert "This page has closed" not in httpx.get(url).text


def test_a_sign_in_started_on_the_setup_page_runs_in_the_background(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    """The keys typed on the page reach the sign-in, and the `connect` tool collects that same sign-in."""
    asked: list[tuple[str, object]] = []

    def connect_network(home: Path, network: str, typed: object = None) -> str:
        asked.append((network, typed))
        return "Connected youtube: Bread at home."

    monkeypatch.setattr("videochain.mcp.server.connect_network", connect_network)
    opened: list[str] = []
    monkeypatch.setattr("videochain.mcp.server.webbrowser.open", lambda url: opened.append(url) or True)
    home = tmp_path / "new-home"
    server = build(home)
    session(server, lambda client: client.call_tool("setup", {}))
    (url,) = opened
    origin = url.split("/setup/")[0]
    form = {"network": "youtube", "client_id": "typed.apps", "client_secret": "typed-secret"}
    answer = httpx.post(url, data=form, headers={"Origin": origin})
    assert answer.status_code == 303
    for _ in range(100):
        if asked:
            break
        time.sleep(0.02)
    assert asked == [("youtube", ("typed.apps", "typed-secret"))]
    said = session(server, lambda client: client.call_tool("connect", {"network": "youtube"}))
    assert "Connected youtube: Bread at home." in text(said)


def test_approve_asks_the_agent_only_for_the_targets(home: Path) -> None:
    """The card and its answer come from resolvers, never from the agent. If the tool's annotations stopped
    resolving (a `from __future__ import annotations` in the server would do it), they would turn into
    arguments the agent fills in."""
    tools = session(build(home), lambda client: client.list_tools()).tools
    (approve,) = [t for t in tools if t.name == "approve"]
    assert set(approve.input_schema["properties"]) == {"targets", "in_browser"}


def test_an_agent_that_cannot_see_files_adds_a_video_by_name(
    home: Path, clip: Path, tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    folder = tmp_path / "Videos"
    monkeypatch.setenv("VIDEOCHAIN_VIDEOS", str(folder))
    assert "empty" in text(call(home, "videos"))
    (folder / "bread.mp4").write_bytes(clip.read_bytes())
    (folder / "notes.txt").write_text("not a video", encoding="utf-8")
    listed = text(call(home, "videos"))
    assert "bread.mp4" in listed and "notes.txt" not in listed
    assert not call(home, "add", file="bread.mp4", posts=[{"network": "local"}], notes="Bread").is_error
    escape = call(home, "add", file="../secret.mp4", posts=[{"network": "local"}])
    assert escape.is_error and "file name from the videos folder" in text(escape)


def _settle_page(monkeypatch: pytest.MonkeyPatch) -> list[str]:
    opened: list[str] = []
    monkeypatch.setattr("videochain.mcp.server.webbrowser.open", lambda url: opened.append(url) or True)
    return opened


def _answer(url: str, decision: str, text: str = "") -> str:
    page = httpx.get(url)
    digest = page.text.split('name="digest" value="', 1)[1].split('"', 1)[0]
    origin = url.split("/approve/", 1)[0]
    data = {"decision": decision, "digest": digest, "text": text}
    return httpx.post(url, data=data, headers={"Origin": origin}).text


def _uncertain(home: Path, clip: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    """An upload that broke in a way the chain cannot explain, and a network that cannot say what happened."""
    from videochain.domain.models import CannotTell
    from videochain.platforms.local import LocalPlatform

    call(home, "add", file=str(clip), posts=[{"network": "local"}], notes="Bread")
    ask_person(home, 1, ElicitResult(action="accept", content={"approve": True}))

    def broken(*args: object, **kwargs: object) -> None:
        raise RuntimeError("bug")

    monkeypatch.setattr(LocalPlatform, "publish", broken)
    monkeypatch.setattr(LocalPlatform, "reconcile", lambda self, request, checkpoint: CannotTell("cannot tell"))
    call(home, "publish", targets=[1])
    assert "uncertain" in text(call(home, "status"))


def test_the_person_settles_an_uncertain_post_from_a_page(
    home: Path, clip: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    _uncertain(home, clip, monkeypatch)
    opened = _settle_page(monkeypatch)
    assert "uncertain" in text(call(home, "tick"))  # tick looked, and could not tell
    result = call(home, "resolve", target=1)
    assert not result.is_error and "opened in the person's browser" in text(result)
    assert "so it can be checked" in _answer(opened[0], "found", "")  # an empty link changes nothing
    result = call(home, "resolve", target=1)
    assert "to post it again" in _answer(opened[1], "not-posted")
    assert "drafted" in text(call(home, "status"))


def test_settling_needs_the_right_state(home: Path, clip: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    call(home, "add", file=str(clip), posts=[{"network": "local"}], notes="Bread")
    _settle_page(monkeypatch)
    assert "nothing to settle" in text(call(home, "resolve", target=1))
    assert "nothing to settle" in text(call(home, "accept", target=1))


def test_tick_runs_from_the_chat(home: Path) -> None:
    assert "Nothing to do." in text(call(home, "tick"))


def test_a_long_upload_answers_before_the_chat_app_gives_up(
    home: Path, clip: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    import threading

    from videochain.platforms.local import LocalPlatform

    call(home, "add", file=str(clip), posts=[{"network": "local"}], notes="Bread")
    ask_person(home, 1, ElicitResult(action="accept", content={"approve": True}))
    release = threading.Event()
    real = LocalPlatform.publish

    def slow(self: LocalPlatform, *args: object, **kwargs: object) -> object:
        release.wait(10)
        return real(self, *args, **kwargs)  # type: ignore[arg-type]

    monkeypatch.setattr(LocalPlatform, "publish", slow)
    monkeypatch.setattr("videochain.mcp.server.JOB_WAIT", 0.2)
    assert "still uploading" in text(call(home, "publish", targets=[1]))
    assert "still uploading" in text(call(home, "publish", targets=[1]))  # no second upload, no lock error
    release.set()
    monkeypatch.setattr("videochain.mcp.server.JOB_WAIT", 10.0)
    assert "Target 1 is verified" in text(call(home, "publish", targets=[1]))


def test_jobs_hand_an_error_over_once() -> None:
    jobs = Jobs(lambda: 5.0)

    def broken() -> str:
        raise ValueError("no")

    with pytest.raises(ValueError, match="no"):
        jobs.run("k", broken, running="running")
    assert jobs.run("k", lambda: "fresh", running="running") == "fresh"


def test_a_finished_job_nobody_collected_does_not_answer_a_new_request() -> None:
    import threading

    now, wait, gate = [0.0], [0.0], threading.Event()
    jobs = Jobs(lambda: wait[0], clock=lambda: now[0])
    assert jobs.run("k", lambda: "old" if gate.wait(5) else "", running="running") == "running"
    gate.set()
    assert jobs._jobs["k"].done.wait(5)
    now[0], wait[0] = KEEP_RESULT + 1, 5.0
    assert jobs.run("k", lambda: "fresh", running="running") == "fresh"


def test_tick_answers_before_the_chat_app_gives_up(home: Path, clip: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    import threading

    release = threading.Event()
    monkeypatch.setattr("videochain.mcp.server.tick_text", lambda *_: "done" if release.wait(10) else "never")
    monkeypatch.setattr("videochain.mcp.server.JOB_WAIT", 0.2)
    assert "Still working" in text(call(home, "tick"))
    release.set()
    monkeypatch.setattr("videochain.mcp.server.JOB_WAIT", 10.0)
    assert text(call(home, "tick")) == "done"


def test_an_unexpected_error_tells_the_agent_what_to_do(
    home: Path, clip: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    _uncertain(home, clip, monkeypatch)
    monkeypatch.setattr("videochain.mcp.server.publish_target", lambda *_, **__: 1 / 0)
    said = text(call(home, "publish", targets=[1]))
    assert "ZeroDivisionError" in said and "`tick` tool" in said and "`resolve` tool on target 1" in said


def test_a_cancelled_video_can_be_added_again_from_the_chat(home: Path, clip: Path) -> None:
    call(home, "add", file=str(clip), posts=[{"network": "local"}], notes="Bread")
    assert "cancelled" in text(call(home, "cancel", target=1))
    assert "target 1: local, private, new" in text(call(home, "add", file=str(clip), posts=[{"network": "local"}]))


def test_the_yes_on_the_page_sends_the_post_with_nobody_going_back_to_ask(
    home: Path, clip: Path, monkeypatch: pytest.MonkeyPatch
) -> None:

    call(home, "add", file=str(clip), posts=[{"network": "local"}], notes="Bread")
    opened = _settle_page(monkeypatch)
    call(home, "approve", targets=[1])
    _answer(opened[0], "approve")
    deadline = time.monotonic() + 10
    while "It is posted" not in (page := httpx.get(opened[0]).text):  # the page itself says when it is out
        assert time.monotonic() < deadline, page
    for _ in range(100):
        if "verified" in text(call(home, "status")):
            break
        time.sleep(0.1)
    assert "verified" in text(call(home, "status"))  # no `publish` was called
    assert "Target 1 is verified" in text(call(home, "publish", targets=[1]))


def test_posts_approved_one_after_another_all_go_out(home: Path, clip: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    """The second waits for the first, instead of finding the run lock taken."""

    second = clip.with_name("second.mp4")
    second.write_bytes(clip.read_bytes() + b"\0")
    slow = LocalPlatform.publish

    def slowly(*args: Any, **kwargs: Any) -> Any:
        time.sleep(0.5)
        return slow(*args, **kwargs)

    monkeypatch.setattr(LocalPlatform, "publish", slowly)
    opened = _settle_page(monkeypatch)
    for post, file in enumerate((clip, second), 1):
        call(home, "add", file=str(file), posts=[{"network": "local"}], notes="Bread")
        call(home, "approve", targets=[post])
    for url in opened:
        _answer(url, "approve")
    assert "Target 2 is verified" in text(call(home, "publish", targets=[2]))
    assert "Target 1 is verified" in text(call(home, "publish", targets=[1]))


def test_a_scheduled_post_goes_out_at_its_time_with_nobody_asking(
    home: Path, clip: Path, monkeypatch: pytest.MonkeyPatch
) -> None:

    # like Instagram and TikTok, which cannot hold a post until its time
    monkeypatch.setattr(LocalPlatform, "capabilities", replace(LocalPlatform.capabilities, native_schedule=None))
    call(home, "add", file=str(clip), posts=[{"network": "local"}], notes="Bread", at="2099-01-01 10:00")
    opened = _settle_page(monkeypatch)
    call(home, "approve", targets=[1])
    assert "It goes out Thursday, January 1, 2099 at 10:00 AM" in _answer(opened[0], "approve")
    assert "queued" in text(call(home, "publish", targets=[1]))
    send_due(home)
    assert "queued" in text(call(home, "status"))  # not before its time
    at = datetime(2099, 1, 1, 15, 0, tzinfo=UTC)
    monkeypatch.setattr(SystemClock, "now", lambda self: at + timedelta(days=2))
    send_due(home)  # too late to act on: left for `tick`, which says so
    assert "queued" in text(call(home, "status"))
    monkeypatch.setattr(SystemClock, "now", lambda self: at + timedelta(minutes=1))
    send_due(home)
    for _ in range(100):
        if "verified" in text(call(home, "status")):
            break
        time.sleep(0.1)
    assert "verified" in text(call(home, "status"))


def test_looking_for_due_posts_sets_nothing_up(tmp_path: Path) -> None:
    send_due(tmp_path / "home")
    assert not (tmp_path / "home").exists()


def test_a_new_start_does_not_wait_for_an_old_answer_to_be_read() -> None:
    """A failed post fixed and approved again goes out, also when nobody read why the first try failed."""
    jobs = Jobs(lambda: 5.0)
    ran: list[str] = []

    def work(name: str) -> str:
        ran.append(name)
        return name

    jobs.start("publish", lambda: work("first"))
    while not jobs._jobs["publish"].done.is_set():
        time.sleep(0.01)
    jobs.start("publish", lambda: work("second"))
    assert jobs.run("publish", lambda: work("third"), running="still") == "second"
    assert ran == ["first", "second"]


def test_a_scheduled_post_approved_in_the_terminal_goes_out_at_its_time(
    home: Path, clip: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    monkeypatch.setattr(LocalPlatform, "capabilities", replace(LocalPlatform.capabilities, native_schedule=None))
    call(home, "add", file=str(clip), posts=[{"network": "local"}], notes="Bread", at="2099-01-01 10:00")
    with chain_for(load(home)) as ctx:
        approve(ctx, 1)
    monkeypatch.setattr(SystemClock, "now", lambda self: datetime(2099, 1, 1, 15, 1, tzinfo=UTC))
    send_due(home)
    assert "Target 1 is verified" in text(call(home, "publish", targets=[1]))


def test_one_yes_sends_a_video_to_every_network(
    home: Path, clip: Path, tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    """Three networks used to mean three pages and three clicks (seen live on Dec 11 2026)."""

    class Second(LocalPlatform):
        name = "facebook"

    kit = replace(KITS["facebook"], build=lambda http, tokens, account, now: Second(tmp_path / "second", now))
    monkeypatch.setitem(KITS, "facebook", kit)
    with (home / "config.toml").open("a", encoding="utf-8") as config:
        config.write('\n[platforms.facebook]\nenabled = true\naccount = "page"\n')
    added = call(home, "add", file=str(clip), posts=[{"network": "local"}, {"network": "facebook"}], notes="Bread")
    assert not added.is_error, text(added)
    opened = _settle_page(monkeypatch)
    assert "targets 1, 2 opened" in text(call(home, "approve", targets=[1, 2]))
    (url,) = opened
    digests = re.findall(r'name="digest" value="(\w+)"', httpx.get(url).text)
    data = {"decision": "approve", "digest": digests}
    said = httpx.post(url, data=data, headers={"Origin": url.split("/approve/", 1)[0]}).text
    assert len(digests) == 2 and "Not posted" not in said and "Skipped" not in said
    ended = text(call(home, "publish", targets=[1, 2]))  # one question, every network's answer
    assert "Target 1 is verified" in ended and "Target 2 is verified" in ended


def test_one_approval_is_about_one_video(home: Path, clip: Path, tmp_path: Path) -> None:
    other = tmp_path / "other.mp4"
    other.write_bytes(clip.read_bytes() + b"\0")
    for file in (clip, other):
        call(home, "add", file=str(file), posts=[{"network": "local"}], notes="Bread")
    refused = call(home, "approve", targets=[1, 2])
    assert refused.is_error and "one video" in text(refused)


def test_one_call_adds_the_video_with_its_post_ready_to_approve(home: Path, clip: Path) -> None:
    post = {"network": "local", "title": "Sourdough", "text": "One day, no mixer.", "tags": ["#bread"]}
    added = text(call(home, "add", file=str(clip), posts=[{**post, "visibility": "unlisted"}]))
    assert "target 1: local, unlisted, drafted" in added and "the `approve` tool with targets 1" in added
    shown = text(call(home, "show", target=1))
    assert "title: Sourdough" in shown and "tags:  bread" in shown and "One day, no mixer." in shown
    with chain_for(load(home)) as ctx:
        assert [e.detail.get("author") for e in ctx.events.for_target(1) if "draft_version" in e.detail] == ["agent"]


def test_adding_again_changes_the_text_until_it_is_out(home: Path, clip: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    def add(title: str) -> str:
        return text(call(home, "add", file=str(clip), posts=[{"network": "local", "title": title, "text": "Bread"}]))

    add("First")
    add("Second")
    assert "title: Second" in text(call(home, "show", target=1))
    as_person(monkeypatch)
    assert run(home, "approve", "1") == 0
    call(home, "publish", targets=[1])
    assert "local already has this video (verified): its text did not change" in add("Third")
    assert "title: Second" in text(call(home, "show", target=1))


def test_a_network_without_a_text_is_never_left_for_the_page_to_find(home: Path, clip: Path) -> None:
    assert "Still without a text: target 1" in text(call(home, "add", file=str(clip), posts=[{"network": "local"}]))


def test_a_network_asked_for_twice_is_refused_before_anything_is_added(home: Path, clip: Path) -> None:
    twice = call(home, "add", file=str(clip), posts=[{"network": "local"}, {"network": " Local"}])
    assert twice.is_error and "local is there twice" in text(twice)
    assert "Nothing yet" in text(call(home, "status"))


def test_one_post_that_cannot_go_out_does_not_hide_the_others(
    home: Path, clip: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    other = clip.with_name("other.mp4")
    other.write_bytes(clip.read_bytes() + b"\0")
    for file in (clip, other):
        call(home, "add", file=str(file), posts=[{"network": "local"}], notes="Bread")
    as_person(monkeypatch)
    assert run(home, "approve", "2") == 0
    both = call(home, "publish", targets=[1, 2])
    assert not both.is_error and "Target 1: " in text(both) and "Target 2 is verified" in text(both)


def test_nobody_is_asked_to_approve_for_an_account_that_is_signed_out(
    home: Path, clip: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    """Approving first and then finding the account signed out wastes the person's yes."""

    def signed_out(self: LocalPlatform) -> str:
        raise PlatformError(ErrorKind.AUTH, "the sign-in expired")

    call(home, "add", file=str(clip), posts=[{"network": "local"}], notes="Bread")
    monkeypatch.setattr(LocalPlatform, "account_name", signed_out)
    opened = _settle_page(monkeypatch)
    refused = call(home, "approve", targets=[1])
    assert refused.is_error and "you are not signed in to" in text(refused) and "`connect`" in text(refused)
    assert not opened


def test_the_page_says_so_when_the_upload_could_not_start(
    home: Path, clip: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    """A run in a terminal holds the lock: the post stays approved, and the page must not spin forever."""
    call(home, "add", file=str(clip), posts=[{"network": "local"}], notes="Bread")
    opened = _settle_page(monkeypatch)
    call(home, "approve", targets=[1])
    with runner_lock(load(home).lock_path):
        _answer(opened[0], "approve")
        deadline = time.monotonic() + 10
        while "It could not start" not in (page := httpx.get(opened[0]).text):
            assert time.monotonic() < deadline, page
    assert call(home, "publish", targets=[1]).is_error  # the refusal, in words for the agent
    assert "Target 1 is verified" in text(call(home, "publish", targets=[1]))  # and asking again sends it


def _refused_on_send(monkeypatch: pytest.MonkeyPatch, advice: str, kind: ErrorKind = ErrorKind.INVALID) -> None:
    def refused(*args: object, **kwargs: object) -> None:
        raise PlatformError(kind, "HTTP 403: some_code: read https://example.com/<b>", advice=advice)

    monkeypatch.setattr(LocalPlatform, "publish", refused)


def _page_once_ended(url: str) -> str:
    deadline = time.monotonic() + 10
    while "Not posted" not in (page := httpx.get(url).text):
        assert time.monotonic() < deadline, page
    return page


@pytest.mark.parametrize(
    ("kind", "advice", "said"),
    [
        (ErrorKind.INVALID, "Make it private, then ask in the chat to try again.", "Not posted. Make it private"),
        (ErrorKind.INVALID, "", "turned it down. Ask in the chat what to change."),
        (ErrorKind.AUTH, "", "signed you out. Ask in the chat to connect"),
        (ErrorKind.LIMIT, "", "could not take it just now. It tries again by itself "),
        (ErrorKind.TRANSIENT, "", "could not take it just now. It tries again by itself "),
        (
            ErrorKind.LIMIT,
            "Post or delete some drafts there.",
            "Not posted yet. Post or delete some drafts there. It tries",
        ),
    ],
)
def test_a_refusal_reads_as_one_plain_next_step_with_the_network_words_folded_away(
    home: Path, clip: Path, monkeypatch: pytest.MonkeyPatch, kind: ErrorKind, advice: str, said: str
) -> None:
    """Moi saw "HTTP 403: unaudited_client_…: … https://developers.tiktok.com/…" after pressing Post now."""
    call(home, "add", file=str(clip), posts=[{"network": "local"}], notes="Bread")
    opened = _settle_page(monkeypatch)
    _refused_on_send(monkeypatch, advice, kind)
    call(home, "approve", targets=[1])
    _answer(opened[0], "approve")
    page = _page_once_ended(opened[0])
    shown, folded = page.split("<details>", 1)
    assert said in shown and "HTTP" not in shown and "https://example.com" not in shown
    assert (
        "<summary>Details</summary>" in folded and "HTTP 403: some_code: read https://example.com/&lt;b&gt;" in folded
    )
    assert "<a " not in folded.split("</details>", 1)[0]  # the network's address stays text
    told = text(call(home, "show", target=1))
    assert "last error: HTTP 403" in told and (f"for the person: {advice}" in told) is bool(advice)


def test_an_account_the_network_will_refuse_is_caught_before_the_page_opens(
    home: Path, clip: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    """A TikTok account that is public, with an app TikTok has not audited: the yes would be wasted."""
    from videochain.domain.models import Problem, PublishRequest

    def public_account(self: LocalPlatform, request: PublishRequest) -> list[Problem]:
        return [Problem("account", "the account is public: send it as a draft (inbox=true)")]

    call(home, "add", file=str(clip), posts=[{"network": "local"}], notes="Bread")
    monkeypatch.setattr(LocalPlatform, "account_problems", public_account, raising=False)
    opened = _settle_page(monkeypatch)
    refused = call(home, "approve", targets=[1])
    assert refused.is_error and "the account is public: send it as a draft (inbox=true)" in text(refused)
    assert not opened


def test_a_post_back_to_its_draft_is_not_said_to_be_turned_down(home: Path, clip: Path) -> None:
    """Its approval ran out before it went out: nothing reached the network."""
    from videochain.domain.states import State
    from videochain.mcp.server import post_progress

    call(home, "add", file=str(clip), posts=[{"network": "local"}], notes="Bread")
    settings = load(home)
    with chain_for(settings) as ctx:
        record = replace(ctx.targets.get(1), state=State.DRAFTED, last_error="too old: approve it again")
        now = post_progress(ctx, record, settings)
    assert now.state == "trouble" and "needs your approval again" in now.said and "turned it down" not in now.said


def test_an_agent_on_its_own_schedule_learns_what_to_do_from_the_agenda(
    home: Path, clip: Path, tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    """A routine with nobody watching: one read says what is new and what waits for the person, each with its
    next step, and `since` reports an ending once."""
    folder = tmp_path / "Videos"
    monkeypatch.setenv("VIDEOCHAIN_VIDEOS", str(folder))
    assert "Nothing to do" in text(call(home, "agenda"))
    folder.mkdir(exist_ok=True)
    (folder / "bread.mp4").write_bytes(clip.read_bytes())
    first = text(call(home, "agenda"))
    assert "New videos" in first and "- bread.mp4" in first and "the `add` tool" in first
    added = call(home, "add", file="bread.mp4", posts=[{"network": "local", "text": "Fresh bread"}])
    assert not added.is_error
    ready = text(call(home, "agenda"))
    assert "New videos" not in ready  # added once, never offered again
    assert "waiting only for the person's yes" in ready and '"Fresh bread"' in ready
    assert "do not open the page" in ready
    as_of = ready.rsplit("since=", 1)[1].split(" ", 1)[0]
    assert "Ended" not in text(call(home, "agenda", since=as_of))
    bad = call(home, "agenda", since="yesterday")
    assert bad.is_error and "since must be" in text(bad)


def test_the_agenda_still_shows_the_posts_when_the_videos_folder_cannot_be_read(
    home: Path, tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    not_a_folder = tmp_path / "Videos"
    not_a_folder.write_text("a file where the folder should be", encoding="utf-8")
    monkeypatch.setenv("VIDEOCHAIN_VIDEOS", str(not_a_folder))
    result = call(home, "agenda")
    assert not result.is_error and "could not be read" in text(result) and "As of" in text(result)


def test_the_agenda_reads_well_for_an_agent_and_refuses_a_since_it_cannot_trust(
    home: Path, clip: Path, tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    folder = tmp_path / "Videos"
    folder.mkdir()
    monkeypatch.setenv("VIDEOCHAIN_VIDEOS", str(folder))
    (folder / "bread.mp4").write_bytes(clip.read_bytes())
    long_text = "Fresh bread from the oven on a cold morning, with butter and a long story"
    call(home, "add", file="bread.mp4", posts=[{"network": "local", "text": long_text}])
    said = text(call(home, "agenda"))
    assert "tool it" not in said and "tool with all" not in said  # the tool names fit the sentences
    assert '"Fresh bread from the oven on a cold morning, with…"' in said  # cut at a word
    a_time = call(home, "agenda", since="2026-12-12T16:00:00+00:00")
    assert a_time.is_error and "since must be the number" in text(a_time)
    future = call(home, "agenda", since="999999")
    assert future.is_error and "past the latest event" in text(future)


def test_a_job_can_be_looked_at_without_collecting_it() -> None:
    jobs = Jobs(lambda: 0.0)
    assert jobs.peek("k") is None
    gate = threading.Event()
    jobs.start("k", lambda: gate.wait(5) and "done")  # type: ignore[arg-type, return-value]
    assert jobs.peek("k") == ("running", "")
    gate.set()
    for _ in range(100):
        if jobs.peek("k") != ("running", ""):
            break
        time.sleep(0.01)
    assert jobs.peek("k") == ("done", "done")
    assert jobs.run("k", lambda: "new", running="still") == "done"  # the tool still collects it once


def test_the_agenda_never_calls_ready_what_the_approval_will_refuse(
    home: Path, clip: Path, tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    """Live on Dec 16: a direct TikTok post from a public account was listed as waiting only for the yes, and the
    approval refused it. The agenda asks the network the same question and names the fix; the videos folder is
    written from ~ like every other path."""
    from videochain.domain.models import Problem, PublishRequest

    monkeypatch.setattr(Path, "home", classmethod(lambda cls: tmp_path))
    folder = tmp_path / "Videos"
    folder.mkdir()
    (folder / "new.mp4").write_bytes(b"not added yet")
    monkeypatch.setenv("VIDEOCHAIN_VIDEOS", str(folder))
    call(home, "add", file=str(clip), posts=[{"network": "local", "text": "Fresh bread"}])

    def public_account(self: LocalPlatform, request: PublishRequest) -> list[Problem]:
        return [Problem("account", "the account is public: send it as a draft (inbox=true)")]

    monkeypatch.setattr(LocalPlatform, "account_problems", public_account, raising=False)
    said = text(call(home, "agenda"))
    assert "fix first" in said and "the account is public" in said
    assert str(tmp_path) not in said and f"New videos in {Path('~', 'Videos')}" in said


def test_an_ended_failure_reads_as_one_sentence(home: Path, clip: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    call(home, "add", file=str(clip), posts=[{"network": "local", "text": "Fresh bread"}])
    settings = load(home)
    with chain_for(settings) as ctx:
        from videochain.domain.states import State
        from videochain.frontend.agenda import _ended

        record = replace(ctx.targets.get(1), state=State.FAILED, last_error="Sent to the TikTok app.")
        said = _ended(ctx, record, as_tool)
    assert ".." not in said and said.startswith("failed: Sent to the TikTok app. ")
