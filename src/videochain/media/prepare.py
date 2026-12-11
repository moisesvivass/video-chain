"""The file each platform receives. The source is never modified."""

from __future__ import annotations

from pathlib import Path

import av

from ..domain.models import Sound
from .files import opened, video_path


def prepare(source: Path, sound: Sound, work_dir: Path, stem: str) -> Path:
    """The source itself when nothing changes; a muted copy (video stream copied, not re-encoded) otherwise."""
    file = video_path(source)
    if sound is Sound.KEEP:
        return file
    work_dir.mkdir(parents=True, exist_ok=True)
    out = (work_dir / f"{stem}.muted{file.suffix.lower()}").resolve()
    with opened(file) as (container, stream), av.open(out, "w") as muted:
        copy = muted.add_stream_from_template(stream)
        for packet in container.demux(stream):
            if packet.dts is not None:  # the empty packet that ends the stream
                packet.stream = copy
                muted.mux(packet)
    return out
