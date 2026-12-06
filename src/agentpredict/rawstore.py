"""Content-addressed store for raw source documents (the bronze layer).

Every document we fetch is kept verbatim, gzip-compressed, under its SHA-256:

    <raw_dir>/<sha[:2]>/<sha>.gz

Blobs are immutable and deduplicated, so re-fetching an unchanged page costs
no disk. Keeping the originals means parsers can be fixed and the whole
normalized database rebuilt offline without touching the source sites again.
"""

from __future__ import annotations

import gzip
import hashlib
import os
from pathlib import Path


class RawStore:
    def __init__(self, root: Path | str) -> None:
        self.root = Path(root)

    def _path(self, sha256: str) -> Path:
        return self.root / sha256[:2] / f"{sha256}.gz"

    def put(self, content: bytes) -> str:
        """Store ``content`` and return its SHA-256 hex digest (idempotent)."""
        sha = hashlib.sha256(content).hexdigest()
        path = self._path(sha)
        if path.exists():
            return sha
        path.parent.mkdir(parents=True, exist_ok=True)
        # Write-then-rename so a crash can never leave a truncated blob behind
        # under a valid content address.
        tmp = path.with_suffix(f".tmp{os.getpid()}")
        with gzip.open(tmp, "wb", compresslevel=6) as fh:
            fh.write(content)
        os.replace(tmp, path)
        return sha

    def get(self, sha256: str) -> bytes:
        with gzip.open(self._path(sha256), "rb") as fh:
            return fh.read()

    def has(self, sha256: str) -> bool:
        return self._path(sha256).exists()
