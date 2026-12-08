"""A few still frames for the recipe writer to look at."""

from __future__ import annotations

from pathlib import Path

from .ffmpeg import run, video_path

FRAME_WIDTH = 512


def frames(source: Path, duration_s: float, count: int, out_dir: Path) -> list[Path]:
    """`count` JPEG frames spread evenly over the video, avoiding the very first and last moments."""
    file = video_path(source)
    out_dir.mkdir(parents=True, exist_ok=True)
    paths = []
    for i in range(count):
        at = duration_s * (i + 1) / (count + 1)
        out = (out_dir / f"frame_{i:02d}.jpg").resolve()
        run(
            "ffmpeg",
            [
                "-y",
                "-ss",
                f"{at:.3f}",
                "-i",
                str(file),
                "-frames:v",
                "1",
                "-vf",
                f"scale={FRAME_WIDTH}:-2",
                "-q:v",
                "4",
                str(out),
            ],
        )
        paths.append(out)
    return paths
