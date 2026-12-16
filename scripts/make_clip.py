"""Make a short vertical test clip, for trying video-chain with no video at hand:
`uv run python scripts/make_clip.py test.mp4`. The tests make theirs with it too."""

from __future__ import annotations

import sys
from pathlib import Path

import av


def make_clip(path: Path, seconds: float = 8.0, audio: bool = True, size: str = "1080x1920") -> Path:
    """ffmpeg's own moving test picture, with a tone."""
    with av.open(path, "w") as out:
        video = out.add_stream("libx264", rate=30)
        codec = video.codec_context
        codec.width, codec.height = map(int, size.split("x"))
        codec.pix_fmt = "yuv420p"
        sources = [(f"testsrc=size={size}:rate=30:d={seconds}", video)]
        if audio:
            sources.append((f"sine=frequency=440:duration={seconds}", out.add_stream("aac", rate=44100)))
        for source, stream in sources:
            with av.open(source, format="lavfi") as made:
                for frame in made.decode(made.streams[0]):
                    out.mux(stream.encode(frame))
            out.mux(stream.encode())
    return path


if __name__ == "__main__":
    print(make_clip(Path(sys.argv[1] if len(sys.argv) > 1 else "test.mp4")))
