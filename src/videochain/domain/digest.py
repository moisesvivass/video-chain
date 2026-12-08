"""The approval digest: a fingerprint of exactly what a person approved for one target."""

from __future__ import annotations

import hashlib
import json

from .models import PublishRequest

DIGEST_VERSION = 1


def approval_digest(request: PublishRequest) -> str:
    """Change the prepared file, the text, the account, the visibility, the schedule or the sound decision,
    and the digest changes. The gate refuses a request whose digest is not the approved one."""
    body = {
        "v": DIGEST_VERSION,
        "platform": request.platform,
        "account_id": request.account_id,
        "file_sha256": request.file_sha256,
        "draft_version": request.draft.version,
        "title": request.draft.title,
        "text": request.draft.text,
        "tags": list(request.draft.tags),
        "visibility": request.visibility.value,
        "sound": request.sound.value,
        "publish_at": request.publish_at.isoformat() if request.publish_at else None,
        "options": dict(sorted(request.options.items())),
    }
    canonical = json.dumps(body, sort_keys=True, separators=(",", ":"), ensure_ascii=False)
    return hashlib.sha256(canonical.encode("utf-8")).hexdigest()
