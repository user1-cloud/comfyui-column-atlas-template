"""Site database access: `data/` is the editable source of truth for the web layer.

Layout:
    data/authors.json                    author table
    data/articles/<uid>/<article_id>.json  one column record (metadata + images + parsed data)
    data/articles.index.json             derived by `atlas publish`
    data/models.index.json               derived by `atlas publish`
    data/search/<locale>.json            derived by `atlas publish`
    data/manifest.json                   derived by `atlas publish`

The web layer only reads these files. Parsing tools write final values into the
column records; when nothing is known the value is simply empty.
"""

from __future__ import annotations

from dataclasses import dataclass
from pathlib import Path

from comfyui_column_atlas.schema.v2 import ArticleDetail, Author, AuthorsFile
from comfyui_column_atlas.storage import stable_json, write_text_file


@dataclass
class ColumnStore:
    data_dir: Path

    # ------------------------------------------------------------------ paths
    @property
    def authors_path(self) -> Path:
        return self.data_dir / "authors.json"

    @property
    def articles_dir(self) -> Path:
        return self.data_dir / "articles"

    def column_path(self, uid: str, article_id: str) -> Path:
        return self.articles_dir / str(uid) / f"{article_id}.json"

    def column_exists(self, uid: str, article_id: str) -> bool:
        return self.column_path(uid, article_id).is_file()

    # ---------------------------------------------------------------- authors
    def load_authors(self) -> AuthorsFile:
        path = self.authors_path
        if not path.is_file():
            return AuthorsFile()
        import json

        try:
            raw = json.loads(path.read_text(encoding="utf-8"))
        except (OSError, ValueError):
            return AuthorsFile()
        if not isinstance(raw, dict):
            return AuthorsFile()
        try:
            return AuthorsFile.model_validate(raw)
        except Exception:
            return AuthorsFile()

    def save_authors(self, authors: AuthorsFile) -> None:
        ordered = sorted(authors.authors, key=lambda a: a.uid)
        payload = AuthorsFile(authors=ordered).model_dump(mode="json")
        write_text_file(self.authors_path, stable_json(payload))

    def upsert_author(
        self,
        uid: str,
        name: str = "",
        *,
        profile_url: str | None = None,
        avatar_url: str | None = None,
    ) -> Author:
        authors = self.load_authors()
        existing = next((a for a in authors.authors if a.uid == uid), None)
        if existing is None:
            existing = Author(
                uid=uid,
                name=name or f"UID {uid}",
                profile_url=profile_url or f"https://space.bilibili.com/{uid}",
                avatar_url=avatar_url,
            )
            authors.authors.append(existing)
        else:
            changed = False
            if name and existing.name != name:
                existing.name = name
                changed = True
            if profile_url and existing.profile_url != profile_url:
                existing.profile_url = profile_url
                changed = True
            if avatar_url and existing.avatar_url != avatar_url:
                existing.avatar_url = avatar_url
                changed = True
            if not changed:
                return existing
        self.save_authors(authors)
        return existing

    # ---------------------------------------------------------------- columns
    def load_column(self, uid: str, article_id: str) -> ArticleDetail | None:
        import json

        path = self.column_path(uid, article_id)
        if not path.is_file():
            return None
        try:
            raw = json.loads(path.read_text(encoding="utf-8"))
        except (OSError, ValueError):
            return None
        if isinstance(raw, dict) and isinstance(raw.get("images"), list):
            # Older records (schema <= 2.0.0) stored a separate thumbnail
            # derivative next to the preview. Drop it on read; `publish`
            # rewrites the record in the current schema.
            for image in raw["images"]:
                if not isinstance(image, dict):
                    continue
                derivatives = image.get("derivatives")
                if isinstance(derivatives, dict):
                    derivatives.pop("thumbnail", None)
        return ArticleDetail.model_validate(raw)

    def save_column(self, detail: ArticleDetail) -> None:
        payload = detail.model_dump(mode="json")
        write_text_file(
            self.column_path(detail.author_uid, detail.article_id), stable_json(payload)
        )

    def list_column_refs(self) -> list[tuple[str, str]]:
        refs: list[tuple[str, str]] = []
        if not self.articles_dir.exists():
            return refs
        for path in sorted(self.articles_dir.rglob("*.json")):
            if path.parent == self.articles_dir:
                continue
            refs.append((path.parent.name, path.stem))
        return refs

    def load_all_columns(self) -> list[ArticleDetail]:
        columns: list[ArticleDetail] = []
        for uid, article_id in self.list_column_refs():
            detail = self.load_column(uid, article_id)
            if detail is not None:
                columns.append(detail)
        return columns
