from datetime import timedelta

from tests.factories import NOW, media, request
from videochain.domain.models import Capabilities, Draft, Limits, ScheduleWindow, Visibility
from videochain.domain.rules import check


def caps(**limits: object) -> Capabilities:
    return Capabilities(
        visibilities=frozenset({Visibility.PRIVATE, Visibility.PUBLIC}),
        native_schedule=ScheduleWindow(timedelta(minutes=10), timedelta(days=29)),
        readback_fields=frozenset(),
        limits=Limits(**limits),  # type: ignore[arg-type]
    )


def fields(problems: list) -> list[str]:  # type: ignore[type-arg]
    return [p.field for p in problems]


def test_a_good_request_passes() -> None:
    assert check(request(), caps(max_duration_s=60, text_max=100), NOW) == []


def test_visibility_must_be_offered() -> None:
    assert fields(check(request(visibility=Visibility.UNLISTED), caps(), NOW)) == ["visibility"]


def test_an_option_the_platform_does_not_read_is_refused_and_the_known_ones_are_named() -> None:
    """A typo such as `made_for_kid` would otherwise be ignored, and the video would go out declared wrong."""
    known = Capabilities(
        visibilities=frozenset({Visibility.PRIVATE}),
        native_schedule=None,
        readback_fields=frozenset(),
        limits=Limits(),
        options=frozenset({"made_for_kids"}),
    )
    assert check(request(options={"made_for_kids": "true"}), known, NOW) == []
    (problem,) = check(request(options={"made_for_kid": "true"}), known, NOW)
    assert problem.field == "options" and "'made_for_kid'" in problem.message and "made_for_kids" in problem.message


def test_duration_bounds() -> None:
    assert fields(check(request(media=media(duration_s=2)), caps(min_duration_s=3), NOW)) == ["duration"]
    assert fields(check(request(media=media(duration_s=95)), caps(max_duration_s=90), NOW)) == ["duration"]


def test_file_size() -> None:
    assert fields(check(request(), caps(max_bytes=1000), NOW)) == ["file"]


def test_text_lengths_and_required_title() -> None:
    draft = Draft(version=1, text="x" * 11, title="")
    assert fields(check(request(draft=draft), caps(text_max=10, title_required=True), NOW)) == [
        "title",
        "text",
    ]
    long_title = Draft(version=1, text="ok", title="t" * 6)
    assert fields(check(request(draft=long_title), caps(title_max=5), NOW)) == ["title"]


def test_schedule_must_be_aware_future_and_inside_the_window() -> None:
    naive = (NOW + timedelta(days=1)).replace(tzinfo=None)
    assert fields(check(request(publish_at=naive), caps(), NOW)) == ["publish_at"]
    assert fields(check(request(publish_at=NOW - timedelta(minutes=1)), caps(), NOW)) == ["publish_at"]
    assert fields(check(request(publish_at=NOW + timedelta(minutes=5)), caps(), NOW)) == ["publish_at"]
    assert fields(check(request(publish_at=NOW + timedelta(days=30)), caps(), NOW)) == ["publish_at"]
    assert check(request(publish_at=NOW + timedelta(days=2)), caps(), NOW) == []
