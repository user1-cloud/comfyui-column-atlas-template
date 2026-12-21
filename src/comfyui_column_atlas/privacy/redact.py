from __future__ import annotations

import logging
import re
from collections.abc import Iterable, Mapping
from urllib.parse import parse_qsl, urlencode, urlsplit, urlunsplit

SENSITIVE_KEYS = (
    "token",
    "access_key",
    "access_token",
    "sign",
    "signature",
    "cookie",
    "sessdata",
    "auth",
    "ticket",
    "key",
)

_WIN_PATH_RE = re.compile(r"(?<![A-Za-z0-9])[A-Za-z]:\\[^\s\"'<>|]+")
_WIN_FWD_PATH_RE = re.compile(
    r"(?<![A-Za-z0-9])[A-Za-z]:/(?:Users|Documents|Program Files|Windows|Temp)/[^\s\"'<>]+",
    re.IGNORECASE,
)
_UNC_RE = re.compile(r"\\\\[A-Za-z0-9._-]+\\[^\s\"'<>]+")
_POSIX_HOME_RE = re.compile(r"(?<![\w:])/(?:Users|home|root)/[^/\s\"'<>]+(?:/[^\s\"'<>]*)?")
_FILE_URL_RE = re.compile(r"file://[^\s\"'<>]+", re.IGNORECASE)
_COOKIE_HEADER_RE = re.compile(r"(?i)\b(cookie|set-cookie)\s*[:=]\s*[^\r\n]+")
_COOKIE_PAIR_RE = re.compile(
    r"(?i)\b(SESSDATA|bili_jct|DedeUserID|DedeUserID__ckMd5|buvid3|sid)\s*=\s*[^;\s&\"']+"
)
_AUTH_HEADER_RE = re.compile(
    r"(?i)\b(authorization|access-token|x-bili-accesskeyid)\s*[:=]\s*[^\r\n]+"
)
_BEARER_RE = re.compile(r"(?i)\bBearer\s+[A-Za-z0-9._~+/=-]{8,}")
_SENSITIVE_QUERY_RE = re.compile(
    r"(?i)([?&](?:token|access_key|access_token|sign|cookie|sessdata|auth|ticket)=)[^&\s\"'<>]+"
)


def _redact_parsed_url(match: re.Match[str]) -> str:
    raw = match.group(0)
    try:
        parts = urlsplit(raw)
    except ValueError:
        return raw
    if not parts.scheme or not parts.netloc:
        return raw
    query_pairs = parse_qsl(parts.query, keep_blank_values=True)
    changed = False
    new_pairs: list[tuple[str, str]] = []
    for key, value in query_pairs:
        if any(k in key.lower() for k in SENSITIVE_KEYS):
            new_pairs.append((key, "***"))
            changed = True
        else:
            new_pairs.append((key, value))
    if not changed:
        return raw
    return urlunsplit(
        (parts.scheme, parts.netloc, parts.path, urlencode(new_pairs), parts.fragment)
    )


_URL_RE = re.compile(r"https?://[^\s\"'<>]+")


def redact_url(url: str) -> str:
    def repl(m: re.Match[str]) -> str:
        return _redact_parsed_url(m)

    redacted = _URL_RE.sub(repl, url)
    if redacted.startswith("/"):
        try:
            parts = urlsplit(redacted)
            pairs = [
                (k, "***" if any(s in k.lower() for s in SENSITIVE_KEYS) else v)
                for k, v in parse_qsl(parts.query, keep_blank_values=True)
            ]
            return urlunsplit(("", "", parts.path, urlencode(pairs), parts.fragment))
        except ValueError:
            return redacted
    return redacted


def redact_text(
    text: str,
    *,
    forbidden_strings: Iterable[str] = (),
    secrets: Iterable[str] = (),
) -> str:
    result = text
    for secret in secrets:
        if secret and len(secret) >= 4:
            result = result.replace(secret, "***")
    result = _URL_RE.sub(_redact_parsed_url, result)
    result = _SENSITIVE_QUERY_RE.sub(r"\1***", result)
    result = _COOKIE_HEADER_RE.sub(lambda m: f"{m.group(1)}: ***", result)
    result = _COOKIE_PAIR_RE.sub(lambda m: f"{m.group(1)}=***", result)
    result = _AUTH_HEADER_RE.sub(lambda m: f"{m.group(1)}: ***", result)
    result = _BEARER_RE.sub("Bearer ***", result)
    result = _FILE_URL_RE.sub("file://<redacted>", result)
    result = _WIN_PATH_RE.sub("<local-path>", result)
    result = _WIN_FWD_PATH_RE.sub("<local-path>", result)
    result = _UNC_RE.sub("<unc-path>", result)
    result = _POSIX_HOME_RE.sub("<home-path>", result)
    for value in forbidden_strings:
        if value:
            result = result.replace(value, "<redacted>")
    return result


def redact_obj(value: object, **kwargs: object) -> object:
    if isinstance(value, str):
        return redact_text(value, **kwargs)  # type: ignore[arg-type]
    if isinstance(value, dict):
        return {k: redact_obj(v, **kwargs) for k, v in value.items()}  # type: ignore[arg-type]
    if isinstance(value, (list, tuple)):
        return [redact_obj(v, **kwargs) for v in value]
    return value


class RedactingFilter(logging.Filter):
    def __init__(self, forbidden_strings: Iterable[str] = (), secrets: Iterable[str] = ()) -> None:
        super().__init__()
        self.forbidden = tuple(forbidden_strings)
        self.secrets = tuple(secrets)

    def filter(self, record: logging.LogRecord) -> bool:
        try:
            message = record.getMessage()
        except Exception:
            message = str(record.msg)
        record.msg = redact_text(message, forbidden_strings=self.forbidden, secrets=self.secrets)
        record.args = ()
        if record.exc_info:
            record.exc_text = redact_text(
                logging.Formatter().formatException(record.exc_info),
                forbidden_strings=self.forbidden,
                secrets=self.secrets,
            )
            record.exc_info = None
        return True


def configure_logging(
    log_file=None,
    *,
    level: int = logging.INFO,
    forbidden_strings: Iterable[str] = (),
    env: Mapping[str, str] | None = None,
) -> logging.Logger:
    secrets: list[str] = []
    if env:
        for key in ("BILIBILI_COOKIE", "CIVITAI_TOKEN"):
            if env.get(key):
                secrets.append(str(env[key]))
    logger = logging.getLogger("comfyui_column_atlas")
    logger.setLevel(level)
    logger.propagate = False
    for handler in list(logger.handlers):
        logger.removeHandler(handler)
        try:
            handler.close()
        except Exception:
            pass
    filt = RedactingFilter(forbidden_strings=forbidden_strings, secrets=secrets)
    stream = logging.StreamHandler()
    stream.setFormatter(logging.Formatter("%(levelname)s %(message)s"))
    stream.addFilter(filt)
    logger.addHandler(stream)
    if log_file is not None:
        from pathlib import Path

        path = Path(log_file)
        path.parent.mkdir(parents=True, exist_ok=True)
        file_handler = logging.FileHandler(path, encoding="utf-8")
        file_handler.setFormatter(logging.Formatter("%(asctime)s %(levelname)s %(message)s"))
        file_handler.addFilter(
            RedactingFilter(forbidden_strings=forbidden_strings, secrets=secrets)
        )
        logger.addHandler(file_handler)
    return logger
