from videochain.domain.errors import ErrorKind, PlatformError, unmapped


def test_unmapped_error_is_uncertain_once_a_body_was_sent() -> None:
    assert unmapped("boom", body_sent=True).kind is ErrorKind.UNCERTAIN
    assert unmapped("boom", body_sent=False).kind is ErrorKind.INVALID


def test_a_reason_cut_short_never_keeps_the_start_of_a_credential() -> None:
    token = "ya29.SENTINEL-TOKEN-VALUE"
    error = PlatformError(ErrorKind.INVALID, ("x" * 50 + "token " + token)[:65]).scrub([token])
    assert "ya29" not in error.reason and error.reason.endswith("[redacted]")
    assert PlatformError(ErrorKind.INVALID, "bad request").scrub([token]).reason == "bad request"
