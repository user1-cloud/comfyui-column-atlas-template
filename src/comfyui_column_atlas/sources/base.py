from __future__ import annotations

from dataclasses import dataclass, field
from typing import Protocol, runtime_checkable


@dataclass
class SourceImage:
    url: str
    ordinal: int
    width: int | None = None
    height: int | None = None


@dataclass
class ColumnSummary:
    author_uid: str
    article_id: str
    title: str
    url: str
    published_at: str | None = None
    updated_at: str | None = None
    summary: str = ""
    cover_url: str | None = None
    fingerprint: str = ""
    author_name: str = ""
    extra: dict[str, object] = field(default_factory=dict)


@dataclass
class ListResult:
    uid: str
    items: list[ColumnSummary]
    from_cache: bool = False


@dataclass
class SourceColumn:
    author_uid: str
    author_name: str
    article_id: str
    title: str
    url: str
    published_at: str | None
    updated_at: str | None
    cover_url: str | None
    images: list[SourceImage]
    source_fingerprint: str
    summary: str = ""


class SourceError(Exception):
    def __init__(
        self,
        code: str,
        message: str = "",
        *,
        retryable: bool = True,
        http_status: int | None = None,
    ):
        super().__init__(message or code)
        self.code = code
        self.message = message
        self.retryable = retryable
        self.http_status = http_status


@runtime_checkable
class SourceAdapter(Protocol):
    version: str

    def list_columns(self, uid: str) -> ListResult: ...

    def fetch_column(
        self, uid: str, article_id: str, summary: ColumnSummary | None = None
    ) -> SourceColumn: ...

    def fetch_image(self, url: str) -> bytes: ...
