"""The review screen: exactly what one target will publish, worked out once and shown three ways (the
browser page, the chat app's card and the terminal), so every way of approving says the same thing."""

from __future__ import annotations

from dataclasses import dataclass
from datetime import datetime
from zoneinfo import ZoneInfo

from ..domain.digest import approval_digest
from ..domain.errors import ErrorKind, PlatformError
from ..domain.models import Problem, PublishRequest, Sound, Visibility
from ..domain.paths import shown_path
from ..domain.ports import SupportsAccountCheck
from ..services.context import Context
from ..store.records import TargetRecord
from .show import draft_lines, options_line, shown

NETWORKS = {
    "youtube": "YouTube",
    "instagram": "Instagram",
    "tiktok": "TikTok",
    "facebook": "Facebook",
    "pinterest": "Pinterest",
    "local": "this computer",
}
WHO = {
    Visibility.PRIVATE: "Only you",
    Visibility.UNLISTED: "Anyone with the link",
    Visibility.PUBLIC: "Everyone",
}


IN_APP_WHO = "You choose, when you post it from the TikTok app"


def is_draft(target: TargetRecord) -> bool:
    """Whether the target is sent to the network's app as a draft for the person to post, not posted."""
    return target.platform == "tiktok" and target.options.get("inbox") == "true"


@dataclass(frozen=True)
class Screen:
    """Every value is ready to show: hidden characters are written out, so none can fake a line."""

    digest: str
    network: str
    account: str
    who: str
    public: bool
    when: str
    scheduled: bool
    muted: bool
    title: str
    text: str
    tags: tuple[str, ...]
    declares: tuple[str, ...]
    unsent: str
    notes: tuple[str, ...]
    file: str
    options: str
    draft: tuple[str, ...]  # the same title, tags and text as lines, for the terminal and the card
    problems: tuple[Problem, ...] = ()
    handle: str = ""  # the account's name alone, without a note on why it could not be checked
    drafted: bool = False  # sent to the network's app as a draft for the person to post, not posted
    file_name: str = ""
    vertical: bool = True  # taller than wide: a phone's feed fills its screen with it
    """The video's file name alone, for a page: a page can be shared as a picture, and the folders around the file
    can name the person (C:\\Users\\name\\...)."""

    @property
    def name(self) -> str:
        """The account as the network's app shows it."""
        return self.handle or self.account

    @property
    def seen_icon(self) -> str:
        return "everyone" if self.public else "link" if "link" in self.who else "lock"

    @property
    def seen_words(self) -> str:
        """Who can see it, as a sentence."""
        return self.who if self.drafted or "(" in self.who else f"{self.who} can see it"

    @property
    def sound(self) -> str:
        return "Removed" if self.muted else "As in the video"

    @property
    def lines(self) -> list[str]:
        return [
            f"Publish to {self.network}: {self.account}",
            f"  file:       {self.file}",
            f"  seen by:    {self.who}",
            f"  when:       {self.when}",
            f"  sound:      {self.sound}",
            *self.draft,
            *(f"  setting:    {said}" for said in self.declares),
            *([f"  options:    {self.options}"] if self.options != "none" else []),
            *([f"  not sent:   {self.unsent}"] if self.unsent else []),
            *(f"  note: {note}" for note in self.notes),
            *(f"  problem with {p.field}: {p.message}" for p in self.problems),
        ]


def review_screen(ctx: Context, target: TargetRecord, tz: ZoneInfo) -> Screen:
    """What would be published, with the digest of exactly that and whatever stops it from going out."""
    request = ctx.request_for(target)
    platform = ctx.platform(target.platform)
    caps, draft = platform.capabilities, request.draft
    network = NETWORKS.get(target.platform, target.platform)
    unsent = [f for f, value in (("title", draft.title), ("tags", draft.tags)) if value and f not in caps.sends]
    account, handle, signed_out = _account(ctx, target, network)
    drafted = is_draft(target)  # who sees it is chosen in the app, not here
    return Screen(
        digest=approval_digest(request),
        network=network,
        account=account,
        who=IN_APP_WHO if drafted else _who(request, native=caps.native_schedule is not None),
        public=request.visibility is Visibility.PUBLIC and not drafted,
        when=_when(request.publish_at, tz, network, native=caps.native_schedule is not None),
        scheduled=request.publish_at is not None,
        muted=request.sound is Sound.MUTE,
        title=shown(draft.title) if "title" in caps.sends else "",
        text=shown(draft.text, allow="\n\t"),
        tags=tuple(shown(t) for t in draft.tags) if "tags" in caps.sends else (),
        declares=platform.declares(request),
        unsent=f"{' and '.join(unsent)} ({network} takes only what is shown)" if unsent else "",
        notes=caps.notes,
        file=shown(shown_path(request.file)),
        options=options_line(request.options),
        draft=tuple(draft_lines(draft, 10, caps.sends)),
        problems=(
            *signed_out,
            *_account_problems(platform, request, signed_out),
            *ctx.problems(request, ctx.clock.now()),
        ),
        handle=handle,
        drafted=drafted,
        vertical=request.media.is_vertical,
    )


def _account(ctx: Context, target: TargetRecord, network: str) -> tuple[str, str, tuple[Problem, ...]]:
    """The account by the name a person knows it by, asked of the network now: the settings only hold an id,
    and the sign-in may have been to another channel than they think. A sign-in that is missing or over is a
    problem: nobody should say yes to a post that cannot go out. Returns (as said, name alone, problems)."""
    known = shown(target.account_id)
    try:
        name = ctx.platform(target.platform).account_name()
    except PlatformError as err:
        if err.kind is ErrorKind.AUTH:
            return known, known, (Problem("account", f"you are not signed in to {network}: {shown(err.reason)}"),)
        return f"{known} (its name could not be checked just now)", known, ()
    said = shown(name) or known
    return said, said, ()


def _account_problems(platform: object, request: PublishRequest, signed_out: tuple[Problem, ...]) -> list[Problem]:
    """What the network says about the account itself, when it can tell: nothing to ask while signed out."""
    return platform.account_problems(request) if isinstance(platform, SupportsAccountCheck) and not signed_out else []


def _who(request: PublishRequest, *, native: bool) -> str:
    who = WHO[request.visibility]
    if native and request.publish_at is not None and request.visibility is Visibility.PUBLIC:
        return f"{who}, once it goes out (only you until then)"
    return who


def spoken_time(at: datetime, tz: ZoneInfo) -> str:
    local = at.astimezone(tz)
    return f"{local:%A, %B} {local.day}, {local:%Y} at {local.hour % 12 or 12}:{local:%M %p %Z}"


def _when(at: datetime | None, tz: ZoneInfo, network: str, *, native: bool) -> str:
    if at is None:
        return "Right away"
    said = spoken_time(at, tz)
    if native:
        return said
    return f"{said}. Keep this computer on and your chat app open then: {network} cannot hold a post for later"
