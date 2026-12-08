from dataclasses import replace
from datetime import timedelta

import pytest

from tests.factories import NOW, request
from videochain.domain.digest import approval_digest
from videochain.domain.models import Draft, Sound, Visibility


def test_digest_is_stable() -> None:
    assert approval_digest(request()) == approval_digest(request())


def test_option_order_does_not_matter() -> None:
    a = request(options={"x": "1", "y": "2"})
    b = request(options={"y": "2", "x": "1"})
    assert approval_digest(a) == approval_digest(b)


@pytest.mark.parametrize(
    "changes",
    [
        {"platform": "youtube"},
        {"account_id": "acct-2"},
        {"file_sha256": "b" * 64},
        {"draft": Draft(version=2, text="A caption", title="A title", tags=("one", "two"))},
        {"draft": Draft(version=1, text="Another caption", title="A title", tags=("one", "two"))},
        {"draft": Draft(version=1, text="A caption", title="Other", tags=("one", "two"))},
        {"draft": Draft(version=1, text="A caption", title="A title", tags=("one",))},
        {"visibility": Visibility.PUBLIC},
        {"sound": Sound.MUTE},
        {"publish_at": NOW + timedelta(days=1)},
        {"options": {"board_id": "123"}},
    ],
)
def test_every_approved_field_changes_the_digest(changes: dict[str, object]) -> None:
    assert approval_digest(replace(request(), **changes)) != approval_digest(request())


def test_target_id_and_file_path_do_not_change_the_digest() -> None:
    """The digest is about content, not bookkeeping: a moved file with the same hash is the same file."""
    from pathlib import Path

    assert approval_digest(request(target_id=9, file=Path("elsewhere.mp4"))) == approval_digest(request())
