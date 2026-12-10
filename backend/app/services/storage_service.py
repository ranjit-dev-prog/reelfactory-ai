"""Modular object storage adapter supporting local persistent volume and S3/Cloudflare R2."""

from __future__ import annotations

import hashlib
import hmac
import logging
from datetime import datetime, timezone
from pathlib import Path
from typing import Optional
from urllib.parse import quote, urlparse

import httpx

from app.config import get_settings

logger = logging.getLogger("reelfactory.storage")


def _sign(key: bytes, msg: str) -> bytes:
    return hmac.new(key, msg.encode("utf-8"), hashlib.sha256).digest()


def _signing_key(secret_key: str, date_stamp: str, region: str, service: str) -> bytes:
    k_date = _sign(("AWS4" + secret_key).encode("utf-8"), date_stamp)
    k_region = _sign(k_date, region)
    k_service = _sign(k_region, service)
    return _sign(k_service, "aws4_request")


class StorageManager:
    """Persists rendered videos/clips locally and optionally replicates to S3/R2."""

    def is_remote_configured(self) -> bool:
        s = get_settings()
        return bool(s.s3_endpoint_url and s.s3_bucket and s.s3_access_key_id and s.s3_secret_access_key)

    def backend_name(self) -> str:
        return "s3_compatible" if self.is_remote_configured() else "local_persistent"

    def upload_file(self, local_path: Path, object_key: str, content_type: str = "application/octet-stream") -> Optional[str]:
        """Upload a file to S3/Cloudflare R2 when configured; returns public/object URL or None."""
        if not self.is_remote_configured() or not local_path.exists():
            return None

        s = get_settings()
        endpoint = s.s3_endpoint_url.rstrip("/")
        parsed = urlparse(endpoint)
        host = parsed.netloc
        clean_key = object_key.lstrip("/")
        base_path = parsed.path.rstrip("/")
        canonical_uri = f"{base_path}/{quote(s.s3_bucket)}/{quote(clean_key, safe='/')}"
        url = f"{parsed.scheme}://{host}{canonical_uri}"

        data = local_path.read_bytes()
        payload_hash = hashlib.sha256(data).hexdigest()
        now = datetime.now(timezone.utc)
        amz_date = now.strftime("%Y%m%dT%H%M%SZ")
        date_stamp = now.strftime("%Y%m%d")
        region = s.s3_region or "auto"

        canonical_headers = (
            f"content-type:{content_type}\n"
            f"host:{host}\n"
            f"x-amz-content-sha256:{payload_hash}\n"
            f"x-amz-date:{amz_date}\n"
        )
        signed_headers = "content-type;host;x-amz-content-sha256;x-amz-date"
        canonical_req = "\n".join(
            ["PUT", canonical_uri, "", canonical_headers, signed_headers, payload_hash]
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
        authorization = (
            f"AWS4-HMAC-SHA256 Credential={s.s3_access_key_id}/{credential_scope}, "
            f"SignedHeaders={signed_headers}, Signature={signature}"
        )

        try:
            resp = httpx.put(
                url,
                content=data,
                headers={
                    "Content-Type": content_type,
                    "x-amz-content-sha256": payload_hash,
                    "x-amz-date": amz_date,
                    "Authorization": authorization,
                },
                timeout=60.0,
            )
            if resp.status_code in (200, 201, 204):
                if s.s3_public_base_url:
                    return f"{s.s3_public_base_url.rstrip('/')}/{clean_key}"
                return url
            logger.warning("S3/R2 upload failed (%s): %s", resp.status_code, resp.text[:200])
        except Exception as exc:
            logger.warning("S3/R2 upload error: %s", exc)
        return None


storage_manager = StorageManager()
