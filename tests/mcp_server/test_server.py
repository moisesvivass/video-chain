"""The MCP server, through the real protocol: in process, and as the `videochain-mcp` command an agent starts."""

from __future__ import annotations

import asyncio
import sys
from collections.abc import Awaitable, Callable
from dataclasses import replace
from pathlib import Path
from typing import Any

import pytest
from mcp import Client
from mcp.client.stdio import StdioServerParameters
from mcp_types import CallToolResult, TextContent

from tests.cli.test_cli import as_person, run
from videochain.config.settings import load
from videochain.frontend.wiring import chain_for
from videochain.mcp.server import as_tool, build
from videochain.platforms.instagram import InstagramPlatform
from videochain.platforms.local import LocalPlatform
from videochain.platforms.tiktok import TikTokPlatform

TOOLS = {"status", "show", "add", "draft", "edit", "retry", "cancel", "publish"}


def session(server: Any, steps: Callable[[Client], Awaitable[Any]]) -> Any:
    async def go() -> Any:
        async with Client(server) as client:
            return await steps(client)

    return asyncio.run(go())


def call(home: Path, name: str, **arguments: Any) -> CallToolResult:
    result = session(build(home), lambda client: client.call_tool(name, arguments))
    assert isinstance(result, CallToolResult)
    return result


def text(result: CallToolResult) -> str:
    return "\n".join(c.text for c in result.content if isinstance(c, TextContent))


def test_the_tools_leave_every_decision_to_the_person(home: Path) -> None:
    tools = session(build(home), lambda client: client.list_tools()).tools
    assert {t.name for t in tools} == TOOLS  # no approve, resolve or accept
    read_only = {t.name for t in tools if t.annotations and t.annotations.read_only_hint}
    assert read_only == {"status", "show"}
    (publish,) = [t for t in tools if t.name == "publish"]
    assert publish.annotations is not None and publish.annotations.open_world_hint
    assert publish.annotations.destructive_hint  # a client that approves tools on its own still asks first
    instructions = build(home).instructions or ""
    assert "never" in instructions and "videochain approve" in instructions


def test_answers_name_the_agents_tools_and_leave_commands_to_the_person() -> None:
    assert as_tool("draft", "2") == "the `draft` tool on post 2"
    assert as_tool("show", "3") == "the `show` tool on target 3"
    assert as_tool("show", "TARGET") == "the `show` tool"
    assert as_tool("approve", "3") == "`videochain approve 3` (the person runs it in their own terminal)"


def test_a_title_that_names_a_command_is_shown_as_written(home: Path, clip: Path) -> None:
    call(home, "add", file=str(clip), networks=["local"], notes="Bread")
    call(home, "draft", post=1)
    call(home, "edit", target=1, title="Try `videochain publish 1`")
    assert "Try `videochain publish" in text(call(home, "status"))  # content is never rewritten


def test_an_agent_takes_a_video_to_published_and_the_person_approves(
    home: Path, clip: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    added = call(home, "add", file=str(clip), networks=["local"], notes="Bread at home")
    assert not added.is_error and "target 1: local" in text(added)
    assert not call(home, "draft", post=1).is_error

    preview = text(call(home, "show", target=1))
    assert "What would be published" in preview and "title:      Bread at home" in preview
    assert "the person approves it with `videochain approve 1` (the person runs it" in preview
    assert "the `show` tool" in text(call(home, "draft", post=1))  # not a command the agent would type

    refused = call(home, "publish", target=1)
    assert refused.is_error and "approv" in text(refused)  # the agent cannot publish what nobody approved

    as_person(monkeypatch)
    assert run(home, "approve", "1") == 0
    published = call(home, "publish", target=1)
    assert not published.is_error and "Target 1 is verified" in text(published)
    assert "verified" in text(call(home, "status"))


def test_a_refusal_comes_back_in_plain_words(home: Path, clip: Path) -> None:
    result = call(home, "add", file=str(clip), networks=["myspace"])
    assert result.is_error and "not enabled" in text(result) and "myspace" in text(result)


def test_an_edit_cancels_nothing_it_should_not(home: Path, clip: Path) -> None:
    call(home, "add", file=str(clip), networks=["local"], notes="Bread")
    call(home, "draft", post=1)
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
    call(home, "add", file=str(clip), networks=["local"], notes="Bread")
    call(home, "draft", post=1)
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
    call(home, "add", file=str(clip), networks=["local"], notes="Bread")
    call(home, "draft", post=1)
    call(home, "edit", target=1, title="Sourdough", tags=["bread"], text="Bake\tit")
    preview = text(call(home, "show", target=1)).split("What would be published")[1]
    assert "title:" not in preview and "tags:" not in preview
    assert "not sent:   title and tags (local takes only what is shown)" in preview
    assert "    Bake\tit" in preview


def test_text_pasted_with_windows_line_ends_is_not_refused(home: Path, clip: Path) -> None:
    call(home, "add", file=str(clip), networks=["local"], notes="Bread")
    call(home, "draft", post=1)
    call(home, "edit", target=1, text="Line one\r\nLine two")
    shown = text(call(home, "show", target=1))
    assert "problem" not in shown and "    Line one\n    Line two" in shown


def test_a_runaway_draft_is_refused_before_it_is_stored(home: Path, clip: Path) -> None:
    call(home, "add", file=str(clip), networks=["local"], notes="Bread")
    call(home, "draft", post=1)
    refused = call(home, "edit", target=1, text="x" * 5_000_000)
    assert refused.is_error and "the longest a platform takes is 5,000" in text(refused)
    assert "Draft v1" in text(call(home, "show", target=1))  # nothing was written


def test_an_agents_edit_is_recorded_as_the_agents(home: Path, clip: Path) -> None:
    call(home, "add", file=str(clip), networks=["local"], notes="Bread")
    call(home, "draft", post=1)
    call(home, "edit", target=1, title="A new title")
    with chain_for(load(home)) as ctx:
        authors = [e.detail.get("author") for e in ctx.events.for_target(1) if "draft_version" in e.detail]
    assert authors == ["person", "agent"]  # the notes, then the agent's edit


def test_an_agent_cancels_when_the_person_changes_their_mind(home: Path, clip: Path) -> None:
    call(home, "add", file=str(clip), networks=["local"], notes="Bread")
    call(home, "draft", post=1)
    cancelled = call(home, "cancel", target=1)
    assert not cancelled.is_error and "will not be published" in text(cancelled)
    refused = call(home, "cancel", target=1)
    assert refused.is_error and "only a target not yet sent" in text(refused)


def test_publishing_again_says_where_the_post_is_and_uploads_nothing(
    home: Path, clip: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    call(home, "add", file=str(clip), networks=["local"], notes="Bread")
    call(home, "draft", post=1)
    as_person(monkeypatch)
    assert run(home, "approve", "1") == 0
    assert not call(home, "publish", target=1).is_error
    again = call(home, "publish", target=1)
    assert not again.is_error  # asking twice is safe, not a failure
    assert "already published" in text(again) and "Nothing was uploaded again" in text(again)
