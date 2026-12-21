from __future__ import annotations

import json
import urllib.error
from pathlib import Path

from comfyui_column_atlas.site import changelog


def test_detect_github_repo_honors_env(tmp_path: Path):
    assert changelog.detect_github_repo(tmp_path, {"ATLAS_GITHUB_REPO": "a/b"}) == "a/b"
    assert changelog.detect_github_repo(tmp_path, {"ATLAS_GITHUB_REPO": "bad"}) is None


def test_normalize_commits_and_releases():
    commits = changelog._normalize_commits(
        [
            {
                "sha": "abc123",
                "html_url": "https://github.com/a/b/commit/abc123",
                "commit": {
                    "message": "first line\n\nbody",
                    "author": {"name": "Alice", "date": "2026-12-21T00:00:00Z"},
                },
            }
        ]
    )
    assert commits == [
        {
            "sha": "abc123",
            "message": "first line",
            "author": "Alice",
            "date": "2026-12-21T00:00:00Z",
            "url": "https://github.com/a/b/commit/abc123",
        }
    ]
    releases = changelog._normalize_releases(
        [
            {
                "tag_name": "v1.0.0",
                "name": "One",
                "published_at": "2026-01-01T00:00:00Z",
                "html_url": "u",
            }
        ]
    )
    assert releases[0]["tag"] == "v1.0.0"


def test_fetch_changelog_falls_back_to_cache_when_offline(tmp_path: Path, monkeypatch):
    cache = tmp_path / "github-changelog.json"
    cached = {
        "repo": "a/b",
        "repoUrl": "https://github.com/a/b",
        "commits": [{"sha": "x", "message": "cached", "author": "a", "date": "d", "url": "u"}],
        "releases": [],
        "unavailable": False,
    }
    cache.write_text(json.dumps(cached), encoding="utf-8")
    monkeypatch.setattr(changelog, "detect_github_repo", lambda *a, **k: "a/b")
    monkeypatch.setattr(
        changelog,
        "_get_json",
        lambda *a, **k: (_ for _ in ()).throw(urllib.error.URLError("offline")),
    )
    data = changelog.fetch_changelog(tmp_path, cache_path=cache)
    assert data["unavailable"] is False
    assert data["commits"][0]["message"] == "cached"
