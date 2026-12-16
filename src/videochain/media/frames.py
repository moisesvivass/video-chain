"""A few still frames for the recipe writer to look at."""

from __future__ import annotations

from fractions import Fraction
from pathlib import Path

import av
from av.filter import Graph
from av.video.frame import VideoFrame

from .files import MediaError, opened

FRAME_WIDTH = 512
_TURN = {90: "cclock", 270: "clock"}  # degrees counterclockwise to the transpose filter's words


def frames(source: Path, duration_s: float, count: int, out_dir: Path, *, width: int = FRAME_WIDTH) -> list[Path]:
    """`count` JPEG frames `width` pixels wide, spread evenly over the video, avoiding the very first and last
    moments."""
    if not count:  # a writer that looks at no pictures: the file is not even opened
        return []
    out_dir.mkdir(parents=True, exist_ok=True)
    paths = []
    with opened(source) as (container, stream):
        for i in range(count):
            at = duration_s * (i + 1) / (count + 1)
            container.seek(int(at * av.time_base))  # the key frame before it
            frame = next((f for f in container.decode(stream) if f.time is None or f.time >= at), None)
            if frame is None:
                raise MediaError(f"{source.name}: no picture at {at:.1f} s")
            out = (out_dir / f"frame_{i:02d}.jpg").resolve()
            _save(frame, out, width)
            paths.append(out)
    return paths


def _upright(frame: VideoFrame) -> VideoFrame:
    """The picture as a player shows it: phones store vertical video on its side."""
    turn = _TURN.get(frame.rotation % 360)
    if turn is None:
        return frame
    graph = Graph()
    graph.link_nodes(
        graph.add_buffer(
            template=None, width=frame.width, height=frame.height, format=frame.format, time_base=frame.time_base
        ),
        graph.add("transpose", turn),
        graph.add("buffersink"),
    ).configure()
    graph.push(frame)
    turned = graph.pull()
    assert isinstance(turned, VideoFrame)
    return turned


def _save(frame: VideoFrame, out: Path, width: int) -> None:
    frame = _upright(frame)
    height = max(2, round(frame.height * width / frame.width / 2) * 2)
    picture = frame.reformat(width=width, height=height, format="yuvj420p")
    picture.pts = None
    with av.open(out, "w", format="mjpeg") as image:
        stream = image.add_stream("mjpeg", rate=Fraction(1))
        codec = stream.codec_context
        codec.width, codec.height, codec.pix_fmt = width, height, "yuvj420p"
        image.mux(stream.encode(picture))
        image.mux(stream.encode())
