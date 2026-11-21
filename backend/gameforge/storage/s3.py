"""S3-compatible object storage (SeaweedFS / MinIO / AWS S3 / R2)."""

from __future__ import annotations

import threading
from collections.abc import Iterator
from functools import lru_cache

import boto3
from botocore.client import Config
from botocore.exceptions import ClientError

from gameforge.config import get_settings


class ObjectStore:
    def __init__(self) -> None:
        s = get_settings()
        self.bucket = s.s3_bucket
        self._client = boto3.client(
            "s3",
            endpoint_url=s.s3_endpoint_url,
            aws_access_key_id=s.s3_access_key,
            aws_secret_access_key=s.s3_secret_key,
            region_name=s.s3_region,
            config=Config(signature_version="s3v4", s3={"addressing_style": "path"}, retries={"max_attempts": 5}),
        )
        self._bucket_ready = False
        self._lock = threading.Lock()

    @property
    def client(self):  # noqa: ANN201
        return self._client

    def ensure_bucket(self, bucket: str | None = None) -> None:
        b = bucket or self.bucket
        if b == self.bucket and self._bucket_ready:
            return
        with self._lock:
            try:
                self._client.head_bucket(Bucket=b)
            except ClientError:
                self._client.create_bucket(Bucket=b)
            if b == self.bucket:
                self._bucket_ready = True

    def put(self, key: str, data: bytes, content_type: str, bucket: str | None = None) -> None:
        self.ensure_bucket(bucket)
        self._client.put_object(Bucket=bucket or self.bucket, Key=key, Body=data, ContentType=content_type)

    def get(self, key: str, bucket: str | None = None) -> bytes:
        self.ensure_bucket(bucket)
        return self._client.get_object(Bucket=bucket or self.bucket, Key=key)["Body"].read()

    def stream(self, key: str, bucket: str | None = None) -> tuple[Iterator[bytes], str, int]:
        self.ensure_bucket(bucket)
        obj = self._client.get_object(Bucket=bucket or self.bucket, Key=key)
        return obj["Body"].iter_chunks(64 * 1024), obj.get("ContentType", "application/octet-stream"), obj.get(
            "ContentLength", 0
        )

    def exists(self, key: str) -> bool:
        try:
            self._client.head_object(Bucket=self.bucket, Key=key)
            return True
        except ClientError:
            return False

    def list(self, prefix: str) -> list[str]:
        self.ensure_bucket()
        keys: list[str] = []
        paginator = self._client.get_paginator("list_objects_v2")
        for page in paginator.paginate(Bucket=self.bucket, Prefix=prefix):
            keys.extend(o["Key"] for o in page.get("Contents", []))
        return keys

    def ping(self) -> bool:
        try:
            self.ensure_bucket()
            return True
        except Exception:  # noqa: BLE001
            return False


@lru_cache
def get_store() -> ObjectStore:
    return ObjectStore()
