"""Modular object storage adapter supporting local persistent volume, GCS, and S3/R2."""

from __future__ import annotations

import hashlib
import hmac
import logging
import mimetypes
import threading
from datetime import datetime, timezone
from pathlib import Path
from typing import Optional
from urllib.parse import quote, urlparse

import httpx

from app.config import get_settings

logger = logging.getLogger("reelfactory.storage")

_GCS_CLIENT_LOCK = threading.Lock()
_GCS_CLIENT = None


def _sign(key: bytes, msg: str) -> bytes:
    return hmac.new(key, msg.encode("utf-8"), hashlib.sha256).digest()


def _signing_key(secret_key: str, date_stamp: str, region: str, service: str) -> bytes:
    k_date = _sign(("AWS4" + secret_key).encode("utf-8"), date_stamp)
    k_region = _sign(k_date, region)
    k_service = _sign(k_region, service)
    return _sign(k_service, "aws4_request")


def _infer_content_type(path: Path) -> str:
    ext = path.suffix.lower()
    if ext == ".mp4":
        return "video/mp4"
    if ext == ".mp3":
        return "audio/mpeg"
    if ext == ".png":
        return "image/png"
    if ext in {".jpg", ".jpeg"}:
        return "image/jpeg"
    if ext == ".webp":
        return "image/webp"
    if ext in {".srt", ".ass"}:
        return "text/plain; charset=utf-8"
    guessed, _ = mimetypes.guess_type(str(path))
    return guessed or "application/octet-stream"


def _get_gcs_client():
    global _GCS_CLIENT
    with _GCS_CLIENT_LOCK:
        if _GCS_CLIENT is None:
            from google.cloud import storage  # type: ignore

            s = get_settings()
            _GCS_CLIENT = storage.Client(project=s.gcp_project_id or None)
        return _GCS_CLIENT


class StorageManager:
    """Persists rendered videos/clips locally and replicates/hydrates via GCS or S3/R2."""

    def is_gcs_configured(self) -> bool:
        return bool(get_settings().gcs_bucket.strip())

    def is_s3_configured(self) -> bool:
        s = get_settings()
        return bool(s.s3_endpoint_url and s.s3_bucket and s.s3_access_key_id and s.s3_secret_access_key)

    def is_remote_configured(self) -> bool:
        return self.is_gcs_configured() or self.is_s3_configured()

    def backend_name(self) -> str:
        if self.is_gcs_configured():
            return "gcs"
        if self.is_s3_configured():
            return "s3_compatible"
        return "local_persistent"

    def object_key_for_path(self, file_path: str | Path) -> Optional[str]:
        """Extract normalized object key relative to storage root (cross-OS compatible)."""
        raw = str(file_path).strip()
        if not raw:
            return None
        settings = get_settings()
        storage_root = settings.storage_dir.resolve()
        try:
            rel = Path(raw).resolve().relative_to(storage_root)
            return rel.as_posix().lstrip("/")
        except Exception:
            pass
        norm = raw.replace("\\", "/")
        if "/storage/" in norm:
            tail = norm.split("/storage/", 1)[1].lstrip("/")
            if tail and ".." not in Path(tail).parts:
                return tail
        if not Path(raw).is_absolute() and not (len(raw) >= 2 and raw[1] == ":"):
            cleaned = norm.lstrip("/")
            if cleaned and ".." not in Path(cleaned).parts:
                return cleaned
        return None

    def resolve_storage_path(self, file_path: str | Path | None) -> Optional[Path]:
        """Resolve an existing file path or remap a remote/migrated storage key onto STORAGE_DIR."""
        if not file_path:
            return None
        storage_root = get_settings().storage_dir.resolve()
        p = Path(file_path)
        try:
            resolved = p.resolve()
            if resolved.is_relative_to(storage_root):
                return resolved
        except Exception:
            pass
        key = self.object_key_for_path(file_path)
        if key:
            candidate = (storage_root / key).resolve()
            if candidate.is_relative_to(storage_root):
                return candidate
        return p if p.exists() else None

    def _s3_build_request(
        self,
        method: str,
        object_key: str,
        payload_hash: str,
        content_type: Optional[str] = None,
    ) -> tuple[str, dict[str, str], str]:
        s = get_settings()
        endpoint = s.s3_endpoint_url.rstrip("/")
        parsed = urlparse(endpoint)
        host = parsed.netloc
        clean_key = object_key.lstrip("/")
        base_path = parsed.path.rstrip("/")
        canonical_uri = f"{base_path}/{quote(s.s3_bucket)}/{quote(clean_key, safe='/')}"
        url = f"{parsed.scheme}://{host}{canonical_uri}"

        now = datetime.now(timezone.utc)
        amz_date = now.strftime("%Y%m%dT%H%M%SZ")
        date_stamp = now.strftime("%Y%m%d")
        region = s.s3_region or "auto"

        header_lines: list[str] = []
        signed_list: list[str] = []
        req_headers: dict[str, str] = {
            "x-amz-content-sha256": payload_hash,
            "x-amz-date": amz_date,
        }
        if content_type:
            header_lines.append(f"content-type:{content_type}\n")
            signed_list.append("content-type")
            req_headers["Content-Type"] = content_type
        header_lines.extend(
            [
                f"host:{host}\n",
                f"x-amz-content-sha256:{payload_hash}\n",
                f"x-amz-date:{amz_date}\n",
            ]
        )
        signed_list.extend(["host", "x-amz-content-sha256", "x-amz-date"])

        canonical_headers = "".join(header_lines)
        signed_headers = ";".join(signed_list)
        canonical_req = "\n".join(
            [method, canonical_uri, "", canonical_headers, signed_headers, payload_hash]
        )
        credential_scope = f"{date_stamp}/{region}/s3/aws4_request"
        string_to_sign = "\n".join(
            [
                "AWS4-HMAC-SHA256",
                amz_date,
                credential_scope,
                hashlib.sha256(canonical_req.encode("utf-8")).hexdigest(),
            ]
        )
        signature = hmac.new(
            _signing_key(s.s3_secret_access_key, date_stamp, region, "s3"),
            string_to_sign.encode("utf-8"),
            hashlib.sha256,
        ).hexdigest()
        req_headers["Authorization"] = (
            f"AWS4-HMAC-SHA256 Credential={s.s3_access_key_id}/{credential_scope}, "
            f"SignedHeaders={signed_headers}, Signature={signature}"
        )
        return url, req_headers, clean_key

    def upload_file(
        self,
        local_path: Path,
        object_key: str,
        content_type: str = "application/octet-stream",
    ) -> Optional[str]:
        """Upload a file to GCS or S3/Cloudflare R2 when configured; returns remote URL or None."""
        if not self.is_remote_configured() or not local_path.exists():
            return None

        s = get_settings()
        clean_key = object_key.lstrip("/")

        if self.is_gcs_configured():
            try:
                client = _get_gcs_client()
                bucket = client.bucket(s.gcs_bucket.strip())
                blob = bucket.blob(clean_key)
                blob.upload_from_filename(str(local_path), content_type=content_type, timeout=120)
                if s.s3_public_base_url:
                    return f"{s.s3_public_base_url.rstrip('/')}/{clean_key}"
                return f"gs://{s.gcs_bucket.strip()}/{clean_key}"
            except Exception as exc:
                logger.warning("GCS upload error for %s: %s", clean_key, exc)
                return None

        data = local_path.read_bytes()
        payload_hash = hashlib.sha256(data).hexdigest()
        url, headers, clean_key = self._s3_build_request("PUT", clean_key, payload_hash, content_type)
        try:
            resp = httpx.put(url, content=data, headers=headers, timeout=60.0)
            if resp.status_code in (200, 201, 204):
                if s.s3_public_base_url:
                    return f"{s.s3_public_base_url.rstrip('/')}/{clean_key}"
                return url
            logger.warning("S3/R2 upload failed (%s): %s", resp.status_code, resp.text[:200])
        except Exception as exc:
            logger.warning("S3/R2 upload error: %s", exc)
        return None

    def upload_local_path(
        self, local_path: str | Path, content_type: Optional[str] = None
    ) -> Optional[str]:
        """Upload an asset under STORAGE_DIR automatically inferring object key & content-type."""
        if not self.is_remote_configured():
            return None
        p = Path(local_path)
        key = self.object_key_for_path(p)
        if not key or not p.is_file():
            return None
        return self.upload_file(p, key, content_type or _infer_content_type(p))

    def download_file(self, object_key: str, dest_path: Path) -> bool:
        """Download an object from GCS or S3/R2 into dest_path when missing locally."""
        if not self.is_remote_configured():
            return False
        s = get_settings()
        clean_key = object_key.lstrip("/")

        if self.is_gcs_configured():
            try:
                client = _get_gcs_client()
                bucket = client.bucket(s.gcs_bucket.strip())
                blob = bucket.blob(clean_key)
                if not blob.exists(timeout=30):
                    return False
                dest_path.parent.mkdir(parents=True, exist_ok=True)
                blob.download_to_filename(str(dest_path), timeout=120)
                return dest_path.is_file()
            except Exception as exc:
                logger.warning("GCS download error for %s: %s", clean_key, exc)
                return False

        empty_hash = hashlib.sha256(b"").hexdigest()
        url, headers, _ = self._s3_build_request("GET", clean_key, empty_hash, None)
        try:
            resp = httpx.get(url, headers=headers, timeout=60.0)
            if resp.status_code == 200:
                dest_path.parent.mkdir(parents=True, exist_ok=True)
                dest_path.write_bytes(resp.content)
                return True
            logger.warning("S3/R2 download failed (%s) for %s", resp.status_code, clean_key)
        except Exception as exc:
            logger.warning("S3/R2 download error for %s: %s", clean_key, exc)
        return False

    def ensure_local_file(self, file_path_or_key: str | Path | None) -> Optional[Path]:
        """Ensure a file exists locally by hydrating from remote GCS/S3 storage if absent."""
        if not file_path_or_key:
            return None
        target = self.resolve_storage_path(file_path_or_key)
        if target and target.is_file():
            return target
        key = self.object_key_for_path(file_path_or_key)
        if not key:
            return None
        storage_root = get_settings().storage_dir.resolve()
        dest = (storage_root / key).resolve()
        if not dest.is_relative_to(storage_root):
            return None
        if dest.is_file():
            return dest
        if self.is_remote_configured() and self.download_file(key, dest):
            return dest
        return None

    def get_access_url(
        self,
        file_path_or_key: str | Path | None,
        fallback_local_prefix: str = "/outputs",
        ttl_seconds: int = 3600,
    ) -> Optional[str]:
        """Return a GCS signed/public URL when configured, or clean local HTTP path."""
        if not file_path_or_key:
            return None
        key = self.object_key_for_path(file_path_or_key)
        if not key:
            return None
        clean_key = key.lstrip("/")
        s = get_settings()

        if self.is_gcs_configured():
            if s.gcs_public_urls:
                return f"https://storage.googleapis.com/{s.gcs_bucket.strip()}/{clean_key}"
            try:
                from datetime import timedelta

                client = _get_gcs_client()
                blob = client.bucket(s.gcs_bucket.strip()).blob(clean_key)
                if blob.exists(timeout=15):
                    signed = blob.generate_signed_url(
                        version="v4",
                        expiration=timedelta(seconds=max(60, ttl_seconds)),
                        method="GET",
                    )
                    return str(signed)
            except Exception as exc:
                logger.debug("GCS signed URL fallback to local route for %s: %s", clean_key, exc)

        if s.s3_public_base_url:
            return f"{s.s3_public_base_url.rstrip('/')}/{clean_key}"

        if clean_key.startswith("outputs/"):
            rel_out = clean_key[len("outputs/") :]
            return f"{fallback_local_prefix.rstrip('/')}/{rel_out}"
        return f"/storage/{clean_key}"


storage_manager = StorageManager()
