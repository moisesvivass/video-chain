"""One step for HTTP mode: open the tunnel that gives the person's computer a public `https://` address, read
the address it prints, and close it again when video-chain stops.

Each provider is a program the person installed and signed in to themselves (cloudflared, ngrok, tailscale).
video-chain only starts it and reads its output: it never sees, asks for or stores the provider's own login,
which stays in that program's settings on the person's computer. Adding a provider is one more `Provider`."""

from __future__ import annotations

import re
import shutil
import signal
import subprocess
import sys
from collections import deque
from collections.abc import Callable, Sequence
from dataclasses import dataclass, field
from threading import Event, Thread
from types import TracebackType
from typing import IO, Protocol

WAIT = 30.0  # seconds a tunnel may take to print its address
KEEP = 8  # last lines of the tunnel's output kept, to say why it stopped
FAILED = re.compile(r"\b(error|failed|fatal)\b", re.IGNORECASE)  # a line naming an address it could not reach


class TunnelError(Exception):
    """A tunnel that could not start, in words for the person."""


@dataclass(frozen=True)
class Provider:
    name: str  # what the person types after --tunnel
    program: str  # the program on their computer
    title: str
    fixed: bool  # whether the address stays the same from one start to the next
    install: str  # where to get it
    arguments: Callable[[int, str | None], list[str]]
    address: re.Pattern[str]  # finds the public address in the program's output
    steps: re.Pattern[str] | None = None  # a line asking the person to do something first, like a sign-in link

    def command(self, program: str, port: int, name: str | None) -> list[str]:
        return [program, *self.arguments(port, name)]


def _cloudflare(port: int, name: str | None) -> list[str]:
    if name:
        raise TunnelError(
            "A Cloudflare quick tunnel makes a new address each time and cannot take a name. For a fixed address, "
            "use --tunnel ngrok or --tunnel tailscale."
        )
    return ["tunnel", "--no-autoupdate", "--url", f"http://127.0.0.1:{port}"]


def _ngrok(port: int, name: str | None) -> list[str]:
    fixed = ["--url", name] if name else []  # without it ngrok uses the account's own free domain
    # --inspect=false: ngrok's local inspector would otherwise keep every request, keys included, on port 4040
    return ["http", str(port), *fixed, "--inspect=false", "--log", "stdout", "--log-format", "logfmt"]


def _tailscale(port: int, name: str | None) -> list[str]:
    if name:
        raise TunnelError("Tailscale Funnel always uses this computer's own *.ts.net name; leave out --tunnel-name.")
    return ["funnel", f"127.0.0.1:{port}"]  # in the foreground: it ends with video-chain, nothing stays open


PROVIDERS: dict[str, Provider] = {
    provider.name: provider
    for provider in (
        Provider(
            name="tailscale",
            program="tailscale",
            title="Tailscale Funnel",
            fixed=True,
            install="https://tailscale.com/download",
            arguments=_tailscale,
            address=re.compile(r"https://([a-z0-9-]+(?:\.[a-z0-9-]+)*\.ts\.net)\b", re.IGNORECASE),
            steps=re.compile(r"https://login\.tailscale\.com/\S+"),
        ),
        Provider(
            name="ngrok",
            program="ngrok",
            title="ngrok",
            fixed=True,
            install="https://ngrok.com/download",
            arguments=_ngrok,
            address=re.compile(r"\burl=https://([a-z0-9.-]+)", re.IGNORECASE),
            steps=re.compile(r"https://dashboard\.ngrok\.com/\S+"),
        ),
        Provider(
            name="cloudflare",
            program="cloudflared",
            title="Cloudflare quick tunnel",
            fixed=False,
            install="https://developers.cloudflare.com/cloudflare-one/connections/connect-networks/downloads/",
            arguments=_cloudflare,
            address=re.compile(r"https://(?!api\.)([a-z0-9-]+\.trycloudflare\.com)\b", re.IGNORECASE),
        ),
    )
}
# The order `--tunnel` with no name tries them in. Only fixed addresses: an agent's sign-in is tied to the
# address, so a new one each start would mean adding the connector again. A quick tunnel is for a try only,
# by its name.
PREFERENCE = ("ngrok", "tailscale")


def pick(choice: str | None, find: Callable[[str], str | None] | None = None) -> tuple[Provider, str]:
    """The provider to use and its program's path: the one named, or else the first installed."""
    find = find or shutil.which
    if choice and choice != "auto":
        provider = PROVIDERS.get(choice)
        if provider is None:
            raise TunnelError(f"No tunnel called {choice!r}. Choose one of: {', '.join(PROVIDERS)}.")
        program = find(provider.program)
        if program is None:
            raise TunnelError(f"{provider.title} is not installed. Install it from {provider.install} and try again.")
        return provider, program
    for name in PREFERENCE:
        provider = PROVIDERS[name]
        program = find(provider.program)
        if program is not None:
            return provider, program
    listed = "\n".join(f"  {PROVIDERS[name].title}: {PROVIDERS[name].install}" for name in PREFERENCE)
    raise TunnelError(f"No tunnel program is installed. Install one of these, then try again:\n{listed}")


class Process(Protocol):
    stdout: IO[str] | None

    def poll(self) -> int | None: ...
    def terminate(self) -> None: ...
    def kill(self) -> None: ...
    def wait(self, timeout: float | None = None) -> int: ...


def _start(command: Sequence[str]) -> Process:
    """Starts the tunnel program apart from the person's terminal, so their Ctrl+C reaches video-chain alone, which
    then closes the tunnel itself; on Windows it is also tied to this process, so it can never outlive it."""
    windows = False
    flags = 0
    if sys.platform == "win32":  # the check the type checker understands
        windows, flags = True, subprocess.CREATE_NEW_PROCESS_GROUP
    process = subprocess.Popen(  # noqa: S603 - a fixed program and arguments, never a shell
        list(command),
        stdin=subprocess.DEVNULL,
        stdout=subprocess.PIPE,
        stderr=subprocess.STDOUT,
        text=True,
        encoding="utf-8",
        errors="replace",
        creationflags=flags,
        start_new_session=not windows,
    )
    if windows:
        _tie_to_this_process(process)
    return process


def close_on_hangup() -> None:
    """macOS and Linux: a closed terminal window (SIGHUP) stops video-chain the way Ctrl+C does, so the tunnel
    closes with it. The tunnel runs in its own session and never hears the hangup itself; Windows ties it with a
    job instead. Only the main thread can set this, and only it needs to."""
    hangup = getattr(signal, "SIGHUP", None)
    if hangup is not None and sys.platform != "win32":
        signal.signal(hangup, lambda *_: signal.raise_signal(signal.SIGINT))


_JOBS: list[int] = []  # job handles held open for as long as this process lives


def _tie_to_this_process(process: subprocess.Popen[str]) -> None:
    """Windows: put the tunnel in a job that the system ends when this process ends, however it ends (closed
    window, Task Manager, a crash). Without it a killed video-chain could leave its address open on the internet."""
    if sys.platform != "win32":  # also tells the type checker that windll exists below
        return
    import ctypes
    from ctypes import wintypes

    class BasicLimits(ctypes.Structure):
        _fields_ = [
            ("PerProcessUserTimeLimit", ctypes.c_int64),
            ("PerJobUserTimeLimit", ctypes.c_int64),
            ("LimitFlags", wintypes.DWORD),
            ("MinimumWorkingSetSize", ctypes.c_size_t),
            ("MaximumWorkingSetSize", ctypes.c_size_t),
            ("ActiveProcessLimit", wintypes.DWORD),
            ("Affinity", ctypes.c_size_t),
            ("PriorityClass", wintypes.DWORD),
            ("SchedulingClass", wintypes.DWORD),
        ]

    class Counters(ctypes.Structure):
        _fields_ = [(name, ctypes.c_uint64) for name in ("R", "W", "O", "RB", "WB", "OB")]

    class ExtendedLimits(ctypes.Structure):
        _fields_ = [
            ("BasicLimitInformation", BasicLimits),
            ("IoInfo", Counters),
            ("ProcessMemoryLimit", ctypes.c_size_t),
            ("JobMemoryLimit", ctypes.c_size_t),
            ("PeakProcessMemoryUsed", ctypes.c_size_t),
            ("PeakJobMemoryUsed", ctypes.c_size_t),
        ]

    kernel32 = ctypes.WinDLL("kernel32", use_last_error=True)
    kernel32.CreateJobObjectW.restype = wintypes.HANDLE
    kernel32.SetInformationJobObject.argtypes = [wintypes.HANDLE, ctypes.c_int, ctypes.c_void_p, wintypes.DWORD]
    kernel32.AssignProcessToJobObject.argtypes = [wintypes.HANDLE, wintypes.HANDLE]
    kernel32.CloseHandle.argtypes = [wintypes.HANDLE]
    job = kernel32.CreateJobObjectW(None, None)
    if not job:
        return  # best effort: closing video-chain normally still closes the tunnel
    limits = ExtendedLimits()
    limits.BasicLimitInformation.LimitFlags = 0x2000  # JOB_OBJECT_LIMIT_KILL_ON_JOB_CLOSE
    extended = 9  # JobObjectExtendedLimitInformation
    if kernel32.SetInformationJobObject(job, extended, ctypes.byref(limits), ctypes.sizeof(limits)):
        handle = int(process._handle)  # type: ignore[attr-defined,unused-ignore]  # Popen's own handle on Windows
        if kernel32.AssignProcessToJobObject(job, handle):
            _JOBS.append(job)  # never closed by hand: the system closes it, and ends the tunnel, when we end
            return
    kernel32.CloseHandle(job)


@dataclass
class Tunnel:
    """A running tunnel, as a context manager: `with Tunnel(...) as tunnel: tunnel.host`."""

    provider: Provider
    program: str
    port: int
    name: str | None = None
    wait: float = WAIT
    start: Callable[[Sequence[str]], Process] = _start
    on_step: Callable[[str], None] = lambda _line: None  # told about a line the person must act on
    on_end: Callable[[], None] = lambda: None  # told when a tunnel that gave its address stops by itself
    host: str = field(default="", init=False)
    _process: Process | None = field(default=None, init=False)
    _found: Event = field(default_factory=Event, init=False)
    _closing: Event = field(default_factory=Event, init=False)
    _ended: Event = field(default_factory=Event, init=False)
    _tail: deque[str] = field(default_factory=lambda: deque(maxlen=KEEP), init=False)

    def __enter__(self) -> Tunnel:
        command = self.provider.command(self.program, self.port, self.name)
        try:
            self._process = self.start(command)
        except OSError as err:
            raise TunnelError(f"{self.provider.title} did not start: {err.strerror or err}") from err
        Thread(target=self._read, name=f"tunnel-{self.provider.name}", daemon=True).start()
        if not self._wait_for_host():
            self.close()
            said = "\n".join(f"  {line}" for line in self._tail)
            why = f" It said:\n{said}" if said else ""
            raise TunnelError(f"{self.provider.title} did not give an address.{why}")
        return self

    def __exit__(
        self, kind: type[BaseException] | None, error: BaseException | None, trace: TracebackType | None
    ) -> None:
        self.close()

    @property
    def address(self) -> str:
        """What the person pastes into the agent: the public address of the MCP endpoint."""
        return f"https://{self.host}/mcp"

    @property
    def running(self) -> bool:
        return self._process is not None and self._process.poll() is None

    def close(self) -> None:
        self._closing.set()
        process, self._process = self._process, None
        if process is None or process.poll() is not None:
            return
        process.terminate()
        try:
            process.wait(timeout=5)
        except subprocess.TimeoutExpired:
            process.kill()
            process.wait(timeout=5)

    def _wait_for_host(self) -> bool:
        step = 0.1
        waited = 0.0
        while waited < self.wait:
            if self._found.wait(step):
                return True
            if self._ended.is_set():
                return self._found.is_set()
            waited += step
        return self._found.is_set()

    def _read(self) -> None:
        process = self._process
        stream = process.stdout if process is not None else None
        try:
            if stream is None:
                return
            for raw in stream:
                line = raw.rstrip()
                if not line:
                    continue
                self._tail.append(line)
                if not self._found.is_set() and not FAILED.search(line):
                    match = self.provider.address.search(line)
                    if match:
                        self.host = match.group(1).lower()
                        self._found.set()
                        continue
                if self.provider.steps is not None and self.provider.steps.search(line):
                    self.on_step(line)
        finally:
            self._ended.set()
            if self._found.is_set() and not self._closing.is_set():
                self.on_end()
