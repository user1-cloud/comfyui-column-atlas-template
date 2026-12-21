"""Build-time GitHub changelog loader (commits + releases) for the static site."""

from __future__ import annotations

import json
import os
import re
import subprocess
import urllib.error
import urllib.request
from collections.abc import Mapping
from pathlib import Path
from typing import Any

_GITHUB_REMOTE_RE = re.compile(r"github\.com[:/]+([^/]+)/([^/\s]+?)(?:\.git)?$")
_REPO_RE = re.compile(r"^[\w.-]+/[\w.-]+$")


def detect_github_repo(site_dir: Path, env: Mapping[str, str] | None = None) -> str | None:
    env = env if env is not None else os.environ
    env_repo = (env.get("ATLAS_GITHUB_REPO") or "").strip()
    if _REPO_RE.match(env_repo):
        return env_repo
    try:
        proc = subprocess.run(
            ["git", "-C", str(site_dir), "remote", "get-url", "origin"],
            capture_output=True,
            text=True,
            encoding="utf-8",
            errors="replace",
            timeout=10,
        )
    except (OSError, subprocess.SubprocessError):
        return None
    if proc.returncode != 0:
        return None
    match = _GITHUB_REMOTE_RE.search(proc.stdout.strip())
    if not match:
        return None
    return f"{match.group(1)}/{match.group(2)}"


def _read_cache(cache_path: Path) -> dict[str, Any] | None:
    if not cache_path.exists():
        return None
    try:
        data = json.loads(cache_path.read_text(encoding="utf-8"))
    except (OSError, ValueError):
        return None
    return data if isinstance(data, dict) else None


def _normalize_commits(raw: Any) -> list[dict[str, str]]:
    commits: list[dict[str, str]] = []
    if not isinstance(raw, list):
        return commits
    for entry in raw:
        if not isinstance(entry, dict):
            continue
        commit = entry.get("commit") if isinstance(entry.get("commit"), dict) else {}
        author = commit.get("author") if isinstance(commit.get("author"), dict) else {}
        gh_author = entry.get("author") if isinstance(entry.get("author"), dict) else {}
        sha = str(entry.get("sha") or "")
        message = str(commit.get("message") or "").splitlines()
        first_line = message[0].strip() if message else ""
        if sha and first_line:
            commits.append(
                {
                    "sha": sha,
                    "message": first_line,
                    "author": str(author.get("name") or gh_author.get("login") or ""),
                    "date": str(author.get("date") or ""),
                    "url": str(entry.get("html_url") or ""),
                }
            )
    return commits


def _normalize_releases(raw: Any) -> list[dict[str, Any]]:
    releases: list[dict[str, Any]] = []
    if not isinstance(raw, list):
        return releases
    for entry in raw:
        if not isinstance(entry, dict):
            continue
        tag = str(entry.get("tag_name") or "")
        if not tag:
            continue
        releases.append(
            {
                "tag": tag,
                "name": str(entry.get("name") or tag),
                "date": entry.get("published_at") or None,
                "url": str(entry.get("html_url") or ""),
            }
        )
    return releases


def _get_json(url: str, headers: Mapping[str, str], timeout_s: float) -> Any:
    request = urllib.request.Request(url, headers=dict(headers))
    with urllib.request.urlopen(request, timeout=timeout_s) as response:
        return json.loads(response.read().decode("utf-8"))


def fetch_changelog(
    site_dir: Path,
    *,
    cache_path: Path,
    env: Mapping[str, str] | None = None,
    timeout_s: float = 8.0,
) -> dict[str, Any]:
    """Fetch commits/releases from GitHub; never raises, falls back to cache/unavailable."""
    env_map = dict(os.environ if env is None else env)
    repo = detect_github_repo(site_dir, env_map)
    if not repo:
        return {"repo": None, "repoUrl": None, "commits": [], "releases": [], "unavailable": True}
    repo_url = f"https://github.com/{repo}"
    headers = {
        "Accept": "application/vnd.github+json",
        "User-Agent": "comfyui-column-atlas",
    }
    token = env_map.get("GITHUB_TOKEN") or env_map.get("GH_TOKEN") or ""
    if token:
        headers["Authorization"] = f"Bearer {token}"
    try:
        commits_raw = _get_json(
            f"https://api.github.com/repos/{repo}/commits?per_page=40", headers, timeout_s
        )
        try:
            releases_raw = _get_json(
                f"https://api.github.com/repos/{repo}/releases?per_page=10", headers, timeout_s
            )
        except (urllib.error.URLError, ValueError, OSError):
            releases_raw = []
        data = {
            "repo": repo,
            "repoUrl": repo_url,
            "commits": _normalize_commits(commits_raw),
            "releases": _normalize_releases(releases_raw),
            "unavailable": False,
        }
        try:
            cache_path.parent.mkdir(parents=True, exist_ok=True)
            cache_path.write_text(
                json.dumps(data, ensure_ascii=False, indent=2) + "\n", encoding="utf-8"
            )
        except OSError:
            pass
        return data
    except (urllib.error.URLError, ValueError, OSError):
        cached = _read_cache(cache_path)
        if cached and cached.get("repo") == repo and cached.get("commits"):
            return cached
        return {
            "repo": repo,
            "repoUrl": repo_url,
            "commits": [],
            "releases": [],
            "unavailable": True,
        }
