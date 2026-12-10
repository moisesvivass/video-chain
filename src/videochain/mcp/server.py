"""The MCP server: the chain's tools for an agent, in a desktop chat app (Claude, ChatGPT, Gemini) or a coding
agent (Claude Code, Codex, Gemini CLI).

One more thin layer over the services, like the command line, and built from the same calls. The `approve`
tool does not approve anything by itself: it shows the person the exact post in the chat app's own
approval card (MCP elicitation), which only the person can answer. A client that cannot show the card gets
a refusal, and the person approves at their terminal instead. `resolve` and `accept` stay on the command
line. A tool's answer says when the person has to step in."""

# No `from __future__ import annotations`: the `approve` tool's resolvers are local to `build`, and the MCP
# library reads tool annotations at registration, where string annotations could not find them.

import argparse
import sys
from collections.abc import Iterator, Sequence
from contextlib import contextmanager
from dataclasses import dataclass
from pathlib import Path
from typing import Annotated, Literal

from mcp.server.mcpserver import AcceptedElicitation, Elicit, ElicitationResult, MCPServer, Resolve
from mcp.server.mcpserver import Context as Call
from mcp.server.mcpserver.exceptions import ToolError
from mcp_types import ToolAnnotations
from pydantic import BaseModel, Field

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
from ..frontend.onboard import Network, connect_network, setup_text
from ..frontend.wiring import chain_for
from ..services.approve import already_approved
from ..services.approve import approve as approve_service
from ..services.context import Context

INSTRUCTIONS = """\
video-chain publishes one finished video to the person's own accounts on YouTube, Instagram and TikTok.
Start with `status`: it lists every post and target and what each is waiting for.
If something is not set up yet, `setup` says what is missing, and `connect` signs the person in to a network
in their browser.
The flow for each video: `add` it with the networks it goes to, `draft` the text, check each target with
`show`, and `edit` what the person wants changed. Then `approve` shows the person exactly what will be
published in an approval card, and only the person can answer it: never answer it, approve or click for
them. Once a target is approved, `publish` sends it; on a target already in progress
it continues the upload and then reads the post back. Each target goes out once: publishing it again
uploads nothing, and adding the same file again makes no second copy. `retry` sends a failed target back to drafted once
its cause is fixed. Unless the person picks a visibility, each network gets its most private one;
Instagram has no private posts, so tell the person before publishing that a Reel will be public.
Ask the person before you `publish`: it puts a post on their real account. If they change their mind
before it goes out, `cancel` stops it for good.
If a target is `uncertain`, something may already be live: tell the person to check the network and run
`videochain resolve` themselves. Never ask for, read or repeat API keys, client secrets, tokens or
passwords: the person types them into the extension's settings or `videochain connect`, never into the chat."""

TOOLS = frozenset(
    {"setup", "connect", "status", "show", "add", "draft", "edit", "approve", "retry", "cancel", "publish"}
)
ARGUMENT = {"draft": "post"}  # every other tool takes a target


class Approval(BaseModel):
    approve: bool = Field(description="Publish exactly this")


def shows_cards(call: Call) -> bool:
    """Whether the client can put a form in front of the person (MCP form elicitation). The same rule as the
    library's own gate (`resolve._require_capability`), checked first so the refusal is in plain words."""
    caps = call.client_capabilities
    elicitation = caps.elicitation if caps is not None else None
    return elicitation is not None and (elicitation.form is not None or elicitation.url is None)


@dataclass(frozen=True)
class Review:
    digest: str
    text: str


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

    @server.tool(annotations=LOCAL)
    def setup() -> str:
        """What is set up and what is missing, with the next step for each network. Starts the settings folder
        the first time. Safe to call any time."""
        try:
            return setup_text(home)
        except KNOWN as err:
            raise ToolError(str(err)) from None

    @server.tool(annotations=WRITES)
    def connect(
        network: Annotated[Network, Field(description="The network to sign in to")],
    ) -> str:
        """Open the network's sign-in page in the person's browser and wait until they finish. Their client ID
        and secret come from the extension's settings, never from the chat. Tell the person a browser tab will
        open."""
        try:
            return connect_network(home, network)
        except KNOWN as err:
            raise ToolError(str(err)) from None

    def review(target: int, call: Call) -> Review:
        """What the card will show, and the digest of exactly that. Worked out once per round, for the card
        and for the approval both, so what is approved is what was shown."""
        if not shows_cards(call):
            raise ToolError(
                "this chat app cannot show an approval card, so nothing was approved: the person approves it with "
                f"`videochain approve {target}` in their own terminal"
            )
        with opened(home) as (settings, ctx):
            record = ctx.targets.get(target)
            if already_approved(record):
                raise ToolError(f"target {target} is already approved: {as_tool('publish', str(target))} sends it")
            digest, lines, problems = review_screen(ctx, record, settings.timezone)
        if problems:
            raise ToolError("\n".join([*lines, f"Fix the problems with {as_tool('edit')} first."]))
        return Review(digest, "\n".join([*lines, f"approval {digest[:12]}"]))

    def ask_approval(shown: Annotated[Review, Resolve(review)]) -> Elicit[Approval]:
        """The approval card. If the target changes before the person answers, its text changes and the person
        is asked again: an answer counts only for the exact card it was given to."""
        return Elicit(shown.text, Approval)

    @server.tool(annotations=LOCAL)
    def approve(
        target: TargetId,
        shown: Annotated[Review, Resolve(review)],
        answer: Annotated[ElicitationResult[Approval], Resolve(ask_approval)],
    ) -> str:
        """Ask the person to approve one target: their chat app shows them exactly what will be published, and
        only they can answer. Nothing is published here; `publish` does that once it is approved."""
        if not (isinstance(answer, AcceptedElicitation) and answer.data.approve):
            return f"Not approved: target {target} stays as it is. Nothing was published."
        with opened(home) as (_, ctx):
            approve_service(ctx, target, shown_digest=shown.digest)  # refusals become ToolErrors in `opened`
        return f"Approved. Publish it with {as_tool('publish', str(target))}."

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
