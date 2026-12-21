from __future__ import annotations

import os
import re
from collections.abc import Iterable, Mapping
from dataclasses import dataclass, field
from pathlib import Path

from comfyui_column_atlas.media.sanitize import image_metadata_findings

TEXT_EXTENSIONS = {
    ".json",
    ".html",
    ".htm",
    ".js",
    ".mjs",
    ".cjs",
    ".css",
    ".map",
    ".md",
    ".markdown",
    ".yaml",
    ".yml",
    ".txt",
    ".log",
    ".xml",
    ".svg",
    ".webmanifest",
    ".toml",
}
IMAGE_EXTENSIONS = {".webp", ".png", ".jpg", ".jpeg"}
SKIP_DIR_NAMES = {
    ".git",
    ".cache",
    ".originals",
    "logs",
    "node_modules",
    "__pycache__",
    ".venv",
    "venv",
    ".astro",
    ".atlas-template",
    "playwright-report",
    "test-results",
    ".pytest_cache",
    ".mypy_cache",
    ".ruff_cache",
}
SKIP_FILE_NAMES = {"atlas.local.yaml", ".env"}
# Generic CI/container account names must not flag ordinary documentation words (GitHub runners use "runner").
GENERIC_ENV_USERNAMES = {
    "runner",
    "user",
    "users",
    "admin",
    "administrator",
    "root",
    "ubuntu",
    "github",
    "gha",
    "ci",
    "build",
    "builder",
    "dev",
    "developer",
    "test",
    "node",
    "docker",
    "jenkins",
    "vagrant",
    "ec2-user",
    "clouduser",
}

PATTERNS: list[tuple[str, re.Pattern[str]]] = [
    ("WINDOWS_PATH", re.compile(r"(?<![A-Za-z0-9])[A-Za-z]:\\[^\s\"'<>|]+")),
    (
        "WINDOWS_PATH",
        re.compile(
            r"(?<![A-Za-z0-9])[A-Za-z]:/(?:Users|Documents|Program Files|Windows|Temp)/[^\s\"'<>]+",
            re.IGNORECASE,
        ),
    ),
    ("UNC_PATH", re.compile(r"\\\\[A-Za-z0-9._-]+\\[^\s\"'<>]+")),
    ("FILE_URL", re.compile(r"file://[^\s\"'<>]+", re.IGNORECASE)),
    (
        "POSIX_HOME_PATH",
        re.compile(r"(?<![\w:])/(?:Users|home|root)/[^/\s\"'<>]+(?:/[^\s\"'<>]*)?"),
    ),
    # Require an "=" in the value so YAML dependency entries such as `cookie: 1.1.1` are not flagged.
    ("COOKIE_HEADER", re.compile(r"(?i)\b(?:cookie|set-cookie)\s*[:=]\s*(?=[^\r\n]*=)[^\r\n]{6,}")),
    (
        "COOKIE_PAIR",
        re.compile(
            r"(?i)\b(?:SESSDATA|bili_jct|DedeUserID|DedeUserID__ckMd5|buvid3|sid)\s*=\s*[^;\s&\"']{4,}"
        ),
    ),
    (
        "AUTH_HEADER",
        re.compile(r"(?i)\b(?:authorization|access-token|x-bili-accesskeyid)\s*[:=]\s*[^\r\n]{6,}"),
    ),
    ("BEARER_TOKEN", re.compile(r"(?i)\bBearer\s+[A-Za-z0-9._~+/=-]{8,}")),
    (
        "API_TOKEN",
        re.compile(
            r"(?i)\b(?:api[_-]?token|access[_-]?token|secret[_-]?key|x-api-key)\b\s*[:=]\s*[\"']?[A-Za-z0-9._-]{8,}"
        ),
    ),
    (
        "SENSITIVE_QUERY",
        re.compile(
            r"(?i)[?&](?:token|access_key|access_token|sign|cookie|sessdata|auth|ticket)=[^&\s\"'<>]{4,}"
        ),
    ),
]


@dataclass
class Finding:
    rule: str
    file: str
    line: int | None = None

    def as_dict(self) -> dict[str, object]:
        return {"rule": self.rule, "file": self.file, "line": self.line}


@dataclass
class ScanResult:
    findings: list[Finding] = field(default_factory=list)
    files_scanned: int = 0

    @property
    def ok(self) -> bool:
        return not self.findings

    def as_dict(self) -> dict[str, object]:
        return {
            "ok": self.ok,
            "files_scanned": self.files_scanned,
            "findings": [f.as_dict() for f in self.findings],
        }


def _env_sensitive_values(env: Mapping[str, str]) -> list[tuple[str, str]]:
    """Return (rule, value) pairs derived from the current machine environment."""
    pairs: list[tuple[str, str]] = []
    username = env.get("USERNAME") or env.get("USER") or ""
    if len(username) >= 3:
        pairs.append(("ENV_USERNAME", username))
    for key in ("HOME", "USERPROFILE"):
        home = env.get(key)
        if home and len(home) >= 4:
            pairs.append(("ENV_HOME_DIR", home.replace("\\", "/")))
            pairs.append(("ENV_HOME_DIR", home.replace("/", "\\")))
            base = Path(home).name
            if len(base) >= 3 and base.lower() != username.lower():
                pairs.append(("ENV_USERNAME", base))
    computer = env.get("COMPUTERNAME") or env.get("HOSTNAME") or ""
    if len(computer) >= 4:
        pairs.append(("ENV_HOSTNAME", computer))
    for key in ("BILIBILI_COOKIE", "CIVITAI_TOKEN"):
        value = env.get(key)
        if value and len(value) >= 6:
            pairs.append(("ENV_SECRET", value))
    return pairs


def scan_text(
    text: str,
    *,
    forbidden_strings: Iterable[str] = (),
    env: Mapping[str, str] | None = None,
) -> list[tuple[str, int | None]]:
    env_map = os.environ if env is None else env
    findings: list[tuple[str, int | None]] = []
    for index, line in enumerate(text.splitlines(), start=1):
        for rule, pattern in PATTERNS:
            if pattern.search(line):
                findings.append((rule, index))
    lowered = text.lower()
    for forbidden in forbidden_strings:
        if forbidden and forbidden.lower() in lowered:
            findings.append(("PRIVATE_STRING", None))
    for rule, value in _env_sensitive_values(env_map):
        if not value:
            continue
        if rule == "ENV_SECRET":
            if value in text:
                findings.append((rule, None))
            continue
        needle = value.replace("\\", "/").lower()
        haystack = text.replace("\\", "/").lower()
        if not needle:
            continue
        if rule == "ENV_USERNAME":
            if needle in GENERIC_ENV_USERNAMES:
                continue
            # Short names (e.g. three letters) otherwise match random fragments inside hashes or URLs.
            pattern = re.compile(
                r"(?<![a-z0-9])" + re.escape(needle) + r"(?![a-z0-9])", re.IGNORECASE
            )
            if pattern.search(haystack):
                findings.append((rule, None))
        elif needle in haystack:
            findings.append((rule, None))
    # de-duplicate while keeping deterministic order
    seen: set[tuple[str, int | None]] = set()
    unique: list[tuple[str, int | None]] = []
    for item in findings:
        if item not in seen:
            seen.add(item)
            unique.append(item)
    return unique


def scan_file(
    path: Path,
    *,
    display_path: str | None = None,
    forbidden_strings: Iterable[str] = (),
    env: Mapping[str, str] | None = None,
) -> list[Finding]:
    display = display_path or str(path)
    suffix = path.suffix.lower()
    if suffix in IMAGE_EXTENSIONS:
        return [
            Finding(rule=code, file=display) for code in sorted(set(image_metadata_findings(path)))
        ]
    if suffix not in TEXT_EXTENSIONS:
        return []
    try:
        text = path.read_text(encoding="utf-8")
    except UnicodeDecodeError:
        try:
            text = path.read_text(encoding="utf-8", errors="ignore")
        except OSError:
            return []
    except OSError:
        return []
    return [
        Finding(rule=rule, file=display, line=line)
        for rule, line in scan_text(text, forbidden_strings=forbidden_strings, env=env)
    ]


def scan_tree(
    root: Path,
    *,
    forbidden_strings: Iterable[str] = (),
    env: Mapping[str, str] | None = None,
    extra_paths: Iterable[Path] = (),
    exclude_dirs: Iterable[str] = (),
) -> ScanResult:
    root = root.resolve()
    result = ScanResult()
    skipped_dirs = SKIP_DIR_NAMES | set(exclude_dirs)

    def consider(path: Path) -> None:
        if not path.is_file():
            return
        if path.name in SKIP_FILE_NAMES or path.name.startswith(".env."):
            return
        result.files_scanned += 1
        rel = (
            str(path.relative_to(root)).replace("\\", "/")
            if path.is_relative_to(root)
            else str(path)
        )
        result.findings.extend(
            scan_file(path, display_path=rel, forbidden_strings=forbidden_strings, env=env)
        )

    for dirpath, dirnames, filenames in os.walk(root):
        dirnames[:] = sorted(d for d in dirnames if d not in skipped_dirs)
        for filename in sorted(filenames):
            consider(Path(dirpath) / filename)

    for extra in extra_paths:
        extra = extra.resolve()
        if not extra.exists():
            continue
        if extra.is_file():
            consider(extra)
            continue
        for dirpath, dirnames, filenames in os.walk(extra):
            dirnames[:] = sorted(d for d in dirnames if d not in skipped_dirs)
            for filename in sorted(filenames):
                consider(Path(dirpath) / filename)

    result.findings.sort(key=lambda f: (f.file, f.line if f.line is not None else 0, f.rule))
    return result
