import json
import os
from pathlib import Path
from uuid import uuid4

from src.config import ARCHIVE_DIR
from src.encoding import canonical, checksum


class ArchiveError(Exception):
    """The archive store is unavailable or a copy failed verification."""


class ArchiveStore:
    """File-backed archive for retired input batches.

    Each batch is kept as one JSON document named by its original ID. Writes
    go through a temporary file plus atomic rename, so a retry replaces the
    single copy instead of adding another one.
    """

    def __init__(self, root: str):
        self.root = Path(root)

    def _target(self, batch_id: str) -> Path:
        return self.root / f"{batch_id}.json"

    def put(self, document: dict) -> None:
        try:
            if self.get(document["id"]) == document:
                return  # identical copy already archived; a retry adds nothing
        except ArchiveError:
            pass  # missing or corrupt copy is rewritten below
        try:
            self.root.mkdir(parents=True, exist_ok=True)
            temp = self.root / f".{document['id']}.{uuid4().hex}.tmp"
            with open(temp, "wb") as handle:
                handle.write(canonical(document).encode("utf-8"))
                handle.write(b"\n")
                handle.flush()
                os.fsync(handle.fileno())
            os.replace(temp, self._target(document["id"]))
        except OSError as error:
            raise ArchiveError(f"Could not write archive copy for {document['id']}") from error
        self.get(document["id"])  # read back so a half-written copy fails here

    def get(self, batch_id: str) -> dict:
        try:
            raw = self._target(batch_id).read_text(encoding="utf-8")
        except OSError as error:
            raise ArchiveError(f"Archive copy for {batch_id} is unavailable") from error
        try:
            document = json.loads(raw)
        except ValueError as error:
            raise ArchiveError(f"Archive copy for {batch_id} is corrupt") from error
        if document.get("id") != batch_id or checksum(document.get("payload")) != document.get("checksum"):
            raise ArchiveError(f"Archive copy for {batch_id} failed verification")
        return document


store = ArchiveStore(ARCHIVE_DIR)
