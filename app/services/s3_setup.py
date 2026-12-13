"""The S3 bucket rules PictoHarbor relies on, in one place.

`configure_bucket` applies the full Amazon S3 rules (used with the local emulator by
scripts/configure_local_aws.py, and kept for a possible future move to AWS).
`configure_compatible_bucket` applies the subset a self-hosted Garage server supports
(scripts/configure_selfhosted.py).
"""

import json
from typing import Any

UPLOAD_HEADERS = ["content-type", "x-amz-checksum-sha256", "x-amz-sdk-checksum-algorithm"]


def lifecycle_rules(*, deleted_version_days: int, abandoned_upload_days: int) -> list[dict[str, Any]]:
    return [
        {
            "ID": "remove-deleted-photos-after-safety-window",
            "Status": "Enabled",
            "Filter": {"Prefix": ""},
            "NoncurrentVersionExpiration": {"NoncurrentDays": deleted_version_days},
            "Expiration": {"ExpiredObjectDeleteMarker": True},
        },
        {
            "ID": "remove-abandoned-uploads",
            "Status": "Enabled",
            "Filter": {"Prefix": ""},
            "AbortIncompleteMultipartUpload": {"DaysAfterInitiation": abandoned_upload_days},
        },
    ]


def https_only_policy(bucket: str) -> dict[str, Any]:
    return {
        "Version": "2012-10-17",
        "Statement": [
            {
                "Sid": "DenyInsecureTransport",
                "Effect": "Deny",
                "Principal": "*",
                "Action": "s3:*",
                "Resource": [f"arn:aws:s3:::{bucket}", f"arn:aws:s3:::{bucket}/*"],
                "Condition": {"Bool": {"aws:SecureTransport": "false"}},
            }
        ],
    }


def cors_rules(allowed_origins: list[str]) -> list[dict[str, Any]]:
    return [
        {
            "AllowedOrigins": allowed_origins,
            "AllowedMethods": ["PUT", "GET", "HEAD"],
            "AllowedHeaders": UPLOAD_HEADERS,
            "ExposeHeaders": ["ETag", "x-amz-checksum-sha256"],
            "MaxAgeSeconds": 3000,
        }
    ]


def app_access_policy(bucket: str) -> dict[str, Any]:
    """Least-privilege IAM policy for the API and worker roles (attached in Phase 5)."""
    return {
        "Version": "2012-10-17",
        "Statement": [
            {
                "Sid": "PhotoObjects",
                "Effect": "Allow",
                "Action": [
                    "s3:PutObject",
                    "s3:GetObject",
                    "s3:DeleteObject",
                    "s3:AbortMultipartUpload",
                    "s3:ListMultipartUploadParts",
                ],
                "Resource": [f"arn:aws:s3:::{bucket}/originals/*", f"arn:aws:s3:::{bucket}/derivatives/*"],
            }
        ],
    }


def configure_bucket(
    client: Any,
    bucket: str,
    *,
    region: str,
    allowed_origins: list[str],
    deleted_version_days: int,
    abandoned_upload_days: int,
    enforce_https: bool,
) -> None:
    existing = {b["Name"] for b in client.list_buckets().get("Buckets", [])}
    if bucket not in existing:
        client.create_bucket(Bucket=bucket, CreateBucketConfiguration={"LocationConstraint": region})
    client.put_public_access_block(
        Bucket=bucket,
        PublicAccessBlockConfiguration={
            "BlockPublicAcls": True,
            "IgnorePublicAcls": True,
            "BlockPublicPolicy": True,
            "RestrictPublicBuckets": True,
        },
    )
    client.put_bucket_ownership_controls(
        Bucket=bucket, OwnershipControls={"Rules": [{"ObjectOwnership": "BucketOwnerEnforced"}]}
    )
    client.put_bucket_encryption(
        Bucket=bucket,
        ServerSideEncryptionConfiguration={
            "Rules": [{"ApplyServerSideEncryptionByDefault": {"SSEAlgorithm": "AES256"}}]
        },
    )
    client.put_bucket_versioning(Bucket=bucket, VersioningConfiguration={"Status": "Enabled"})
    client.put_bucket_lifecycle_configuration(
        Bucket=bucket,
        LifecycleConfiguration={
            "Rules": lifecycle_rules(
                deleted_version_days=deleted_version_days, abandoned_upload_days=abandoned_upload_days
            )
        },
    )
    client.put_bucket_cors(Bucket=bucket, CORSConfiguration={"CORSRules": cors_rules(allowed_origins)})
    if enforce_https:
        # Local emulator runs on plain HTTP, so this is applied only where TLS exists (AWS).
        client.put_bucket_policy(Bucket=bucket, Policy=json.dumps(https_only_policy(bucket)))


def configure_compatible_bucket(
    client: Any, bucket: str, *, allowed_origins: list[str], abandoned_upload_days: int
) -> None:
    """Rules for a self-hosted, S3-compatible server (Garage).

    Garage creates the bucket and keeps it private through its own per-key permissions; it has
    no public-access block, bucket policy, versioning or SSE-S3. It does support CORS and expiring
    abandoned multipart uploads, which are applied here.
    """
    existing = {b["Name"] for b in client.list_buckets().get("Buckets", [])}
    if bucket not in existing:
        raise RuntimeError(f"Bucket {bucket} not found. Garage creates it on first start (GARAGE_DEFAULT_BUCKET).")
    client.put_bucket_cors(Bucket=bucket, CORSConfiguration={"CORSRules": cors_rules(allowed_origins)})
    client.put_bucket_lifecycle_configuration(
        Bucket=bucket,
        LifecycleConfiguration={
            "Rules": [
                {
                    "ID": "abort-abandoned-uploads",
                    "Status": "Enabled",
                    "Filter": {"Prefix": ""},
                    "AbortIncompleteMultipartUpload": {"DaysAfterInitiation": abandoned_upload_days},
                }
            ]
        },
    )
