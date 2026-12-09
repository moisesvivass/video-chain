"""Credential shapes and paste checks: guardrails against a secret put in the wrong place."""

from __future__ import annotations

import pytest

from videochain.domain.credentials import paste_problem, secret_kind

# Built at run time so this file never holds a string a scanner would take for a real key.
SAMPLES = {
    "a Google client secret": "GOCSPX-" + "a" * 28,
    "a Google access token": "ya29." + "b" * 40,
    "a Google refresh token": "1//0" + "c" * 40,
    "an Anthropic API key": "sk-ant-" + "d" * 40,
    "a Meta access token": "EAA" + "e" * 40,
    "an Instagram access token": "IGAA" + "f" * 40,
    "a TikTok token": "act." + "g" * 40,
    "a Pinterest token": "pina_" + "h" * 40,
    "a GitHub token": "ghp_" + "i" * 36,
    "a private key": "-----BEGIN " + "PRIVATE KEY-----",
}


@pytest.mark.parametrize(("kind", "value"), SAMPLES.items())
def test_each_known_shape_is_recognised(kind: str, value: str) -> None:
    assert secret_kind(f'x = "{value}"') == kind


@pytest.mark.parametrize(
    ("pasted", "problem"),
    [
        ("", "nothing"),
        ("GOCSPX-abc def", "spaces"),
        ("same-as-id", "client ID"),
    ],
)
def test_a_paste_that_is_surely_wrong_is_explained(pasted: str, problem: str) -> None:
    reason = paste_problem(pasted, client_id="same-as-id")
    assert reason is not None and problem in reason


def test_a_plausible_secret_passes() -> None:
    assert paste_problem("GOCSPX-" + "z" * 28, client_id="1234-abc.apps.googleusercontent.com") is None
