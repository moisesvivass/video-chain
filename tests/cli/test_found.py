"""The post a person found: its id read from the link they paste, or the id itself."""

from __future__ import annotations

import pytest

from videochain.frontend.found import post_id
from videochain.frontend.show import InputError


@pytest.mark.parametrize(
    ("platform", "text", "expected"),
    [
        ("youtube", "https://www.youtube.com/watch?v=dQw4w9WgXcQ", "dQw4w9WgXcQ"),
        ("youtube", "https://youtube.com/shorts/dQw4w9WgXcQ?feature=share", "dQw4w9WgXcQ"),
        ("youtube", "https://youtu.be/dQw4w9WgXcQ", "dQw4w9WgXcQ"),
        ("tiktok", "https://www.tiktok.com/@someone/video/7312345678901234567", "7312345678901234567"),
        ("instagram", "17912345678901234", "17912345678901234"),
    ],
)
def test_the_id_is_read_from_a_link_or_taken_as_given(platform: str, text: str, expected: str) -> None:
    assert post_id(platform, text)[0] == expected


@pytest.mark.parametrize(
    ("platform", "text"),
    [
        ("youtube", ""),
        ("youtube", "https://example.com/watch?v=dQw4w9WgXcQ"),
        ("instagram", "https://www.instagram.com/reel/AbCdEf/"),
        ("tiktok", "<script>"),
    ],
)
def test_anything_else_is_refused_in_words(platform: str, text: str) -> None:
    with pytest.raises(InputError):
        post_id(platform, text)
