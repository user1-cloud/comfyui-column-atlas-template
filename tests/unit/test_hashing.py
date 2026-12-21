from __future__ import annotations

import os
from pathlib import Path

from comfyui_column_atlas.models.hashing import HashCache, sha256_bytes, sha256_text


def test_hash_cache_reuses_unchanged_file(tmp_path: Path):
    f = tmp_path / "model.safetensors"
    f.write_bytes(b"hello-world")
    cache = HashCache(tmp_path / "hash_cache.json")
    first = cache.sha256_file(f)
    assert first == sha256_bytes(b"hello-world")
    st = f.stat()
    # Same size, same mtime -> cache entry is reused even if bytes were edited in place.
    f.write_bytes(b"hello-XXXXX")
    os.utime(f, ns=(st.st_atime_ns, st.st_mtime_ns))
    assert cache.sha256_file(f) == first
    # mtime changes -> recompute
    os.utime(f, ns=(st.st_atime_ns, st.st_mtime_ns + 1_000_000_000))
    assert cache.sha256_file(f) == sha256_bytes(b"hello-XXXXX")
    # size change -> recompute
    f.write_bytes(b"longer-content-here")
    assert cache.sha256_file(f) == sha256_bytes(b"longer-content-here")


def test_hash_cache_force_recompute(tmp_path: Path):
    f = tmp_path / "model.safetensors"
    f.write_bytes(b"aaa")
    cache = HashCache(tmp_path / "hash_cache.json")
    first = cache.sha256_file(f)
    st = f.stat()
    f.write_bytes(b"bbb")
    os.utime(f, ns=(st.st_atime_ns, st.st_mtime_ns))
    forced = cache.sha256_file(f, force=True)
    assert forced != first
    assert forced == sha256_bytes(b"bbb")


def test_hash_cache_persistence_and_move(tmp_path: Path):
    f = tmp_path / "a.bin"
    f.write_bytes(b"payload")
    cache_path = tmp_path / "cache.json"
    cache = HashCache(cache_path)
    digest = cache.sha256_file(f)
    cache.save()
    moved = tmp_path / "sub" / "renamed.bin"
    moved.parent.mkdir()
    f.rename(moved)
    cache2 = HashCache(cache_path)
    # Key is the absolute path in the private ignored cache; moved path is recomputed,
    # and no public data ever receives either path.
    assert cache2.sha256_file(moved) == digest
    assert (
        all(str(tmp_path) not in key for key in cache2.data) is False
    )  # private cache may contain paths
    assert sha256_text("abc") == sha256_bytes(b"abc")
