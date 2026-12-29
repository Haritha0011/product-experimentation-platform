"""Sync a local data folder to S3, skipping objects that are already there with the same size.

Usage: python ingestion/upload_to_s3.py --bucket my-bucket [--prefix raw] [--ds 2026-08-02]
"""

import argparse
import os
from pathlib import Path

import boto3


def sync(source: Path, bucket: str, prefix: str, ds: str | None = None, client=None) -> int:
    s3 = client or boto3.client("s3")
    existing = {}
    for page in s3.get_paginator("list_objects_v2").paginate(Bucket=bucket, Prefix=f"{prefix}/"):
        existing.update({o["Key"]: o["Size"] for o in page.get("Contents", [])})
    uploaded = 0
    for path in sorted(source.rglob("*.parquet")):
        rel = path.relative_to(source).as_posix()
        if ds and rel.startswith("clickstream/") and f"dt={ds}/" not in rel:
            continue
        key = f"{prefix}/{rel}"
        if existing.get(key) == path.stat().st_size:
            continue
        s3.upload_file(str(path), bucket, key)
        uploaded += 1
    return uploaded


if __name__ == "__main__":
    ap = argparse.ArgumentParser()
    ap.add_argument("--source", type=Path, default=Path("data/raw"))
    ap.add_argument("--bucket", default=os.getenv("S3_BUCKET"))
    ap.add_argument("--prefix", default="raw")
    ap.add_argument("--ds", help="only this clickstream partition (reference tables always sync)")
    args = ap.parse_args()
    if not args.bucket:
        ap.error("--bucket or S3_BUCKET is required")
    print(f"uploaded {sync(args.source, args.bucket, args.prefix, args.ds)} files")
