import secrets
from pathlib import Path, PurePosixPath
from uuid import UUID

from fastapi import UploadFile

from app.core.config import settings
from app.core.errors import NotFound, ValidationError
from app.services.storage import ALLOWED, read_image_upload


def read_complaint_upload(upload: UploadFile) -> tuple[bytes, str]:
    return read_image_upload(upload)


def save_complaint_evidence(data: bytes, content_type: str, complaint_id: str) -> str:
    try:
        complaint_id = str(UUID(complaint_id))
    except ValueError as exc:
        raise ValidationError("Invalid complaint") from exc
    if content_type not in ALLOWED or not data or len(data) > settings.max_upload_bytes:
        raise ValidationError("Complaint evidence must be a valid JPEG, PNG or WebP image")
    key = f"proofs/order-complaints/{complaint_id}/{secrets.token_hex(16)}{ALLOWED[content_type]}"
    if settings.s3_bucket and settings.s3_access_key and settings.s3_secret_key:
        import boto3

        client = boto3.client(
            "s3",
            endpoint_url=settings.s3_endpoint or None,
            region_name=settings.s3_region,
            aws_access_key_id=settings.s3_access_key,
            aws_secret_access_key=settings.s3_secret_key,
        )
        client.put_object(
            Bucket=settings.s3_bucket,
            Key=key,
            Body=data,
            ContentType=content_type,
            CacheControl="private, no-store",
        )
    else:
        target = Path(settings.upload_dir) / key
        target.parent.mkdir(parents=True, exist_ok=True)
        target.write_bytes(data)
    return key


def read_complaint_evidence(key: str, complaint_id: str) -> tuple[bytes, str, str]:
    try:
        complaint_id = str(UUID(complaint_id))
    except ValueError as exc:
        raise NotFound("Complaint evidence not found") from exc
    path = PurePosixPath(key)
    if (
        "\\" in key
        or path.is_absolute()
        or any(part in ("", ".", "..") for part in path.parts)
        or len(path.parts) != 4
        or path.parts[:3] != ("proofs", "order-complaints", complaint_id)
        or path.suffix.lower() not in {".jpg", ".png", ".webp"}
    ):
        raise NotFound("Complaint evidence not found")
    content_type = {".jpg": "image/jpeg", ".png": "image/png", ".webp": "image/webp"}[
        path.suffix.lower()
    ]
    if settings.s3_bucket and settings.s3_access_key and settings.s3_secret_key:
        import boto3
        from botocore.exceptions import ClientError

        client = boto3.client(
            "s3",
            endpoint_url=settings.s3_endpoint or None,
            region_name=settings.s3_region,
            aws_access_key_id=settings.s3_access_key,
            aws_secret_access_key=settings.s3_secret_key,
        )
        try:
            result = client.get_object(Bucket=settings.s3_bucket, Key=str(path))
        except ClientError as exc:
            if exc.response.get("Error", {}).get("Code") in {"404", "NoSuchKey", "NotFound"}:
                raise NotFound("Complaint evidence not found") from exc
            raise
        body = result["Body"]
        try:
            data = body.read(settings.max_upload_bytes + 1)
        finally:
            body.close()
    else:
        root = Path(settings.upload_dir).resolve()
        try:
            target = root.joinpath(*path.parts).resolve(strict=True)
        except FileNotFoundError as exc:
            raise NotFound("Complaint evidence not found") from exc
        if not target.is_relative_to(root) or not target.is_file():
            raise NotFound("Complaint evidence not found")
        if target.stat().st_size > settings.max_upload_bytes:
            raise ValidationError("Complaint evidence exceeds the allowed size")
        data = target.read_bytes()
    if not data or len(data) > settings.max_upload_bytes:
        raise ValidationError("Complaint evidence exceeds the allowed size")
    return data, content_type, path.suffix.lower()
