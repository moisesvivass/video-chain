# 0002: Masters first, platform downloads as a fallback

**Context.** Old videos can be pulled from a platform's API (Instagram gives a `media_url`), but the file
is often 720p, and videos with licensed music come back without a URL at all.

**Decision.** The main source is the person's own folder of masters (`masters_dir`). Old posts are matched
to masters by duration. Downloading from a platform is a shortcut for videos with no master, and it is
labeled as lower quality.

**Cost.** The person has to keep their exported files. Matching by duration can be ambiguous when two
videos have the same length; the person picks.
