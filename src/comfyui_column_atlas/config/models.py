from __future__ import annotations

import re
from typing import Any

from pydantic import BaseModel, ConfigDict, Field, field_validator, model_validator

from comfyui_column_atlas import SCHEMA_VERSION


class StrictModel(BaseModel):
    model_config = ConfigDict(extra="forbid", populate_by_name=True)


_UID_RE = re.compile(r"^[0-9]{1,24}$")


class BilibiliConfig(StrictModel):
    uids: list[str] = Field(default_factory=list)
    request_interval_ms: int = Field(default=1200, ge=0)
    max_retries: int = Field(default=3, ge=0, le=10)
    cookie_env: str = "BILIBILI_COOKIE"
    timeout_s: float = Field(default=20.0, gt=0)
    page_size: int = Field(default=30, ge=1, le=100)
    api_base: str = "https://api.bilibili.com"

    @field_validator("uids", mode="before")
    @classmethod
    def _normalize_uids(cls, value: Any) -> list[str]:
        if value is None:
            return []
        if isinstance(value, (str, int)):
            value = [value]
        result: list[str] = []
        for item in value:
            uid = str(item).strip()
            if not uid:
                continue
            if not _UID_RE.match(uid):
                raise ValueError(f"invalid Bilibili UID: {uid!r}")
            if uid not in result:
                result.append(uid)
        return result


class LocalSourceConfig(StrictModel):
    root: str = ""

    @field_validator("root", mode="before")
    @classmethod
    def _strip_root(cls, value: Any) -> str:
        return str(value or "").strip()


class SourcesConfig(StrictModel):
    bilibili: BilibiliConfig = Field(default_factory=BilibiliConfig)
    local: LocalSourceConfig = Field(default_factory=LocalSourceConfig)


class PathsConfig(StrictModel):
    output_dir: str = "./data"
    media_dir: str = "./public/media"
    state_dir: str = "./state"
    cache_dir: str = "./.cache"
    originals_dir: str = "./.originals"
    logs_dir: str = "./logs"


class ModelsConfig(StrictModel):
    comfyui_root: str | None = None
    lora_dirs: list[str] = Field(default_factory=list)
    civitai_base_url: str = ""
    civitai_token_env: str = "CIVITAI_TOKEN"
    civitai_negative_ttl_days: int = Field(default=7, ge=0)
    name_overrides: dict[str, str] = Field(default_factory=dict)

    @field_validator("comfyui_root", mode="before")
    @classmethod
    def _blank_root_is_none(cls, value: Any) -> str | None:
        if value is None:
            return None
        text = str(value).strip()
        return text or None

    @field_validator("lora_dirs", mode="before")
    @classmethod
    def _drop_blank_dirs(cls, value: Any) -> list[str]:
        if value is None:
            return []
        if isinstance(value, str):
            value = [value]
        return [str(v).strip() for v in value if str(v).strip()]

    @field_validator("civitai_base_url", mode="before")
    @classmethod
    def _strip_base(cls, value: Any) -> str:
        return str(value or "").strip().rstrip("/")


class MediaConfig(StrictModel):
    thumbnail_max_width: int = Field(default=360, ge=16, le=4096)
    preview_max_width: int = Field(default=1440, ge=64, le=8192)
    webp_quality: int = Field(default=82, ge=1, le=100)


class SiteConfig(StrictModel):
    default_locale: str = "zh-CN"
    locales: list[str] = Field(default_factory=lambda: ["zh-CN", "en"])
    base: str = "/"
    title: str = "ComfyUI Column Atlas"
    description: str = ""

    @field_validator("locales", mode="before")
    @classmethod
    def _unique_locales(cls, value: Any) -> list[str]:
        if not value:
            return ["zh-CN"]
        result: list[str] = []
        for item in value:
            loc = str(item).strip()
            if loc and loc not in result:
                result.append(loc)
        return result

    @field_validator("base", mode="before")
    @classmethod
    def _normalize_base(cls, value: Any) -> str:
        base = str(value or "/").strip()
        if not base.startswith("/"):
            base = "/" + base
        if not base.endswith("/"):
            base += "/"
        return base

    @model_validator(mode="after")
    def _default_locale_in_locales(self) -> SiteConfig:
        if self.default_locale not in self.locales:
            raise ValueError(f"default_locale {self.default_locale!r} must be contained in locales")
        return self


class PrivacyConfig(StrictModel):
    forbidden_strings: list[str] = Field(default_factory=list)

    @field_validator("forbidden_strings", mode="before")
    @classmethod
    def _drop_blank(cls, value: Any) -> list[str]:
        if not value:
            return []
        return [str(v) for v in value if str(v).strip()]


class UpdateConfig(StrictModel):
    strict_mode: bool = False
    civitai_query_enabled: bool = True


class AppConfig(StrictModel):
    schema_version: str = SCHEMA_VERSION
    sources: SourcesConfig = Field(default_factory=SourcesConfig)
    paths: PathsConfig = Field(default_factory=PathsConfig)
    models: ModelsConfig = Field(default_factory=ModelsConfig)
    media: MediaConfig = Field(default_factory=MediaConfig)
    site: SiteConfig = Field(default_factory=SiteConfig)
    privacy: PrivacyConfig = Field(default_factory=PrivacyConfig)
    update: UpdateConfig = Field(default_factory=UpdateConfig)

    @field_validator("schema_version")
    @classmethod
    def _major_version(cls, value: str) -> str:
        if not re.match(r"^\d+\.\d+\.\d+$", value):
            raise ValueError("schema_version must be semantic version x.y.z")
        if not value.startswith("1."):
            raise ValueError(f"unsupported schema_version: {value}")
        return value
