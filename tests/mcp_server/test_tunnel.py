"""The one-step tunnel for HTTP mode: it finds the provider, reads the public address from the provider's own
output, gives it to the server as its public name, and closes when video-chain closes."""

from __future__ import annotations

import subprocess
import sys
import time
from collections.abc import Sequence
from pathlib import Path
from typing import Any

import pytest

from videochain.auth.agent_keys import AgentKeys
from videochain.mcp import server as server_module
from videochain.mcp.server import main, serve_online
from videochain.mcp.tunnel import _JOBS, PROVIDERS, Process, Tunnel, TunnelError, _start, pick


def fake(*lines: str, stay: bool = True) -> Any:
    """A start function that runs a real process printing `lines`, like a tunnel program would."""
    script = "import sys, time\n" + "".join(f"print({line!r}, flush=True)\n" for line in lines)
    if stay:
        script += "time.sleep(60)\n"
    started: list[subprocess.Popen[str]] = []

    def start(_command: Sequence[str]) -> Process:
        process = subprocess.Popen(  # noqa: S603
            [sys.executable, "-c", script], stdout=subprocess.PIPE, stderr=subprocess.STDOUT, text=True
        )
        started.append(process)
        return process

    start.started = started  # type: ignore[attr-defined]
    return start


def installed(*programs: str) -> Any:
    return lambda program: f"/usr/bin/{program}" if program in programs else None


# --- choosing a provider


def test_alone_it_takes_the_first_installed_fixed_address() -> None:
    assert pick(None, installed("tailscale", "ngrok", "cloudflared"))[0].name == "ngrok"
    assert pick("auto", installed("tailscale", "cloudflared"))[0].name == "tailscale"


def test_a_quick_tunnel_is_never_picked_by_itself() -> None:
    with pytest.raises(TunnelError, match="No tunnel program is installed") as err:
        pick(None, installed("cloudflared"))
    assert "ngrok.com/download" in str(err.value) and "tailscale.com/download" in str(err.value)
    assert pick("cloudflare", installed("cloudflared")) == (PROVIDERS["cloudflare"], "/usr/bin/cloudflared")


def test_a_named_provider_that_is_missing_says_where_to_get_it() -> None:
    with pytest.raises(TunnelError, match=r"ngrok is not installed\. Install it from https://ngrok\.com"):
        pick("ngrok", installed("tailscale"))
    with pytest.raises(TunnelError, match="No tunnel called 'zerotier'"):
        pick("zerotier", installed())


# --- what each provider is started with


def test_each_provider_listens_to_this_computer_only() -> None:
    assert PROVIDERS["cloudflare"].command("cloudflared", 8790, None) == [
        "cloudflared",
        "tunnel",
        "--no-autoupdate",
        "--url",
        "http://127.0.0.1:8790",
    ]
    assert PROVIDERS["ngrok"].command("ngrok", 8790, "me.ngrok-free.app") == [
        "ngrok",
        "http",
        "8790",
        "--url",
        "me.ngrok-free.app",
        "--inspect=false",
        "--log",
        "stdout",
        "--log-format",
        "logfmt",
    ]
    assert PROVIDERS["ngrok"].command("ngrok", 8790, None)[:3] == ["ngrok", "http", "8790"]
    # in the foreground, never --bg: nothing stays open on the internet after video-chain closes
    assert PROVIDERS["tailscale"].command("tailscale", 8790, None) == ["tailscale", "funnel", "127.0.0.1:8790"]


def test_a_name_is_refused_where_the_provider_cannot_use_it() -> None:
    with pytest.raises(TunnelError, match="new address each time"):
        PROVIDERS["cloudflare"].command("cloudflared", 8790, "mine.example.com")
    with pytest.raises(TunnelError, match=r"\*\.ts\.net"):
        PROVIDERS["tailscale"].command("tailscale", 8790, "mine.example.com")


@pytest.mark.parametrize(
    ("provider", "line", "host"),
    [
        (
            "cloudflare",
            "2026-12-12T20:00:00Z INF |  https://quiet-river-bread.trycloudflare.com                  |",
            "quiet-river-bread.trycloudflare.com",
        ),
        (
            "ngrok",
            't=2026-12-12T20:00:00 lvl=info msg="started tunnel" obj=tunnels name=command_line addr=http://'
            "localhost:8790 url=https://me.ngrok-free.app",
            "me.ngrok-free.app",
        ),
        ("tailscale", "https://moi-laptop.tail1234.ts.net/", "moi-laptop.tail1234.ts.net"),
    ],
)
def test_the_address_is_read_from_the_providers_own_output(provider: str, line: str, host: str) -> None:
    start = fake("starting...", line)
    with Tunnel(PROVIDERS[provider], "prog", 8790, start=start) as tunnel:
        assert tunnel.host == host
        assert tunnel.address == f"https://{host}/mcp"


def test_ngroks_web_inspector_is_not_taken_for_the_address() -> None:
    start = fake(
        't=1 lvl=info msg="starting web service" obj=web addr=127.0.0.1:4040 allow_hosts=[]',
        't=2 lvl=info msg="started tunnel" obj=tunnels url=https://me.ngrok-free.app',
    )
    with Tunnel(PROVIDERS["ngrok"], "ngrok", 8790, start=start) as tunnel:
        assert tunnel.host == "me.ngrok-free.app"


# --- starting and stopping


def test_closing_video_chain_closes_the_tunnel() -> None:
    start = fake("https://moi-laptop.tail1234.ts.net/")
    with Tunnel(PROVIDERS["tailscale"], "tailscale", 8790, start=start) as tunnel:
        assert tunnel.running
    process = start.started[0]
    assert process.poll() is not None
    assert not tunnel.running


def test_a_tunnel_that_stops_early_says_what_it_said() -> None:
    start = fake("ERROR: authentication failed: Your account is not signed in", stay=False)
    with pytest.raises(TunnelError, match="ngrok did not give an address") as err:
        Tunnel(PROVIDERS["ngrok"], "ngrok", 8790, start=start).__enter__()
    assert "authentication failed" in str(err.value)


def test_a_tunnel_that_never_gives_an_address_is_stopped() -> None:
    start = fake("still thinking")
    with pytest.raises(TunnelError, match="did not give an address"):
        Tunnel(PROVIDERS["cloudflare"], "cloudflared", 8790, wait=0.5, start=start).__enter__()
    assert start.started[0].poll() is not None  # nothing left running


def test_a_program_that_cannot_start_is_said_in_words() -> None:
    def start(_command: Sequence[str]) -> Process:
        raise FileNotFoundError(2, "No such file or directory")

    with pytest.raises(TunnelError, match="did not start: No such file or directory"):
        Tunnel(PROVIDERS["ngrok"], "ngrok", 8790, start=start).__enter__()


def test_a_step_for_the_person_is_passed_on() -> None:
    asked: list[str] = []
    start = fake(
        "Funnel is not enabled on your tailnet.",
        "To enable, visit: https://login.tailscale.com/f/funnel?node=abc",
        stay=False,
    )
    with pytest.raises(TunnelError):
        Tunnel(PROVIDERS["tailscale"], "tailscale", 8790, start=start, on_step=asked.append).__enter__()
    assert asked == ["To enable, visit: https://login.tailscale.com/f/funnel?node=abc"]


# --- the one step: tunnel, then server with its address


class FakeTunnel:
    def __init__(self, provider: Any, program: str, port: int, name: str | None, **_: Any) -> None:
        self.provider, self.program, self.port, self.name = provider, program, port, name
        self.host = "me.ngrok-free.app"
        self.closed = False
        made.append(self)

    @property
    def address(self) -> str:
        return f"https://{self.host}/mcp"

    def __enter__(self) -> FakeTunnel:
        return self

    def __exit__(self, *_: object) -> None:
        self.closed = True


made: list[FakeTunnel] = []


def test_the_server_gets_the_tunnels_address_as_its_public_name(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch, capsys: pytest.CaptureFixture[str]
) -> None:
    made.clear()
    monkeypatch.setattr("shutil.which", installed("ngrok"))
    served: list[tuple[Path, int, str | None]] = []

    def serve(home: Path, port: int, host: str | None) -> None:
        assert not made[0].closed  # the tunnel is open while the server runs
        served.append((home, port, host))

    assert serve_online(tmp_path, 8790, "auto", None, serve, tunnel=FakeTunnel) == 0  # type: ignore[arg-type]
    assert served == [(tmp_path, 8790, "me.ngrok-free.app")]
    assert made[0].closed
    said = capsys.readouterr().err
    assert "video-chain is ON" in said and "Connector address: https://me.ngrok-free.app/mcp" in said
    assert "changes every time" not in said


def test_a_quick_tunnel_warns_that_its_address_changes(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch, capsys: pytest.CaptureFixture[str]
) -> None:
    monkeypatch.setattr("shutil.which", installed("cloudflared"))
    assert serve_online(tmp_path, 8790, "cloudflare", None, lambda *_: None, tunnel=FakeTunnel) == 0  # type: ignore[arg-type]
    assert "changes every time" in capsys.readouterr().err


def test_without_a_tunnel_program_nothing_is_served(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch, capsys: pytest.CaptureFixture[str]
) -> None:
    monkeypatch.setattr("shutil.which", installed())
    served: list[object] = []
    assert serve_online(tmp_path, 8790, "auto", None, lambda *a: served.append(a)) == 1
    assert not served
    assert "No tunnel program is installed" in capsys.readouterr().err


def test_main_opens_http_mode_with_the_tunnel(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    AgentKeys(tmp_path).add("Duet")
    seen: list[tuple[Any, ...]] = []
    monkeypatch.setattr(server_module, "serve_online", lambda *a: seen.append(a) or 0)
    monkeypatch.setattr(server_module, "keep_sending", lambda *_: None)
    monkeypatch.delenv("VIDEOCHAIN_TUNNEL_NAME", raising=False)
    assert main(["--home", str(tmp_path), "--tunnel"]) == 0
    assert seen[0][2:4] == ("auto", None)
    assert main(["--home", str(tmp_path), "--tunnel", "ngrok", "--tunnel-name", "me.ngrok-free.app"]) == 0
    assert seen[1][2:4] == ("ngrok", "me.ngrok-free.app")


def test_main_needs_an_agent_key_before_opening_a_tunnel(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    seen: list[object] = []
    monkeypatch.setattr(server_module, "serve_online", lambda *a: seen.append(a) or 0)
    monkeypatch.setattr(server_module, "keep_sending", lambda *_: None)
    assert main(["--home", str(tmp_path), "--tunnel"]) == 1
    assert not seen


def test_main_refuses_a_public_host_beside_the_tunnel(tmp_path: Path) -> None:
    with pytest.raises(SystemExit):
        main(["--home", str(tmp_path), "--tunnel", "--public-host", "x.example.com"])


def test_cloudflares_own_api_in_an_error_is_not_taken_for_the_address() -> None:
    # what cloudflared prints when it cannot reach Cloudflare (seen on a machine without that network)
    start = fake(
        'failed to request quick Tunnel: Post "https://api.trycloudflare.com/tunnel": dial tcp: no such host',
        stay=False,
    )
    with pytest.raises(TunnelError, match="did not give an address") as err:
        Tunnel(PROVIDERS["cloudflare"], "cloudflared", 8790, start=start).__enter__()
    assert "failed to request quick Tunnel" in str(err.value)


def test_an_address_in_an_error_line_is_not_taken() -> None:
    start = fake("ERROR: failed to start tunnel url=https://taken.ngrok-free.app", stay=False)
    with pytest.raises(TunnelError):
        Tunnel(PROVIDERS["ngrok"], "ngrok", 8790, start=start).__enter__()


def test_a_tunnel_that_dies_while_serving_is_reported() -> None:
    ended: list[bool] = []
    start = fake("url=https://me.ngrok-free.app", stay=False)
    with Tunnel(PROVIDERS["ngrok"], "ngrok", 8790, start=start, on_end=lambda: ended.append(True)) as tunnel:
        start.started[0].wait(timeout=5)
        for _ in range(50):
            if ended:
                break
            time.sleep(0.1)
        assert ended == [True]
        assert not tunnel.running


def test_closing_it_ourselves_is_not_reported_as_a_death() -> None:
    ended: list[bool] = []
    start = fake("url=https://me.ngrok-free.app")
    with Tunnel(PROVIDERS["ngrok"], "ngrok", 8790, start=start, on_end=lambda: ended.append(True)):
        pass
    time.sleep(0.3)
    assert ended == []


@pytest.mark.skipif(sys.platform == "win32", reason="sessions are POSIX")
def test_the_persons_ctrl_c_reaches_video_chain_not_the_tunnel() -> None:
    import os

    process = _start([sys.executable, "-c", "import time; time.sleep(30)"])
    try:
        pid = process.pid  # type: ignore[attr-defined]
        assert os.getsid(pid) != os.getsid(0)  # its own session: the terminal's Ctrl+C does not reach it
    finally:
        process.kill()
        process.wait()


@pytest.mark.skipif(sys.platform != "win32", reason="job objects are Windows")
def test_on_windows_the_tunnel_cannot_outlive_video_chain() -> None:
    import ctypes

    process = _start([sys.executable, "-c", "import time; time.sleep(30)"])
    try:
        inside = ctypes.c_int()
        handle = int(process._handle)  # type: ignore[attr-defined]
        assert ctypes.windll.kernel32.IsProcessInJob(handle, _JOBS[-1], ctypes.byref(inside))  # type: ignore[attr-defined,unused-ignore]
        assert inside.value
    finally:
        process.kill()
        process.wait()


@pytest.mark.skipif(sys.platform == "win32", reason="Windows has no hangup signal; the job above covers it")
def test_a_closed_terminal_stops_video_chain_like_ctrl_c_so_the_tunnel_closes() -> None:
    """The tunnel's own session never hears the terminal close: video-chain must, and leave through its `with`."""
    import os
    import signal

    script = (
        "import time\n"
        "from videochain.mcp.tunnel import close_on_hangup\n"
        "close_on_hangup()\n"
        "try:\n"
        "    print('ready', flush=True)\n"
        "    time.sleep(30)\n"
        "except KeyboardInterrupt:\n"
        "    print('closed', flush=True)\n"
    )
    child = subprocess.Popen([sys.executable, "-c", script], stdout=subprocess.PIPE, text=True)  # noqa: S603
    try:
        assert child.stdout is not None and child.stdout.readline().strip() == "ready"
        os.kill(child.pid, signal.SIGHUP)
        out, _ = child.communicate(timeout=10)
        assert out.strip() == "closed"
    finally:
        child.kill()
