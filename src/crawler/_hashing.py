"""Digests of files, read in chunks."""

from __future__ import annotations

import hashlib
import os

__all__ = ["HEAD_HASH_BYTES", "hash_file", "hash_file_head"]

HEAD_HASH_BYTES = 64 * 1024
_CHUNK_BYTES = 1024 * 1024


def hash_file(path: str | os.PathLike[str], chunk_size: int = _CHUNK_BYTES) -> str:
    """Return the BLAKE2b hex digest of a whole file, read in fixed-size chunks."""
    digest = hashlib.blake2b()
    buffer = bytearray(chunk_size)
    view = memoryview(buffer)
    with open(path, "rb", buffering=0) as handle:
        while bytes_read := handle.readinto(buffer):
            digest.update(view[:bytes_read])
    return digest.hexdigest()


def hash_file_head(
    path: str | os.PathLike[str], num_bytes: int = HEAD_HASH_BYTES
) -> str:
    """Return the BLAKE2b hex digest of the first `num_bytes` of a file."""
    with open(path, "rb") as handle:
        return hashlib.blake2b(handle.read(num_bytes)).hexdigest()
