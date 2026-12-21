#!/usr/bin/env python3
"""Check GitHub Actions workflows in the template repo and site skeleton.

This is intentionally dependency-light (PyYAML only) so it can run in CI
without network access. It verifies that workflows have clear triggers, that
third-party actions are pinned to versions or SHAs, that PR validation never
touches secrets, and that only the static site artifact is uploaded for Pages.
"""

from __future__ import annotations

import argparse
import json
import re
import sys
from pathlib import Path
from typing import Any

import yaml

REPO_ROOT = Path(__file__).resolve().parents[1]
ALLOWED_TRIGGERS = {"push", "pull_request", "workflow_dispatch", "schedule", "workflow_call"}
PINNED_REF_RE = re.compile(r"^@(?:v?\d[\w.\-]*|v\d+|[0-9a-f]{40})$")
DANGEROUS_ACTIONS = {"pull_request_target", "workflow_run"}


def _load_version() -> str:
    init = (REPO_ROOT / "src" / "comfyui_column_atlas" / "__init__.py").read_text(encoding="utf-8")
    match = re.search(r'__version__\s*=\s*"([^"]+)"', init)
    if not match:
        raise SystemExit("cannot locate __version__")
    return match.group(1)


def _iter_uses(node: Any) -> list[str]:
    found: list[str] = []
    if isinstance(node, dict):
        for key, value in node.items():
            if key == "uses" and isinstance(value, str):
                found.append(value)
            else:
                found.extend(_iter_uses(value))
    elif isinstance(node, list):
        for item in node:
            found.extend(_iter_uses(item))
    return found


def _triggers(data: dict[str, Any]) -> set[str]:
    # PyYAML parses the bare key `on` as boolean True.
    raw = data.get("on", data.get(True))
    if isinstance(raw, str):
        return {raw}
    if isinstance(raw, list):
        return {str(item) for item in raw}
    if isinstance(raw, dict):
        return {str(key) for key in raw}
    return set()


def check_workflow(path: Path, rel: str) -> list[str]:
    problems: list[str] = []
    try:
        data = yaml.safe_load(path.read_text(encoding="utf-8"))
    except Exception as exc:  # noqa: BLE001
        return [f"{rel}: invalid YAML: {exc}"]
    if not isinstance(data, dict):
        return [f"{rel}: workflow must be a mapping"]
    triggers = _triggers(data)
    if not triggers:
        problems.append(f"{rel}: missing `on` triggers")
    unknown = triggers - ALLOWED_TRIGGERS
    if unknown:
        problems.append(f"{rel}: unsupported triggers: {sorted(unknown)}")
    if triggers & DANGEROUS_ACTIONS:
        problems.append(f"{rel}: dangerous trigger in {sorted(triggers & DANGEROUS_ACTIONS)}")
    if "permissions" not in data:
        problems.append(f"{rel}: top-level permissions must be explicit")
    jobs = data.get("jobs")
    if not isinstance(jobs, dict) or not jobs:
        problems.append(f"{rel}: no jobs defined")
        return problems
    for job_name, job in jobs.items():
        if not isinstance(job, dict):
            problems.append(f"{rel}: job {job_name} must be a mapping")
            continue
        if "uses" in job:
            uses = job["uses"]
            if not isinstance(uses, str) or not uses.startswith("./"):
                problems.append(f"{rel}: reusable workflow in {job_name} must be local")
            continue
        if "runs-on" not in job:
            problems.append(f"{rel}: job {job_name} missing runs-on")
        steps = job.get("steps")
        if not isinstance(steps, list) or not steps:
            problems.append(f"{rel}: job {job_name} has no steps")
    for uses in _iter_uses(data):
        if uses.startswith("./") or uses.startswith("docker://"):
            continue
        if "@" not in uses:
            problems.append(f"{rel}: action {uses} is not pinned")
            continue
        ref = "@" + uses.split("@", 1)[1]
        if not PINNED_REF_RE.match(ref):
            problems.append(f"{rel}: action {uses} must be pinned to a version tag or full SHA")
    text = path.read_text(encoding="utf-8")
    if "secrets." in text and "pull_request" in triggers:
        problems.append(f"{rel}: pull_request workflow must not reference secrets")
    return problems


def check_tag(tag: str) -> list[str]:
    version = _load_version()
    expected = f"v{version}"
    if tag != expected:
        return [f"release tag {tag!r} does not match package version {expected!r}"]
    return []


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--tag", help="Release tag to verify against package version.")
    parser.add_argument("--root", type=Path, default=REPO_ROOT)
    args = parser.parse_args()

    problems: list[str] = []
    root: Path = args.root.resolve()
    workflow_dirs = [
        root / ".github" / "workflows",
        root / "site-skeleton" / ".github" / "workflows",
    ]
    checked: list[str] = []
    for directory in workflow_dirs:
        if not directory.exists():
            problems.append(f"missing workflow directory: {directory.relative_to(root)}")
            continue
        for path in sorted(directory.glob("*.yml")) + sorted(directory.glob("*.yaml")):
            rel = path.relative_to(root).as_posix()
            checked.append(rel)
            problems.extend(check_workflow(path, rel))

    # Site deploy workflow must keep Pages scoped to the deploy job and upload only dist/.
    deploy_path = root / "site-skeleton" / ".github" / "workflows" / "deploy-pages.yml"
    if deploy_path.exists():
        text = deploy_path.read_text(encoding="utf-8")
        if "environment:" not in text or "github-pages" not in text:
            problems.append("deploy-pages.yml: missing github-pages environment")
        if "concurrency:" not in text:
            problems.append("deploy-pages.yml: missing concurrency lock")
        if not re.search(
            r"upload-pages-artifact@[\w.\-]+\s*\n\s*with:\s*\n\s*path:\s*dist\s*$", text, re.M
        ):
            problems.append("deploy-pages.yml: upload-pages-artifact must upload only dist")
        if re.search(r"secrets\.", text):
            problems.append("deploy-pages.yml: deploy workflow must not use secrets")

    # PR validation workflow must not reference secrets.
    validate_path = root / "site-skeleton" / ".github" / "workflows" / "validate.yml"
    if validate_path.exists() and "secrets." in validate_path.read_text(encoding="utf-8"):
        problems.append("validate.yml: PR validation must not reference secrets")

    if args.tag:
        problems.extend(check_tag(args.tag))

    print(
        json.dumps(
            {
                "ok": not problems,
                "checked": checked,
                "problems": problems,
            },
            ensure_ascii=False,
            indent=2,
        )
    )
    return 0 if not problems else 1


if __name__ == "__main__":
    sys.exit(main())
