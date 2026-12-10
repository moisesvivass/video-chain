"""The MCP server: the chain's tools for an agent (Claude Code, Codex, Gemini CLI and others).

One more thin layer over the services, like the command line, and built from the same calls. Approving
is not a tool, and neither are `resolve` and `accept`: those are a person's decisions, made at their own
terminal. A tool's answer says when the person has to step in."""

from __future__ import annotations

import argparse
import sys
from collections.abc import Iterator, Sequence
from contextlib import contextmanager
from pathlib import Path
from typing import Annotated, Literal

from mcp.server.mcpserver import MCPServer
from mcp.server.mcpserver.exceptions import ToolError
from mcp_types import ToolAnnotations
from pydantic import Field

from .. import __version__
from ..config.settings import Settings, default_home, load
from ..domain.states import State
from ..frontend.calls import (
    add_video,
    cancel_target,
    draft_post,
    edit_target,
    publish_target,
    retry_target,
    review_screen,
    status_text,
    target_text,
)
from ..frontend.known import KNOWN, safe_output
from ..frontend.wiring import chain_for
from ..services.context import Context

INSTRUCTIONS = """\
video-chain publishes one finished video to the person's own accounts on YouTube, Instagram and TikTok.
Start with `status`: it lists every post and target and what each is waiting for.
The flow for each video: `add` it with the networks it goes to, `draft` the text, check each target with
`show`, and `edit` what the person wants changed. Then the person approves each target themselves by
running `videochain approve TARGET` in their own terminal: there is no tool for that, and you must never
try to approve for them. Once a target is approved, `publish` sends it; on a target already in progress
it continues the upload and then reads the post back. Each target goes out once: publishing it again
uploads nothing, and adding the same file again makes no second copy. `retry` sends a failed target back to drafted once
its cause is fixed. Unless the person picks a visibility, each network gets its most private one;
Instagram has no private posts, so tell the person before publishing that a Reel will be public.
Ask the person before you `publish`: it puts a post on their real account. If they change their mind
before it goes out, `cancel` stops it for good.
If a target is `uncertain`, something may already be live: tell the person to check the network and run
`videochain resolve` themselves. Never ask for, read or repeat API keys, tokens or passwords; the person
enters them with `videochain connect`."""

TOOLS = frozenset({"status", "show", "add", "draft", "edit", "retry", "cancel", "publish"})
ARGUMENT = {"draft": "post"}  # every other tool takes a target


def as_tool(name: str, arg: str = "") -> str:
    """A hint for an agent: a tool it has, by its name; any other step is a command the person runs."""
    if name not in TOOLS:
        return f"`videochain {name}{' ' + arg if arg else ''}` (the person runs it in their own terminal)"
    if arg.isdigit():
        return f"the `{name}` tool on {ARGUMENT.get(name, 'target')} {arg}"
    return f"the `{name}` tool"


Visibility = Literal["public", "unlisted", "private"]
TargetId = Annotated[int, Field(description="The target's number, as `status` lists it")]

READ = ToolAnnotations(read_only_hint=True, open_world_hint=False)
LOCAL = ToolAnnotations(read_only_hint=False, destructive_hint=False, open_world_hint=False)
# Posting on a person's real account cannot be taken back by the chain: marked destructive so a client that
# approves tools on its own still asks first. It never uploads a target twice, so calling it again is safe.
OUTWARD = ToolAnnotations(read_only_hint=False, destructive_hint=True, idempotent_hint=True, open_world_hint=True)
FINAL = ToolAnnotations(read_only_hint=False, destructive_hint=True, idempotent_hint=True, open_world_hint=False)
WRITES = ToolAnnotations(read_only_hint=False, destructive_hint=False, open_world_hint=True)  # may call a paid AI


@contextmanager
def opened(home: Path) -> Iterator[tuple[Settings, Context]]:
    """The settings and the chain for one tool call, read fresh like a command's, and closed after it. A
    refusal comes back in the same words the command line uses, for the agent to act on."""
    try:
        settings = load(home)
        with chain_for(settings) as ctx:
            yield settings, ctx
    except KNOWN as err:
        raise ToolError(str(err)) from None


def build(home: Path) -> MCPServer:
    server = MCPServer("video-chain", instructions=INSTRUCTIONS, version=__version__)

    @server.tool(annotations=READ)
    def status() -> str:
        """Every post and every target: its network, state, time and title."""
        with opened(home) as (settings, ctx):
            networks = ", ".join(sorted(settings.platforms)) or "none"
            return f"{status_text(settings, ctx, say=as_tool)}\n\nNetworks enabled: {networks}"

    @server.tool(annotations=READ)
    def show(target: TargetId) -> str:
        """One target: its settings, draft and history, and exactly what would be published, with anything that
        stops it from going out."""
        with opened(home) as (settings, ctx):
            shown = target_text(settings, ctx, target)
            record = ctx.targets.get(target)
            if record.state is not State.DRAFTED:
                return shown
            _, preview, problems = review_screen(ctx, record, settings.timezone)
            step = (
                "Fix the problems with `edit` first."
                if problems
                else f"To publish it, the person approves it with {as_tool('approve', str(target))}."
            )
            return "\n".join([shown, "\nWhat would be published", *preview, step])  # the draft as is

    @server.tool(annotations=LOCAL)
    def add(
        file: Annotated[str, Field(description="The finished video's full path on this computer")],
        networks: Annotated[list[str], Field(description="The networks it goes to, e.g. youtube, instagram, tiktok")],
        notes: Annotated[str, Field(description="What the video is about, in the person's words")] = "",
        visibility: Annotated[
            Visibility | None,
            Field(
                description="Who can see it; by default the most private each network offers "
                "(Instagram has no private posts, so it is public there)"
            ),
        ] = None,
        at: Annotated[
            str | None, Field(description="When to publish, YYYY-MM-DD HH:MM in the person's timezone")
        ] = None,
        mute: Annotated[bool, Field(description="Remove the video's own sound before uploading")] = False,
        options: Annotated[
            list[str] | None,
            Field(description="Options as network.name=value, e.g. youtube.made_for_kids=false"),
        ] = None,
    ) -> str:
        """Add a finished video and the networks it goes to. Each network gets its own target. The same file
        added again is the same post."""
        with opened(home) as (settings, ctx):
            return add_video(
                settings,
                ctx,
                Path(file),
                networks,
                notes=notes,
                visibility=visibility,
                at=at,
                mute=mute,
                options=options or (),
                say=as_tool,
            )

    @server.tool(annotations=WRITES)
    def draft(post: Annotated[int, Field(description="The post's number, as `add` or `status` gives it")]) -> str:
        """Write the first draft of each target's title and text, with the writer in the person's settings."""
        with opened(home) as (settings, ctx):
            return draft_post(settings, ctx, post, say=as_tool)

    @server.tool(annotations=LOCAL)
    def edit(
        target: TargetId,
        title: str | None = None,
        text: str | None = None,
        tags: Annotated[list[str] | None, Field(description="Without #")] = None,
        visibility: Visibility | None = None,
        at: Annotated[str | None, Field(description="New time, YYYY-MM-DD HH:MM in the person's timezone")] = None,
        now: Annotated[bool, Field(description="Clear the time: publish when approved")] = False,
        options: Annotated[list[str] | None, Field(description="name=value, to set or change")] = None,
        remove_options: Annotated[list[str] | None, Field(description="Option names to take away")] = None,
    ) -> str:
        """Change a target's draft or settings. Fields left out keep their value. Any change cancels an
        approval, and the person approves again."""
        with opened(home) as (settings, ctx):
            return edit_target(
                settings,
                ctx,
                target,
                title=title,
                text=text,
                tags=tags,
                visibility=visibility,
                at=at,
                now=now,
                options=options or (),
                remove_options=remove_options or (),
                author="agent",
            )

    @server.tool(annotations=LOCAL)
    def retry(target: TargetId) -> str:
        """Send a failed target back to drafted, unchanged, after the cause is fixed. The person approves it
        again."""
        with opened(home) as (_, ctx):
            return retry_target(ctx, target)

    @server.tool(annotations=FINAL)
    def cancel(target: TargetId) -> str:
        """Stop a target for good before it goes out, when the person changes their mind. It cannot be
        undone: to post the video there later, the person adds it again. Something already published is
        deleted on the network, not here."""
        with opened(home) as (_, ctx):
            return cancel_target(ctx, target, by="agent")

    @server.tool(annotations=OUTWARD)
    def publish(target: TargetId) -> str:
        """Publish a target the person approved, or continue one in progress. It never uploads the same target
        twice. Ask the person first: this posts on their real account."""
        with opened(home) as (settings, ctx):
            return publish_target(settings, ctx, target, say=as_tool)

    return server


def main(argv: Sequence[str] | None = None) -> int:
    """`videochain-mcp`: the server over stdio, for an agent to start."""
    parser = argparse.ArgumentParser(prog="videochain-mcp", description="video-chain's MCP server, over stdio.")
    parser.add_argument("--home", help="settings folder (default: the OS config folder, or $VIDEOCHAIN_HOME)")
    args = parser.parse_args(argv)
    safe_output()
    build(Path(args.home) if args.home else default_home()).run("stdio")
    return 0


if __name__ == "__main__":
    sys.exit(main())
