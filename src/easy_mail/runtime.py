from __future__ import annotations

import hashlib
from pathlib import Path


def source_fingerprint() -> str:
    """Identify the installed Python sources without exposing local paths."""
    digest = hashlib.sha256()
    for path in sorted(Path(__file__).parent.glob("*.py")):
        digest.update(path.name.encode("utf-8"))
        digest.update(b"\0")
        digest.update(path.read_bytes())
        digest.update(b"\0")
    return digest.hexdigest()
