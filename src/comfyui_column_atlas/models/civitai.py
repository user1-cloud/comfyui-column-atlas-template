from __future__ import annotations

import time
from dataclasses import dataclass
from typing import Any

import httpx

CIVITAI_PROTOCOL_VERSION = "civitai-hash-v1"


@dataclass
class CivitaiInfo:
    model_name: str
    version_name: str
    model_url: str
    version_url: str
    base_model: str | None = None

    def to_dict(self) -> dict[str, Any]:
        return {
            "model_name": self.model_name,
            "version_name": self.version_name,
            "model_url": self.model_url,
            "version_url": self.version_url,
            "base_model": self.base_model,
        }


@dataclass
class CivitaiResult:
    status: str  # exact | derived | unmatched | query_failed | not_checked
    info: CivitaiInfo | None = None
    error_code: str | None = None
    retryable: bool = False

    @property
    def cacheable_negative(self) -> bool:
        return self.status == "unmatched"


class CivitaiClient:
    """Configurable CivitAI-compatible by-hash lookup adapter."""

    def __init__(
        self,
        base_url: str,
        *,
        token: str | None = None,
        timeout_s: float = 15.0,
        max_retries: int = 2,
        transport: httpx.BaseTransport | None = None,
        sleep: Any = time.sleep,
    ) -> None:
        self.base_url = base_url.rstrip("/")
        self.token = token
        self.timeout_s = timeout_s
        self.max_retries = max_retries
        self._sleep = sleep
        headers = {
            "Accept": "application/json",
            "User-Agent": "comfyui-column-atlas/1.0",
        }
        if token:
            headers["Authorization"] = f"Bearer {token}"
        self._client = httpx.Client(headers=headers, timeout=timeout_s, transport=transport)

    def close(self) -> None:
        self._client.close()

    def __enter__(self) -> CivitaiClient:
        return self

    def __exit__(self, *exc: object) -> None:
        self.close()

    def query_by_hash(self, sha256: str) -> CivitaiResult:
        if not self.base_url:
            return CivitaiResult(status="not_checked", error_code="CIVITAI_NOT_CONFIGURED")
        url = f"{self.base_url}/api/v1/model-versions/by-hash/{sha256.lower()}"
        last_error: CivitaiResult | None = None
        for attempt in range(self.max_retries + 1):
            try:
                response = self._client.get(url)
            except httpx.TimeoutException:
                last_error = CivitaiResult(
                    "query_failed", error_code="CIVITAI_TIMEOUT", retryable=True
                )
            except httpx.HTTPError:
                last_error = CivitaiResult(
                    "query_failed", error_code="CIVITAI_NETWORK_ERROR", retryable=True
                )
            else:
                if response.status_code == 200:
                    return self._parse(response, sha256)
                if response.status_code == 404:
                    return CivitaiResult(
                        "unmatched", error_code="CIVITAI_NOT_FOUND", retryable=False
                    )
                if response.status_code in (401, 403):
                    return CivitaiResult(
                        "query_failed", error_code="CIVITAI_UNAUTHORIZED", retryable=False
                    )
                retryable = response.status_code == 429 or response.status_code >= 500
                last_error = CivitaiResult(
                    "query_failed",
                    error_code="CIVITAI_HTTP_ERROR",
                    retryable=retryable,
                )
                if not retryable:
                    return last_error
            if attempt < self.max_retries:
                self._sleep(min(1.5**attempt, 4.0))
        return last_error or CivitaiResult(
            "query_failed", error_code="CIVITAI_NETWORK_ERROR", retryable=True
        )

    def _parse(self, response: httpx.Response, sha256: str) -> CivitaiResult:
        try:
            data = response.json()
        except ValueError:
            return CivitaiResult("query_failed", error_code="CIVITAI_BAD_JSON", retryable=True)
        if not isinstance(data, dict):
            return CivitaiResult("query_failed", error_code="CIVITAI_BAD_JSON", retryable=True)
        model = data.get("model") if isinstance(data.get("model"), dict) else {}
        model_id = data.get("modelId") or model.get("id")
        version_id = data.get("id")
        model_name = str(model.get("name") or data.get("modelName") or "").strip()
        version_name = str(data.get("name") or "").strip()
        if not model_name or not model_id or not version_id:
            return CivitaiResult("query_failed", error_code="CIVITAI_BAD_JSON", retryable=True)
        base_model = str(data.get("baseModel") or "").strip() or None
        match_status = "exact" if data.get("match") != "derived" else "derived"
        files = data.get("files")
        if isinstance(files, list) and files:
            hashes: list[str] = []
            for f in files:
                if isinstance(f, dict):
                    for h in f.get("hashes") or []:
                        if isinstance(h, dict) and isinstance(h.get("SHA256"), str):
                            hashes.append(h["SHA256"].lower())
                    raw_hashes = f.get("hashes")
                    if isinstance(raw_hashes, dict) and isinstance(raw_hashes.get("SHA256"), str):
                        hashes.append(raw_hashes["SHA256"].lower())
            if hashes:
                match_status = "exact" if sha256.lower() in hashes else "derived"
        info = CivitaiInfo(
            model_name=model_name,
            version_name=version_name,
            model_url=f"{self.base_url}/models/{model_id}",
            version_url=f"{self.base_url}/models/{model_id}?modelVersionId={version_id}",
            base_model=base_model,
        )
        return CivitaiResult(status=match_status, info=info)
