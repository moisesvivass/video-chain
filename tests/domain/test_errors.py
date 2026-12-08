from videochain.domain.errors import ErrorKind, unmapped


def test_unmapped_error_is_uncertain_once_a_body_was_sent() -> None:
    assert unmapped("boom", body_sent=True).kind is ErrorKind.UNCERTAIN
    assert unmapped("boom", body_sent=False).kind is ErrorKind.INVALID
