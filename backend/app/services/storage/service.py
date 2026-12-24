from __future__ import annotations

import logging
from pathlib import Path
from typing import Protocol
from urllib.parse import quote

import httpx

from app.config.settings import get_settings
from app.core.exceptions import ExternalServiceError
from app.core.security import sanitize_filename

logger = logging.getLogger(__name__)


class StorageBackend(Protocol):
    mode: str

    def upload_bytes(self, object_path: str, data: bytes, content_type: str) -> str: ...
    def download_bytes(self, object_path: str) -> bytes: ...
    def delete_object(self, object_path: str) -> None: ...
    def create_signed_url(self, object_path: str, expires_in: int = 300) -> str: ...


class SupabaseStorageBackend:
    """Private bucket storage using Supabase Storage REST API (no extra SDK bloat)."""

    mode = "supabase"

    def __init__(self, url: str, service_role_key: str, bucket: str) -> None:
        self.base_url = url.rstrip("/")
        self.key = service_role_key
        self.bucket = bucket

    def _headers(self, content_type: str | None = None) -> dict[str, str]:
        headers = {
            "Authorization": f"Bearer {self.key}",
            "apikey": self.key,
        }
        if content_type:
            headers["Content-Type"] = content_type
        return headers

    def upload_bytes(self, object_path: str, data: bytes, content_type: str) -> str:
        encoded = quote(object_path.lstrip("/"), safe="/")
        endpoint = f"{self.base_url}/storage/v1/object/{self.bucket}/{encoded}"
        try:
            with httpx.Client(timeout=30.0) as client:
                r = client.post(
                    endpoint,
                    content=data,
                    headers={**self._headers(content_type), "x-upsert": "true"},
                )
            if r.status_code not in (200, 201):
                logger.error("Supabase upload failed: status=%s", r.status_code)
                raise ExternalServiceError("Failed to upload document to private storage.")
            return object_path.lstrip("/")
        except httpx.HTTPError as exc:
            raise ExternalServiceError(f"Storage upload network error: {type(exc).__name__}") from exc

    def download_bytes(self, object_path: str) -> bytes:
        encoded = quote(object_path.lstrip("/"), safe="/")
        endpoint = f"{self.base_url}/storage/v1/object/authenticated/{self.bucket}/{encoded}"
        try:
            with httpx.Client(timeout=30.0) as client:
                r = client.get(endpoint, headers=self._headers())
            if r.status_code != 200:
                raise ExternalServiceError("Failed to retrieve document from private storage.", status_code=404)
            return r.content
        except httpx.HTTPError as exc:
            raise ExternalServiceError(f"Storage download network error: {type(exc).__name__}") from exc

    def delete_object(self, object_path: str) -> None:
        encoded = quote(object_path.lstrip("/"), safe="/")
        endpoint = f"{self.base_url}/storage/v1/object/{self.bucket}/{encoded}"
        try:
            with httpx.Client(timeout=15.0) as client:
                client.delete(endpoint, headers=self._headers())
        except httpx.HTTPError as exc:
            logger.warning("Supabase delete warning: %s", type(exc).__name__)

    def create_signed_url(self, object_path: str, expires_in: int = 300) -> str:
        encoded = quote(object_path.lstrip("/"), safe="/")
        endpoint = f"{self.base_url}/storage/v1/object/sign/{self.bucket}/{encoded}"
        try:
            with httpx.Client(timeout=15.0) as client:
                r = client.post(
                    endpoint,
                    json={"expiresIn": expires_in},
                    headers=self._headers("application/json"),
                )
            if r.status_code != 200:
                raise ExternalServiceError("Unable to create signed document URL.")
            signed = r.json().get("signedURL", "")
            if signed.startswith("http"):
                return signed
            return f"{self.base_url}/storage/v1{signed}"
        except httpx.HTTPError as exc:
            raise ExternalServiceError(f"Signed URL error: {type(exc).__name__}") from exc


class LocalDevStorageBackend:
    """
    Strictly for local development and automated tests when Supabase credentials
    are absent. Never permitted in production.
    """

    mode = "local-dev"

    def __init__(self, root_dir: Path) -> None:
        self.root_dir = root_dir.resolve()
        self.root_dir.mkdir(parents=True, exist_ok=True)

    def _safe_resolve(self, object_path: str) -> Path:
        candidate = (self.root_dir / object_path.lstrip("/")).resolve()
        if not str(candidate).startswith(str(self.root_dir)):
            raise ValueError("Invalid storage object path.")
        return candidate

    def upload_bytes(self, object_path: str, data: bytes, content_type: str) -> str:
        target = self._safe_resolve(object_path)
        target.parent.mkdir(parents=True, exist_ok=True)
        target.write_bytes(data)
        return object_path.lstrip("/")

    def download_bytes(self, object_path: str) -> bytes:
        target = self._safe_resolve(object_path)
        if not target.exists():
            raise ExternalServiceError("Stored document not found.", status_code=404)
        return target.read_bytes()

    def delete_object(self, object_path: str) -> None:
        target = self._safe_resolve(object_path)
        if target.exists():
            target.unlink()

    def create_signed_url(self, object_path: str, expires_in: int = 300) -> str:
        return f"/api/v1/contracts/local-file?path={quote(object_path.lstrip('/'), safe='')}"


class StorageService:
    def __init__(self, backend: StorageBackend) -> None:
        self.backend = backend

    @property
    def mode(self) -> str:
        return self.backend.mode

    def build_object_path(self, org_id: str, contract_id: str, filename: str) -> str:
        safe = sanitize_filename(filename)
        return f"{org_id}/{contract_id}/{safe}"

    def upload_document(self, org_id: str, contract_id: str, filename: str, data: bytes, content_type: str) -> str:
        path = self.build_object_path(org_id, contract_id, filename)
        return self.backend.upload_bytes(path, data, content_type)

    def download_document(self, object_path: str) -> bytes:
        return self.backend.download_bytes(object_path)

    def delete_document(self, object_path: str) -> None:
        self.backend.delete_object(object_path)

    def create_signed_url(self, object_path: str, expires_in: int | None = None) -> str:
        ttl = expires_in or get_settings().signed_url_ttl_seconds
        return self.backend.create_signed_url(object_path, ttl)


def get_storage_service() -> StorageService:
    settings = get_settings()
    if settings.supabase_url and settings.supabase_service_role_key:
        return StorageService(
            SupabaseStorageBackend(
                url=settings.supabase_url,
                service_role_key=settings.supabase_service_role_key,
                bucket=settings.supabase_storage_bucket,
            )
        )
    if settings.app_env == "production":
        raise ExternalServiceError(
            "Production document storage is not configured. "
            "Set SUPABASE_URL and SUPABASE_SERVICE_ROLE_KEY.",
            status_code=503,
            code="storage_unconfigured",
        )
    dev_dir = Path(settings.temp_upload_dir) if settings.temp_upload_dir else Path(".local_storage")
    return StorageService(LocalDevStorageBackend(dev_dir))
