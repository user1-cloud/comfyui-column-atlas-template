from __future__ import annotations

from dataclasses import dataclass
from typing import Any


@dataclass
class EntityIssue:
    scope: str
    code: str
    retryable: bool = False
    author_uid: str | None = None
    article_id: str | None = None
    image_id: str | None = None
    model_key: str | None = None

    def to_dict(self) -> dict[str, Any]:
        data: dict[str, Any] = {"scope": self.scope, "code": self.code}
        if self.author_uid is not None:
            data["author_uid"] = self.author_uid
        if self.article_id is not None:
            data["article_id"] = self.article_id
        if self.image_id is not None:
            data["image_id"] = self.image_id
        if self.model_key is not None:
            data["model_key"] = self.model_key
        if self.scope == "image":
            data["retryable"] = bool(self.retryable)
        elif self.retryable:
            data["retryable"] = True
        return data


class EntityError(Exception):
    """Recoverable error scoped to one entity (uid/article/image/model)."""

    def __init__(
        self,
        code: str,
        *,
        scope: str,
        retryable: bool = True,
        author_uid: str | None = None,
        article_id: str | None = None,
        image_id: str | None = None,
        model_key: str | None = None,
    ) -> None:
        super().__init__(code)
        self.issue = EntityIssue(
            scope=scope,
            code=code,
            retryable=retryable,
            author_uid=author_uid,
            article_id=article_id,
            image_id=image_id,
            model_key=model_key,
        )


def issue_sort_key(issue: dict[str, Any]) -> tuple[str, ...]:
    return (
        str(issue.get("scope", "")),
        str(issue.get("author_uid", "")),
        str(issue.get("article_id", "")),
        str(issue.get("image_id", "")),
        str(issue.get("model_key", "")),
        str(issue.get("code", "")),
    )


def dedupe_sort_issues(issues: list[dict[str, Any]]) -> list[dict[str, Any]]:
    seen: set[tuple[tuple[str, Any], ...]] = set()
    unique: list[dict[str, Any]] = []
    for issue in issues:
        key = tuple(sorted(issue.items()))
        if key not in seen:
            seen.add(key)
            unique.append(issue)
    unique.sort(key=issue_sort_key)
    return unique
