"""
scripts/sync_to_s3.py
Upload pipeline outputs to S3 under aws.bucket / aws.prefix from the config.

Uploads:
  outputs/figures/*.png       -> s3://{bucket}/{prefix}/figures/
  data/validation/*.json      -> s3://{bucket}/{prefix}/validation/
  outputs/products/*.gpkg     -> s3://{bucket}/{prefix}/products/
  outputs/products/*.tif      -> s3://{bucket}/{prefix}/products/
  outputs/products/*.csv      -> s3://{bucket}/{prefix}/products/

Credentials come from config/.env (AWS_ACCESS_KEY_ID / AWS_SECRET_ACCESS_KEY /
AWS_DEFAULT_REGION) or the standard AWS credential chain.

Run from the project root:  python scripts/sync_to_s3.py [--dry-run]
"""
import os
import sys
from pathlib import Path

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))

from src.utils.config import load_config  # noqa: E402  (also loads config/.env)

CONTENT_TYPES = {
    ".png": "image/png",
    ".json": "application/json",
    ".gpkg": "application/geopackage+sqlite3",
    ".tif": "image/tiff",
    ".csv": "text/csv",
}
SYNC_TARGETS = [
    ("outputs/figures", "figures"),
    ("data/validation", "validation"),
    ("outputs/products", "products"),
]


def main():
    import boto3

    dry_run = "--dry-run" in sys.argv
    cfg = load_config()
    bucket, prefix = cfg["aws"]["bucket"], cfg["aws"]["prefix"]
    region = os.environ.get("AWS_DEFAULT_REGION", cfg["aws"].get("region", "eu-north-1"))
    s3 = None if dry_run else boto3.client("s3", region_name=region)

    uploaded = 0
    for local_dir, s3_dir in SYNC_TARGETS:
        path = Path(local_dir)
        if not path.exists():
            continue
        for f in sorted(p for p in path.iterdir() if p.is_file() and p.suffix in CONTENT_TYPES):
            key = f"{prefix}/{s3_dir}/{f.name}"
            print(f"  {'[dry-run] ' if dry_run else ''}s3://{bucket}/{key}")
            if not dry_run:
                s3.upload_file(str(f), bucket, key, ExtraArgs={"ContentType": CONTENT_TYPES[f.suffix]})
            uploaded += 1
    print(f"\n{uploaded} file(s) {'would be ' if dry_run else ''}uploaded")


if __name__ == "__main__":
    main()
