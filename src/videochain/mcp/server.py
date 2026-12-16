"""The MCP server: the chain's tools for an agent, in a desktop chat app (Claude, ChatGPT), a coding agent
(Claude Code, Codex, Gemini CLI), or an agent in the cloud over HTTP mode (see `http.py`).

One more thin layer over the services, like the command line, and built from the same calls. The tools that
need a person's decision never decide anything by themselves: `approve`, `resolve` and `accept` open a page
in the person's browser, with the exact post, and the answer comes from there. A tool's answer says when they
have to. `approve` can also use the chat app's own card (MCP elicitation), for a person who turned cards on:
a card is answered by the app, so it is only as good as that app, and never offered over HTTP."""

# No `from __future__ import annotations`: the `approve` tool's resolvers are local to `build`, and the MCP
# library reads tool annotations at registration, where string annotations could not find them.

import _thread
import argparse
import os
import sys
import webbrowser
from collections.abc import Callable, Iterator, Sequence
from contextlib import contextmanager, suppress
from dataclasses import dataclass
from functools import partial
from pathlib import Path
from threading import Event, Lock, Thread
from typing import Annotated, Literal

from mcp.server.context import CallNext, HandlerResult, ServerRequestContext
from mcp.server.mcpserver import AcceptedElicitation, Elicit, ElicitationResult, MCPServer, Resolve
from mcp.server.mcpserver import Context as Call
from mcp.server.mcpserver.exceptions import ToolError
from mcp_types import CallToolResult, TextContent, ToolAnnotations
from pydantic import BaseModel, Field

from .. import __version__
from ..auth.agent_keys import AgentKeys
from ..config.settings import CONFIG_NAME, Settings, default_home, form_home, load
from ..domain.gate import approval_expires
from ..domain.paths import shown_path
from ..domain.states import Event as ChainEvent
from ..domain.states import State
from ..frontend.agenda import agenda_text
from ..frontend.approval_page import DECLINE, ApprovalPages, Post, Progress, Question
from ..frontend.calls import (
    NewPost,
    add_posts,
    cancel_target,
    edit_target,
    publish_target,
    retry_target,
    status_text,
    target_text,
    tick_text,
)
from ..frontend.chat_views import DASHBOARD, MIME_TYPE, POST_CARD, view_document
from ..frontend.found import find_post
from ..frontend.in_chat import dashboard, post_card, still
from ..frontend.inbox import list_videos, resolve_video, videos_folder
from ..frontend.known import KNOWN, safe_output
from ..frontend.onboard import Network, connect_network, ensure_settings, network_setup, setup_text
from ..frontend.phone_approval import PhonePages, phone_host
from ..frontend.screen import NETWORKS, Screen, is_draft, review_screen, spoken_time
from ..frontend.setup_page import SetupPages, Signing
from ..frontend.wiring import chain_for
from ..services.approve import already_approved
from ..services.approve import approve as approve_service
from ..services.context import Context
from ..services.publish import resolve as resolve_service
from ..services.verify import accept as accept_service
from ..store.records import TargetRecord
from .background import Jobs
from .caller import AGENT
from .tunnel import Tunnel, TunnelError, close_on_hangup, pick

INSTRUCTIONS = """\
video-chain posts one finished video to the person's own YouTube, Instagram and TikTok. The person says what they
want in a sentence and answers one page; everything in between is yours.

To post a video: `add` it with the text you write for each network, then `approve` with all its targets. That opens
one page in the person's browser with the video and each exact post. What they approve there goes out by itself;
when they are back, `publish` says how each one ended, with its link. To change something before that, `edit`.
To post later, give `add` the time.

Write the texts yourself, in the language the person wants, from what they told you. You have not seen the video:
say only what they said about it. YouTube shows a title (up to 100 characters), a description and tags. Instagram
and TikTok show only the text, up to 2,200 characters. Without a visibility each network gets its most private one.
Instagram has no private posts, so tell the person their Reel will be public. TikTok lets a personal app post only
privately, so do not offer a public one. To post publicly on TikTok, send it as a draft (the option inbox=true): it
arrives in their TikTok app with the video only, and they paste the text and post it there, so give them the text.

Only the person approves. Never answer, approve or click for them, and never open or read the approval page. Their
yes on it is the only one needed, so do not ask again in the chat.
Never ask for, read or repeat API keys, client secrets, tokens or passwords: the person types them into the
extension's settings or `videochain connect`, never into the chat.

When a network is not connected, `setup` says what is missing and `connect` signs the person in. When something did
not end well, `status` shows every post and `tick` continues what can continue. A post goes out once: nothing here
uploads it twice.

When you work on your own, on a schedule or a check-in with nobody watching, start with `agenda`: it says which
videos are new, which posts wait for the person's yes, which are on their way and which ended, each with its next
step. Do your part (write the texts, `add`, `tick`), then tell the person in your own message what is ready and
what went out, with the links. Never open an approval page when nobody is there to answer it; ask them to approve
when they are with you. Pass `agenda` the since number it gave you last, so you report each ending once.

Talk like a helpful assistant, in the person's language and in everyday words. Say "your Instagram post", not
"target 10"; "it is posted", not a state. Keep target numbers, tool names and ids to yourself. Decide the small
things (titles, hashtags, settings) and show the result; ask only what you cannot guess. When something fails, say
what it means for them and the one thing to do next."""

REMOTE_NOTE = """
You are reaching the person's computer over the network, so two steps differ. You cannot see their files:
call `videos` and pass `add` a file name from it, never a path. And you cannot `connect` a network: the
person does that on their own computer. The approval comes as a card in your chat if the person trusted you
with cards; otherwise pages open in the browser of that computer, not where you run."""

TOOLS = frozenset(
    {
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
)
ONLY_LOOKS = (
    "This agent can only look: the person gave it a key that reads what is planned and how each post ended, and "
    "changes nothing. Tell them what you wanted to do, so they can do it themselves or give you a key that can."
)
JOB_WAIT = 40.0  # seconds a long tool call waits before answering "still running" (chat apps stop near 60)
JOBS = Jobs(lambda: JOB_WAIT)  # one per process: a second server for the same home sees the same jobs
DUE_EVERY = 60.0  # seconds between looks for a scheduled post whose time came
SENDING = Lock()  # posts approved one after another wait their turn, instead of finding the run lock taken
FIX_FIRST = "Fix that first: `edit` changes the post, and `connect` signs the person in."
PHONE_PORT = 8791  # the phone page's own port, apart from the agents' (decision 0007)
CARD_LIMIT = 3500  # characters: chat apps may cut a longer approval card, so a longer review goes to the page


def shown_in(uri: str) -> dict[str, object]:
    """A tool's `_meta` naming the screen a chat app that shows MCP Apps draws its answer in. Any other app
    ignores it and shows the text, which always says everything on its own. The flat key is the older draft's
    spelling, for apps that have not moved on yet."""
    return {"ui": {"resourceUri": uri}, "ui/resourceUri": uri}


def with_screen(said: str, data: dict[str, object], meta: dict[str, object] | None = None) -> CallToolResult:
    """The answer as text for the agent and any chat app, with the same thing as data for the screen."""
    return CallToolResult(content=[TextContent(type="text", text=said)], structured_content=data, _meta=meta)


class Approval(BaseModel):
    approve: bool = Field(default=False, description="Publish exactly this")


class InBrowser(BaseModel):
    """The answer when the approval goes to the browser page instead of a card."""


def shows_cards(call: Call) -> bool:
    """Whether the client can put a form in front of the person (MCP form elicitation). The same rule as the
    library's own gate (`resolve._require_capability`), checked first so the refusal is in plain words."""
    caps = call.client_capabilities
    elicitation = caps.elicitation if caps is not None else None
    return elicitation is not None and (elicitation.form is not None or elicitation.url is None)


@dataclass(frozen=True)
class Review:
    posts: tuple[Post, ...]
    video: Path

    @property
    def card(self) -> str | None:
        """The text of an approval card: the approval code first, so a cut card still names what is approved.
        None for what a card cannot ask: about several networks at once, or with more text than it may hold."""
        if len(self.posts) > 1:
            return None
        text = "\n".join(card_lines(self.posts[0].screen))
        return text if len(text) <= CARD_LIMIT else None


def card_lines(screen: Screen) -> list[str]:
    """What goes out, in short sentences that still read well when a phone shows the card as one paragraph.
    The video by its name when it is in the videos folder, by its whole path anywhere else (two files can share a
    name), and the network's general notes left to the page: the card is for deciding."""
    file = Path(screen.file)  # the video is on this computer, so its own path rules apply; shown with ~ for home
    video = file.name if file.parent == Path(shown_path(videos_folder())) else screen.file
    said = [
        f"Publish to {screen.network}: {screen.account}",
        f"Video: {video}",
        f"Seen by: {screen.who}",
        f"When: {screen.when}",
        f"Sound: {screen.sound}",
        *(f"Setting: {setting}" for setting in screen.declares),
        *([f"Options: {screen.options}"] if screen.options != "none" else []),
        *([f"Not sent: {screen.unsent}"] if screen.unsent else []),
        *([f"Title: {screen.title}"] if screen.title else []),
        *([f"Tags: {' '.join('#' + tag for tag in screen.tags)}"] if screen.tags else []),
    ]
    ended = [line if line.endswith((".", "!", "?", ")")) else line + "." for line in said]
    text = [f"Text: {screen.text}"] if screen.text else []  # last and as written: it is what gets posted
    return [f"Approve exactly this? (approval {screen.digest[:12]})", *ended, *text]


def as_tool(name: str, arg: str = "") -> str:
    """A hint for an agent: a tool it has, by its name; any other step is a command the person runs."""
    if name not in TOOLS:
        return f"`videochain {name}{' ' + arg if arg else ''}` (the person runs it in their own terminal)"
    if arg.isdigit():
        return f"the `{name}` tool on target {arg}"
    return f"the `{name}` tool"


Visibility = Literal["public", "unlisted", "private"]


class PostTo(BaseModel):
    """One network the video goes to, and the post it gets there."""

    network: str = Field(
        description="youtube, instagram or tiktok; or local, a folder on this computer, to try it out with no account"
    )
    title: str | None = Field(default=None, description="YouTube only")
    text: str | None = Field(default=None, description="The caption, or YouTube's description")
    tags: list[str] | None = Field(default=None, description="YouTube only, without #")
    visibility: Visibility | None = Field(
        default=None, description="Who can see it; by default the most private the network offers"
    )
    options: list[str] = Field(default=[], description="name=value, e.g. made_for_kids=false")


TargetId = Annotated[int, Field(description="The target's number, as `status` lists it")]
TargetIds = Annotated[
    list[int],
    Field(
        min_length=1,
        description="The targets' numbers, as `status` lists them: every network of one video, so the person is "
        "asked once",
    ),
]

READ = ToolAnnotations(read_only_hint=True, open_world_hint=False)
ASKS = ToolAnnotations(read_only_hint=True, open_world_hint=True)  # reads the account's name on the network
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
        ensure_settings(home, os.environ)  # the first call on a new install starts the settings, like `setup`
        settings = load(home)
        with chain_for(settings) as ctx:
            yield settings, ctx
    except KNOWN as err:
        raise ToolError(str(err)) from None


def send(home: Path, target: int) -> str:
    """Take an approved target one step: upload it, or continue it and read it back."""
    try:
        with SENDING, opened(home) as (settings, ctx):
            return publish_target(settings, ctx, target, say=as_tool)
    except ToolError:
        raise
    except Exception as err:  # only its type: the message may hold request data
        raise ToolError(
            f"something unexpected happened ({type(err).__name__}). Call {as_tool('tick')}, and if the "
            f"target is uncertain after that, {as_tool('resolve', str(target))}"
        ) from None


def sending(home: Path, target: int) -> str:
    """The name of the background job that sends a target."""
    return f"{home}|publish:{target}"


def start_sending(home: Path, target: int) -> None:
    JOBS.start(sending(home, target), partial(send, home, target))


def time_came(ctx: Context, target: TargetRecord) -> bool:
    """Whether a scheduled post is due and its approval still good. One that ran out is left for `tick`, which
    tells the person."""
    approved_at, at = ctx.targets.approved_at(target.id), ctx.due_at(ctx.request_for(target))
    return approved_at is not None and at is not None and at <= ctx.clock.now() < approval_expires(approved_at, at)


def platform_cut(ctx: Context, target: TargetRecord) -> str:
    """What the platform itself said it left out of a live post, as a sentence; empty for a mismatch the read-back
    found, whose comparison is for the chat, not for this page."""
    mismatches = [e for e in ctx.events.for_target(target.id) if e.kind == ChainEvent.MISMATCH]
    if not mismatches or mismatches[-1].detail.get("by") != "platform" or not target.last_error:
        return ""
    return f"{target.last_error}."


def post_progress(ctx: Context, target: TargetRecord, settings: Settings) -> Progress:
    """Where an approved target stands, in a sentence for the person who approved it."""
    network = NETWORKS.get(target.platform, target.platform)
    link = target.remote_url or ""
    at = target.publish_at
    time = spoken_time(at, settings.timezone) if at is not None and at > ctx.clock.now() else None
    holds = ctx.platform(target.platform).capabilities.native_schedule is not None
    match target.state:
        case State.PUBLISHED | State.VERIFIED if time:
            return Progress("later", f"It is uploaded and goes out {time}.", link)
        case State.PUBLISHED | State.VERIFIED if is_draft(target):
            draft = ctx.targets.draft(target.id)
            said = f"It is in your {network} app. Open it on your phone, paste this text and post it."
            return Progress("done", said, paste=draft.text if draft else "")
        case State.PUBLISHED | State.VERIFIED:
            return Progress("done", "It is posted." if link else f"It is posted. Open {network} to see it.", link)
        case State.MISMATCH:
            said = "It is posted, but not exactly as you approved it."
            return Progress("done", f"{said} {platform_cut(ctx, target) or 'Ask about it in the chat.'}", link)
        case State.APPROVED | State.QUEUED if time and not holds:
            return Progress("later", f"It goes out {time}. Keep this computer on and your chat app open then.")
        case State.APPROVED | State.QUEUED | State.PUBLISHING:
            return Progress("working", "Uploading")
        case State.PROCESSING:
            return Progress("working", f"{network} is getting it ready")
        case _:
            return _trouble(target, network, settings)


def _trouble(target: TargetRecord, network: str, settings: Settings) -> Progress:
    """A post that did not go out, in plain words with the one thing to do next. The network's own words, codes
    and addresses included, go under Details, never in the sentence."""
    details, advice = target.last_error or "", target.last_advice or ""
    match target.state:
        case State.UNCERTAIN:
            said = "The upload was cut off, so we are not sure it got there. Ask in the chat to check."
        case State.CANCELLED:
            said = "It was cancelled, so nothing was posted."
        case State.PAUSED if target.paused_until is None:  # only a sign-in that is over waits for the person
            said = f"Not posted yet. {advice or f'{network} signed you out. Ask in the chat to connect it again.'}"
        case State.PAUSED if target.paused_until is not None:  # a limit, or a network that was down a moment
            later = spoken_time(target.paused_until, settings.timezone)
            why = advice or f"{network} could not take it just now."
            said = f"Not posted yet. {why} It tries again by itself {later}, while this computer is on."
        case State.FAILED:
            said = f"Not posted. {advice or f'{network} turned it down. Ask in the chat what to change.'}"
        case _:  # back to a draft: its approval ran out, or it changed after the yes
            said = "Not posted: it needs your approval again. Ask in the chat to show it again."
    return Progress("trouble", said, details=details)


def send_due(home: Path) -> None:
    """Start what the person already approved and is due by now: a post whose time came, on a network that
    cannot schedule, and one the network was still processing. Nothing here needs, or asks for, a decision.
    It only reads the settings: nobody called, so it sets nothing up."""
    if not (home / CONFIG_NAME).exists():
        return
    with chain_for(load(home)) as ctx:
        due = [t.id for t in ctx.targets.in_states(State.APPROVED, State.QUEUED) if time_came(ctx, t)]
        due += [t.id for t in ctx.targets.in_states(State.PROCESSING)]
    for target in due:
        start_sending(home, target)


def keep_sending(home: Path, stop: Event) -> None:
    """`send_due` every minute for as long as the app keeps this server running, so a scheduled post goes out
    at its time and not at the next chat. What fails is left for `tick`, which tells the person."""
    while not stop.wait(DUE_EVERY):
        with suppress(Exception):
            send_due(home)


def build(home: Path, *, cards: bool = False, remote: bool = False) -> MCPServer:
    """The server. `cards` lets a chat app that can show an approval card answer there; off, every approval
    goes to the browser page. `remote` is for agents that come in over HTTP: what such a caller says about
    itself proves nothing, so it gets a card only if the person trusts that agent with cards (`videochain
    agents trust NAME`), it can only add videos from the videos folder, and signing in to a network stays with
    the person."""
    trusted = AgentKeys(home)
    jobs = JOBS

    def cards_on() -> bool:
        if not remote:
            return cards
        agent = AGENT.get()
        return agent is not None and trusted.trusts_cards(agent)

    instructions = INSTRUCTIONS + REMOTE_NOTE if remote else INSTRUCTIONS
    server = MCPServer("video-chain", instructions=instructions, version=__version__)

    async def only_looking(ctx: ServerRequestContext, call_next: CallNext) -> HandlerResult:
        """An agent whose key only reads calls only the tools that change nothing. Checked here, on every call,
        from the tools' own annotations, so a new tool is covered by how it is marked, not by a list. A remote call
        with no agent named behind it fails closed: it may only look too."""
        agent = AGENT.get()
        if remote and ctx.method == "tools/call" and (agent is None or trusted.reads_only(agent)):
            name = (ctx.params or {}).get("name")
            looks = {
                tool.name for tool in await server.list_tools() if tool.annotations and tool.annotations.read_only_hint
            }
            if name not in looks:
                return CallToolResult(content=[TextContent(type="text", text=ONLY_LOOKS)], is_error=True)
        return await call_next(ctx)

    server.middleware.append(only_looking)

    @server.tool(annotations=LOCAL)
    def setup(
        open_page: Annotated[
            bool | None,
            Field(
                description="Open the setup page in the person's browser. By default only while nothing is connected"
            ),
        ] = None,
    ) -> str:
        """What is set up and what is missing, with the next step for each network. Starts the settings folder
        the first time. Safe to call any time. On this computer it also opens the setup page in the person's
        browser, where they connect each network themselves, keys included."""
        try:
            fresh = not (home / CONFIG_NAME).exists()  # `setup_text` says so: it starts the folder itself
            nothing_yet = fresh or all(n.state != "connected" for n in network_setup(home))
            shown = False
            # By default a page opens once: calling again while the person is on it (to see how a sign-in went)
            # must not close it under them.
            if not remote and (nothing_yet and not setup_pages.is_open() if open_page is None else open_page):
                shown = bool(webbrowser.open(setup_pages.open()))
            said = setup_text(home, page=shown)
        except KNOWN as err:
            raise ToolError(str(err)) from None
        if not shown:
            return said
        return (
            f"{said}\n\nThe setup page opened in the person's browser. It walks them through each network and takes "
            "the keys there, so they never go into the chat. Ask them to tell you when they are done, then call "
            f"{as_tool('setup')} again to see what is connected. Do not open or read the page yourself."
        )

    def connect_key(network: str) -> str:
        return f"{home}|connect:{network}"

    def start_connect(network: str, client_id: str, secret: str) -> None:
        """A sign-in started from the setup page, in the background: the `connect` tool collects the same one."""

        def sign_in() -> str:
            typed = (client_id, secret) if client_id or secret else None
            return connect_network(home, network, typed=typed)

        jobs.start(connect_key(network), sign_in)

    def signing(network: str) -> Signing | None:
        found = jobs.peek(connect_key(network))
        return Signing(*found) if found is not None else None

    setup_pages = SetupPages(partial(network_setup, home), start_connect, signing)

    @server.tool(annotations=WRITES)
    def connect(
        network: Annotated[Network, Field(description="The network to sign in to")],
    ) -> str:
        """Open the network's sign-in page in the person's browser. Their client ID and secret come from the
        setup page or the extension's settings, never from the chat. Tell the person a browser tab will open. If
        they are still signing in when this answers, call it again once they say they are done."""
        if remote:
            raise ToolError(
                f"the person signs in to {network} on their own computer, with `videochain connect {network}` "
                "or from their desktop chat app"
            )

        def sign_in() -> str:
            try:
                return connect_network(home, network)
            except KNOWN as err:
                raise ToolError(str(err)) from None

        return jobs.run(
            connect_key(network),
            sign_in,
            running=f"The {network} sign-in page is open in the person's browser (it waits 5 minutes). When they "
            f"say they are done, call {as_tool('connect')} with {network} again to see the result.",
        )

    def decide(target: int, digest: str) -> str:
        """The page's Approve button: approve exactly the digest the page showed, from the page's own thread.
        That yes is the only one, so the post starts on its way here, with nobody having to go back and ask."""
        with opened(home) as (_, ctx):
            approve_service(ctx, target, shown_digest=digest, via="page")
        start_sending(home, target)
        return "Uploading"  # until `progress` knows better

    def progress(target: int) -> Progress:
        """How an approved post is doing, for the page the person approved it on."""
        with opened(home) as (settings, ctx):
            now = post_progress(ctx, ctx.targets.get(target), settings)
        if now.state == "working" and jobs.failed(sending(home, target)):
            return Progress("trouble", "It could not start. Ask in the chat to try again.")
        return now

    pages = ApprovalPages(decide, progress=progress)

    def review(targets: TargetIds) -> Review:
        """What the person will see, and the digest of exactly that. Worked out once per round, for the card
        and for the approval both, so what is approved is what was shown."""
        posts = []
        with opened(home) as (settings, ctx):
            records = [ctx.targets.get(target) for target in dict.fromkeys(targets)]
            if len({record.post_id for record in records}) > 1:
                raise ToolError("one approval is about one video: ask for the targets of each post on their own")
            for record in records:
                if already_approved(record):
                    sends = as_tool("publish", str(record.id))
                    raise ToolError(f"target {record.id} is already approved: {sends} sends it")
                screen = review_screen(ctx, record, settings.timezone)
                if screen.problems:
                    raise ToolError("\n".join([*screen.lines, FIX_FIRST]))
                posts.append(Post(record.id, screen))
            video = ctx.request_for(records[0]).file
        return Review(tuple(posts), video)

    def ask_approval(
        shown: Annotated[Review, Resolve(review)], call: Call, in_browser: bool = False
    ) -> Elicit[Approval] | InBrowser:
        """The browser page, or the approval card when the person turned cards on, the chat app can show one
        and the review fits it. If the target changes before they answer, the card changes and asks again."""
        if cards_on() and not in_browser and shown.card is not None and shows_cards(call):
            return Elicit(shown.card, Approval)
        return InBrowser()

    def open_page(shown: Review) -> str:
        url = pages.open(shown.posts, shown.video)
        numbers = [str(post.target) for post in shown.posts]
        all_of_them = f"{as_tool('publish')} with {', '.join(numbers)}"
        if not webbrowser.open(url):
            commands = " and ".join(f"`videochain approve {number}`" for number in numbers)
            raise ToolError(
                "could not open a browser on this computer, so nothing was approved: the person approves it with "
                f"{commands} in their own terminal"
            )
        one = len(numbers) == 1
        return (
            f"An approval page for target{'' if one else 's'} {', '.join(numbers)} opened in the person's browser, "
            "with the video and exactly what will be published. Ask them to approve it there (the page works for an "
            f"hour) and to tell you when they did. {'It goes' if one else 'Each one goes'} out by itself then: "
            f"{all_of_them} says how {'it' if one else 'they'} ended. "
            "Do not open or read the page yourself."
        )

    @server.tool(annotations=LOCAL)
    def approve(
        targets: TargetIds,
        shown: Annotated[Review, Resolve(review)],
        answer: Annotated[ElicitationResult[BaseModel], Resolve(ask_approval)],
        in_browser: Annotated[
            bool, Field(description="Always open the page: for when the person saw no card, or turned cards off")
        ] = False,
    ) -> str:
        """Ask the person to approve a video's posts, all its networks at once. A page opens in their browser
        with the video and exactly what will be published on each, or their chat app shows a card if they turned
        cards on. Only they can answer. Approved on the page, they go out by themselves; after a card, `publish`
        sends it. Call it again if they closed the page."""
        if isinstance(answer, AcceptedElicitation) and isinstance(answer.data, InBrowser):
            return open_page(shown)
        (post,) = shown.posts  # a card asks about one
        target = post.target
        if not (isinstance(answer, AcceptedElicitation) and isinstance(answer.data, Approval) and answer.data.approve):
            return (
                f"Not approved: target {target} stays as it is, and nothing was published. If the person saw no "
                f"approval card, {as_tool('approve', str(target))} with in_browser=true opens the page instead."
            )
        with opened(home) as (_, ctx):
            approve_service(
                ctx, target, shown_digest=post.screen.digest, via="card"
            )  # refusals become ToolErrors in `opened`
        return f"Approved. Publish it with {as_tool('publish', str(target))}."

    def open_question(target: int, question: Question, needs: State) -> str:
        with opened(home) as (settings, ctx):
            record = ctx.targets.get(target)
            if record.state is not needs:
                raise ToolError(f"target {target} is {record.state.value}, not {needs.value}: nothing to settle")
            screen = review_screen(ctx, record, settings.timezone)
            video = ctx.request_for(record).file
        url = pages.ask(target, screen, video, question)
        if not webbrowser.open(url):
            raise ToolError(f"could not open a browser on this computer, so target {target} stays as it is")
        return (
            f"A page about target {target} opened in the person's browser. Ask them to answer it there (it works "
            f"for an hour), then call {as_tool('status')}. Do not open or read the page yourself."
        )

    @server.tool(annotations=OUTWARD)
    def tick() -> str:
        """Do everything that is due: send every approved post that has no time or whose time came, continue
        paused uploads, read published posts back to check them, and look for posts whose upload was
        interrupted. Call it at the start of a chat and after a scheduled time. It only sends posts the person
        already approved."""

        def everything_due() -> str:
            with SENDING, opened(home) as (settings, ctx):
                return tick_text(settings, ctx)

        return jobs.run(
            f"{home}|tick",
            everything_due,
            running=f"Still working: a post is uploading. Call {as_tool('tick')} again in a minute to see the result.",
        )

    @server.tool(annotations=LOCAL)
    def resolve(target: TargetId) -> str:
        """For an `uncertain` target that `tick` could not settle: a page opens in the person's browser and asks
        whether the post is on the network. Only the person answers."""
        with opened(home) as (_, ctx):
            network = ctx.targets.get(target).platform
        name = NETWORKS.get(network, network)

        def answer(choice: str, text: str) -> str:
            with opened(home) as (_, ctx):
                found_id, link = find_post(ctx, target, text) if choice == "found" else (None, None)
                after = resolve_service(ctx, target, remote_id=found_id, url=link)
            if after.state is State.PUBLISHED:
                return "Good, it is marked as posted."
            return "Thanks. Go back to the chat to post it again."

        question = Question(
            title=f"Did this get posted on {name}?",
            lead=f"The upload was cut off, so we are not sure. Open {name}, look at your profile, and tell us "
            "what you see.",
            choices=(("found", "Yes, it is there"), ("not-posted", "No, it is not there")),
            answer=answer,
            field="If it is there, paste its link"
            + (" (leave this empty if it is private: those have no link)" if network == "tiktok" else ""),
            note="Please look first. If you say no, it can be posted again, and you could end up with two.",
        )
        return open_question(target, question, State.UNCERTAIN)

    @server.tool(annotations=LOCAL)
    def accept(target: TargetId) -> str:
        """For a `mismatch` target, whose live post differs from what was approved: a page opens in the person's
        browser and asks whether to keep it as it is. Only the person answers."""

        def answer(choice: str, text: str) -> str:
            with opened(home) as (_, ctx):
                accept_service(ctx, target)
            return "Good, it stays as it is."

        question = Question(
            title="Your post looks different. Keep it?",
            lead="It is live, but it is not exactly what you approved. Take a look at it there. If you like it, "
            "keep it. If not, change it or delete it there yourself.",
            choices=(("accept", "Keep it"), (DECLINE, "Not now")),
            answer=answer,
        )
        return open_question(target, question, State.MISMATCH)

    for uri, name, title in ((POST_CARD, "post-card", "Post preview"), (DASHBOARD, "dashboard", "Your posts")):
        server.resource(uri, name=name, title=title, mime_type=MIME_TYPE, meta={"ui": {"prefersBorder": True}})(
            partial(view_document, uri)
        )

    @server.tool(annotations=READ)
    def agenda(
        since: Annotated[
            str, Field(description="The number the last agenda gave after since=, to hear only what ended after it")
        ] = "",
    ) -> str:
        """What needs doing, in one look, for an agent working on its own schedule: new videos in the videos
        folder, posts waiting for the person's yes, posts on their way, what only the person can settle, and what
        ended (with links). Reads only; changes nothing."""
        with opened(home) as (settings, ctx):
            return agenda_text(settings, ctx, videos_folder(), since, say=as_tool, since_as="since=")

    @server.tool(annotations=READ, meta=shown_in(DASHBOARD))
    def status() -> CallToolResult:
        """Every post and every target: its network, state, time and title. A chat app that shows screens
        draws it as a dashboard for the person."""
        with opened(home) as (settings, ctx):
            networks = ", ".join(sorted(settings.platforms)) or "none"
            said = f"{status_text(settings, ctx, say=as_tool)}\n\nNetworks enabled: {networks}"
            return with_screen(said, dashboard(settings, ctx))

    @server.tool(annotations=ASKS, meta=shown_in(POST_CARD))
    def show(target: TargetId) -> CallToolResult:
        """One target: its settings, draft and history, and exactly what would be published, with anything that
        stops it from going out. A chat app that shows screens also draws a card with the video's post on each
        of its networks, so after `add` this lets the person see the posts before approving."""
        with opened(home) as (settings, ctx):
            shown = target_text(settings, ctx, target)
            record = ctx.targets.get(target)
            post = ctx.posts.get(record.post_id)
            if record.state is not State.DRAFTED:
                said, card = shown, post_card(settings, ctx, target)
            else:
                screen = review_screen(ctx, record, settings.timezone)
                step = (
                    FIX_FIRST
                    if screen.problems
                    else f"To publish it, the person approves it with {as_tool('approve', str(target))}."
                )
                said = "\n".join([shown, "\nWhat would be published", *screen.lines, step])  # the draft as is
                card = post_card(settings, ctx, target, {target: screen})
        picture = still(post.source_path, post.media.duration_s)  # after the store is closed: it reads the video
        return with_screen(said, card, {"videochain/still": picture} if picture else None)

    @server.tool(annotations=WRITES)
    def add(
        file: Annotated[
            str,
            Field(description="The finished video's full path on this computer, or its name from `videos`"),
        ],
        posts: Annotated[list[PostTo], Field(min_length=1, description="One per network it goes to")],
        notes: Annotated[
            str, Field(description="What the video is about, in the person's words: for a network left without a text")
        ] = "",
        at: Annotated[
            str | None, Field(description="When to publish, YYYY-MM-DD HH:MM in the person's timezone")
        ] = None,
        mute: Annotated[bool, Field(description="Remove the video's own sound before uploading")] = False,
    ) -> str:
        """Add a finished video with the post each network gets. Nothing goes out yet: `approve` comes next. The
        same file added again is the same video, and another network can join it later."""
        with opened(home) as (settings, ctx):
            return add_posts(
                settings,
                ctx,
                resolve_video(file, videos_folder(), anywhere=not remote),
                [NewPost(**post.model_dump()) for post in posts],
                notes=notes,
                at=at,
                mute=mute,
                say=as_tool,
            )

    @server.tool(annotations=READ)
    def videos() -> str:
        """The finished videos in the person's videos folder, newest first. Use it when you cannot see this
        computer's files, then pass a name to `add`."""
        return list_videos(videos_folder())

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
        """Stop a target before it goes out, when the person changes their mind. To post the video there
        later, `add` it again: the target starts over and needs a new approval. Something already published
        is deleted on the network, not here."""
        with opened(home) as (_, ctx):
            return cancel_target(ctx, target, by="agent", say=as_tool)

    @server.tool(annotations=OUTWARD)
    def publish(targets: TargetIds) -> str:
        """How the posts the person approved ended, each with its link. It sends an approved one that has not
        started, and continues one in progress; it never uploads the same target twice. A large upload goes on
        after this answers: call it again in a minute."""
        until = jobs.deadline()
        said, failed = [], 0
        for target in dict.fromkeys(targets):
            try:
                said.append(
                    jobs.run(
                        sending(home, target),
                        partial(send, home, target),
                        running=f"Target {target} is still uploading: {as_tool('publish', str(target))} in a minute "
                        "says how it ended.",
                        until=until,
                    )
                )
            except ToolError as err:  # one that cannot go out does not hide how the others ended
                said.append(f"Target {target}: {err}")
                failed += 1
        if failed == len(said):
            raise ToolError("\n".join(said))
        return "\n".join(said)

    return server


def main(argv: Sequence[str] | None = None) -> int:
    """`videochain-mcp`: the server over stdio, for an agent to start; or over HTTP with `--http`, for agents
    in the cloud, behind the person's agent keys."""
    from ..auth.agent_keys import AgentKeys
    from .http import DEFAULT_PORT, serve

    parser = argparse.ArgumentParser(prog="videochain-mcp", description="video-chain's MCP server.")
    parser.add_argument("--home", help="settings folder (default: the OS config folder, or $VIDEOCHAIN_HOME)")
    parser.add_argument("--http", action="store_true", help="serve over HTTP on 127.0.0.1, for agent keys")
    parser.add_argument("--port", type=int, default=DEFAULT_PORT, help=f"HTTP port (default {DEFAULT_PORT})")
    parser.add_argument(
        "--approval-cards",
        action="store_true",
        help="let your chat app show the approval as a card in the chat, instead of the browser page; only for "
        "an app you trust to wait for you (never used with --http)",
    )
    parser.add_argument("--public-host", help="the tunnel's public name, like videochain.example.com")
    parser.add_argument(
        "--tunnel",
        nargs="?",
        const="auto",
        metavar="PROVIDER",
        help="serve over HTTP and open a tunnel too, with its public address set by itself: ngrok, tailscale or "
        "cloudflare (a quick try only); alone, the first of ngrok and tailscale that is installed",
    )
    parser.add_argument(
        "--tunnel-name",
        default=os.environ.get("VIDEOCHAIN_TUNNEL_NAME") or None,
        help="ngrok only: your fixed domain, like your-name.ngrok-free.app (default: $VIDEOCHAIN_TUNNEL_NAME, "
        "or the account's own)",
    )
    parser.add_argument(
        "--phone-host",
        help="approve from your phone: this computer's name in your Tailscale network, like my-pc.tail1234.ts.net "
        "(served with `tailscale serve`; `localhost` tries it on this computer only)",
    )
    parser.add_argument(
        "--phone-port", type=int, default=PHONE_PORT, help=f"the phone page's port (default {PHONE_PORT})"
    )
    args = parser.parse_args(argv)
    if args.tunnel is not None and args.public_host:
        parser.error("--tunnel sets the public name by itself; leave out --public-host")
    safe_output()
    home = form_home(args.home) if args.home is not None else default_home()
    Thread(target=keep_sending, args=(home, Event()), name="scheduled-posts", daemon=True).start()
    if args.phone_host:
        try:
            phone = PhonePages(home, phone_host(args.phone_host), args.phone_port, partial(start_sending, home))
            phone.start()
            print(
                f"Phone approvals: pair a phone at {phone.local_origin}; it approves at {phone.phone_origin}",
                file=sys.stderr,
            )
        except ValueError as err:
            parser.error(str(err))
        except OSError as err:  # another video-chain already serves it: the agent's tools still work here
            print(f"The phone page did not start on port {args.phone_port} ({err.strerror}).", file=sys.stderr)
    if not args.http and args.tunnel is None:
        build(home, cards=args.approval_cards).run("stdio")
        return 0
    if not AgentKeys(home).list():
        print("No agent keys yet: make one with `videochain agents add NAME` first.", file=sys.stderr)
        return 1
    if args.tunnel is not None:
        return serve_online(home, args.port, args.tunnel, args.tunnel_name, serve)
    print(f"video-chain MCP over HTTP at http://127.0.0.1:{args.port}/mcp (agent keys required)", file=sys.stderr)
    serve(home, args.port, args.public_host)
    return 0


def serve_online(
    home: Path,
    port: int,
    choice: str,
    name: str | None,
    serve: Callable[[Path, int, str | None], None],
    tunnel: Callable[..., Tunnel] = Tunnel,
) -> int:
    """HTTP mode and its tunnel in one step: the tunnel starts, its address becomes the public name the server
    accepts, and closing video-chain closes the tunnel."""
    try:
        provider, program = pick(choice)
        say = partial(print, file=sys.stderr)
        say(f"Opening {provider.title}...")

        def ended() -> None:  # the server must not say it is on when nobody can reach it
            say(f"{provider.title} stopped, so your agents cannot reach video-chain. Closing; start it again.")
            _thread.interrupt_main()

        close_on_hangup()
        with tunnel(
            provider, program, port, name, on_step=lambda line: say(f"{provider.title} asks: {line}"), on_end=ended
        ) as on:
            say("")
            say(f"video-chain is ON for your agents, through {provider.title}.")
            say(f"Connector address: {on.address}")
            say("Paste it into Claude, Duet or Muse (Settings > Connectors > Add custom connector), then type that")
            say("agent's key on the page that opens. No key can approve a post: that stays on this computer.")
            if not provider.fixed:
                say("This address changes every time, so the agent's connector stops working when you close this.")
                say("For everyday use, choose --tunnel ngrok or --tunnel tailscale.")
            say("Close this window (Ctrl+C) to turn it off; the tunnel closes with it.")
            with suppress(KeyboardInterrupt):
                serve(home, port, on.host)
    except TunnelError as err:
        print(str(err), file=sys.stderr)
        return 1
    return 0


if __name__ == "__main__":
    sys.exit(main())
