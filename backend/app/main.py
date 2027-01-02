import logging
from contextlib import asynccontextmanager
from pathlib import Path

from fastapi import FastAPI, HTTPException, Request
from fastapi.exceptions import RequestValidationError
from fastapi.middleware.cors import CORSMiddleware
from fastapi.responses import JSONResponse, Response
from fastapi.staticfiles import StaticFiles
from starlette.exceptions import HTTPException as StarletteHTTPException
from starlette.types import Scope

from app.api.v1.router import api_router
from app.core.config import settings
from app.core.csrf import CSRFMiddleware
from app.core.db import Base, SessionLocal, engine
from app.core.errors import AppError, app_error_handler
from app.core.logging import RequestContextMiddleware, configure_logging
from app.core.readiness import readiness_payload
from app.services.seed import seed_reference_data

logger = logging.getLogger(__name__)


class PublicUploads(StaticFiles):
    async def get_response(self, path: str, scope: Scope) -> Response:
        if (
            path == "proofs"
            or path.startswith("proofs/")
            or path == "verification-private"
            or path.startswith("verification-private/")
        ):
            raise StarletteHTTPException(status_code=404)
        return await super().get_response(path, scope)


@asynccontextmanager
async def lifespan(_app: FastAPI):
    configure_logging()
    if settings.environment.strip().lower() in {"prod", "production"}:
        readiness = readiness_payload()
        if readiness["status"] != "ready":
            raise RuntimeError("Production readiness checks failed during startup")
    if settings.environment != "production":
        Base.metadata.create_all(bind=engine)
    Path(settings.upload_dir).mkdir(parents=True, exist_ok=True)
    with SessionLocal() as db:
        seed_reference_data(db)
    yield


app = FastAPI(
    title="MinuteWay API",
    description="MinuteWay — Discover. Connect. Trust. B2B + B2C enquiry platform.",
    version="0.1.0",
    lifespan=lifespan,
)

app.add_middleware(
    CORSMiddleware,
    allow_origins=settings.cors_origin_list,
    allow_credentials=True,
    allow_methods=["*"],
    allow_headers=["*"],
)
app.add_middleware(CSRFMiddleware)
app.add_middleware(RequestContextMiddleware)

app.add_exception_handler(AppError, app_error_handler)


@app.exception_handler(RequestValidationError)
async def validation_handler(_request: Request, exc: RequestValidationError):
    details = []
    for error in exc.errors():
        item = dict(error)
        if item.get("ctx"):
            item["ctx"] = {key: str(value) for key, value in item["ctx"].items()}
        details.append(item)
    return JSONResponse(
        status_code=422,
        content={
            "error": {
                "code": "validation_error",
                "message": "Request validation failed",
                "details": details,
            }
        },
    )


@app.exception_handler(Exception)
async def unhandled_handler(_request: Request, exc: Exception):
    logger.exception("Unhandled error")
    return JSONResponse(
        status_code=500,
        content={"error": {"code": "internal_error", "message": "Something went wrong"}},
    )


app.include_router(api_router, prefix=settings.api_prefix)
app.mount("/uploads", PublicUploads(directory=settings.upload_dir, check_dir=False), name="uploads")


@app.get("/ready", tags=["system"])
def readiness():
    payload = readiness_payload()
    if payload["status"] != "ready":
        raise HTTPException(status_code=503, detail=payload)
    return payload


@app.get("/health", tags=["system"])
def health():
    return {"status": "ok", "service": "minuteway-api", "environment": settings.environment}



@app.post("/internal/staging/storage-roundtrip", tags=["internal"])
def staging_storage_roundtrip(request: Request):
    """One-shot staging-only object-storage proof. Disabled in production."""
    import hashlib
    import hmac
    import secrets

    from fastapi import Header
    import boto3
    from botocore.config import Config

    token = settings.storage_diagnostic_token
    supplied = request.headers.get("x-storage-diagnostic-token", "")
    if settings.environment.strip().lower() in {"prod", "production"} or not token:
        raise HTTPException(status_code=404, detail="Not found")
    if not supplied or not hmac.compare_digest(supplied, token):
        raise HTTPException(status_code=404, detail="Not found")
    if not all((settings.s3_bucket, settings.s3_private_bucket, settings.s3_endpoint,
                settings.s3_access_key, settings.s3_secret_key)):
        raise HTTPException(status_code=503, detail="Storage configuration incomplete")

    client = boto3.client(
        "s3", endpoint_url=settings.s3_endpoint, region_name=settings.s3_region,
        aws_access_key_id=settings.s3_access_key,
        aws_secret_access_key=settings.s3_secret_key,
        config=Config(s3={"addressing_style": "path"}),
    )
    prefix = "staging-storage-proof/one-shot-" + secrets.token_hex(8)
    image_key = prefix + "/product-image.png"
    document_key = prefix + "/private-document.txt"
    image_data = bytes.fromhex(
        "89504e470d0a1a0a0000000d49484452000000010000000108060000001f15c489"
        "0000000b49444154789c636000020000050001a5f645400000000049454e44ae426082"
    )
    document_data = b"MWOrigin staging private-document storage roundtrip proof. Synthetic test only.\n"
    results = {"public_upload": False, "private_upload": False,
               "public_list": False, "private_list": False,
               "public_download": False, "private_download": False,
               "checksum_match": False, "cleanup": False}
    try:
        client.put_object(Bucket=settings.s3_bucket, Key=image_key, Body=image_data,
                          ContentType="image/png", CacheControl="public, max-age=60")
        results["public_upload"] = True
        client.put_object(Bucket=settings.s3_private_bucket, Key=document_key, Body=document_data,
                          ContentType="text/plain", CacheControl="private, no-store")
        results["private_upload"] = True

        public_listing = client.list_objects_v2(Bucket=settings.s3_bucket, Prefix=prefix)
        private_listing = client.list_objects_v2(Bucket=settings.s3_private_bucket, Prefix=prefix)
        results["public_list"] = any(x.get("Key") == image_key for x in public_listing.get("Contents", []))
        results["private_list"] = any(x.get("Key") == document_key for x in private_listing.get("Contents", []))

        public_body = client.get_object(Bucket=settings.s3_bucket, Key=image_key)["Body"]
        private_body = client.get_object(Bucket=settings.s3_private_bucket, Key=document_key)["Body"]
        try:
            downloaded_image = public_body.read()
            downloaded_document = private_body.read()
        finally:
            public_body.close()
            private_body.close()
        results["public_download"] = bool(downloaded_image)
        results["private_download"] = bool(downloaded_document)
        results["checksum_match"] = (
            hashlib.sha256(downloaded_image).digest() == hashlib.sha256(image_data).digest()
            and hashlib.sha256(downloaded_document).digest() == hashlib.sha256(document_data).digest()
        )
    finally:
        errors = []
        for bucket, key in ((settings.s3_bucket, image_key), (settings.s3_private_bucket, document_key)):
            try:
                client.delete_object(Bucket=bucket, Key=key)
            except Exception:
                errors.append(bucket)
        results["cleanup"] = not errors
    results["passed"] = all(results.values())
    return results
