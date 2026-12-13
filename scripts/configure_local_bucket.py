"""Create and configure the local (emulated) S3 bucket with PictoHarbor's storage rules.

Local development only: it refuses to run unless S3_ENDPOINT_URL points at an emulator.
Real buckets are created by Terraform in Phase 5.
"""

import sys

from app.core.config import get_settings
from app.services.s3_setup import configure_bucket
from app.services.storage import make_client


def main() -> int:
    settings = get_settings()
    if not settings.s3_endpoint_url:
        print("Refusing to run: S3_ENDPOINT_URL is empty, which would mean real AWS.", file=sys.stderr)
        return 1
    client = make_client(settings.s3_endpoint_url, settings.aws_region)
    configure_bucket(
        client,
        settings.s3_bucket,
        region=settings.aws_region,
        allowed_origins=settings.cors_origins,
        deleted_version_days=settings.deleted_version_retention_days,
        abandoned_upload_days=settings.abandoned_upload_days,
        enforce_https=False,  # the emulator uses plain HTTP
    )
    print(f"Configured local bucket {settings.s3_bucket} at {settings.s3_endpoint_url}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
