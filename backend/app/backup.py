"""Back up Fieldwork Compose data and restore to isolated verification names."""

import argparse
import hashlib
import json
import re
import subprocess
from pathlib import Path
from urllib.parse import quote

import httpx
from botocore.exceptions import ClientError
from sqlalchemy.engine import make_url

from .config import settings
from .storage import VECTOR_COLLECTION, objects, vectors

cfg = settings()
MANIFEST = "manifest.json"


def postgres(command, *args, **streams):
    return subprocess.run(
        ["docker", "compose", "exec", "-T", "postgres", "sh", "-ec", command, "fieldwork", *args],
        check=True,
        **streams,
    )


def digest(path):
    with path.open("rb") as file:
        return hashlib.file_digest(file, "sha256").hexdigest()


def qdrant_http():
    key = cfg.qdrant_api_key.get_secret_value() if cfg.qdrant_api_key else None
    return httpx.Client(
        base_url=cfg.qdrant_url.rstrip("/"),
        headers={"api-key": key} if key else {},
        timeout=httpx.Timeout(120, connect=5),
        trust_env=False,
    )


def backup(root):
    root.mkdir(mode=0o700, parents=True, exist_ok=False)
    source_db = make_url(cfg.database_url).database
    with (root / "database.dump").open("wb") as dump:
        postgres('pg_dump -U "$POSTGRES_USER" --format=custom "$1"', source_db, stdout=dump)
    qdrant = vectors()
    snapshot = qdrant.create_snapshot(VECTOR_COLLECTION, wait=True)
    if snapshot is None:
        raise RuntimeError("Qdrant did not create a snapshot")
    path = f"/collections/{VECTOR_COLLECTION}/snapshots/{quote(snapshot.name, safe='')}"
    with qdrant_http() as client:
        try:
            with client.stream("GET", path) as response, (root / "vectors.snapshot").open("wb") as asset:
                response.raise_for_status()
                for block in response.iter_bytes():
                    asset.write(block)
        finally:
            client.delete(path).raise_for_status()
    s3 = objects()
    objects_path = root / "objects"
    objects_path.mkdir()
    stored = []
    for batch in s3.get_paginator("list_objects_v2").paginate(Bucket=cfg.s3_bucket):
        for item in batch.get("Contents", []):
            record = s3.get_object(Bucket=cfg.s3_bucket, Key=item["Key"])
            asset = objects_path / str(len(stored))
            stream = record["Body"]
            try:
                with asset.open("wb") as contents:
                    for block in stream.iter_chunks(256 * 1024):
                        contents.write(block)
            finally:
                stream.close()
            stored.append(
                {
                    "key": item["Key"],
                    "bytes": asset.stat().st_size,
                    "sha256": digest(asset),
                    "content_type": record.get("ContentType", "application/octet-stream"),
                }
            )
    report = {
        "format": 1,
        "database_sha256": digest(root / "database.dump"),
        "vectors_sha256": digest(root / "vectors.snapshot"),
        "vector_count": qdrant.count(VECTOR_COLLECTION, exact=True).count,
        "objects": stored,
    }
    (root / MANIFEST).write_text(json.dumps(report, indent=2) + "\n")
    print(f"Backed up PostgreSQL, {report['vector_count']} Qdrant points, and {len(stored)} S3 objects.")


def restore(root, name):
    data = json.loads((root / MANIFEST).read_text())
    if data["format"] != 1:
        raise ValueError("Unsupported backup format")
    for asset, expected in (
        (root / "database.dump", data["database_sha256"]),
        (root / "vectors.snapshot", data["vectors_sha256"]),
        *((root / "objects" / str(i), item["sha256"]) for i, item in enumerate(data["objects"])),
    ):
        if digest(asset) != expected:
            raise ValueError(f"Backup failed the integrity check: {asset}")
    database = collection = f"fieldwork_restore_{name}"
    bucket = f"fieldwork-restore-{name}"
    if (
        database == make_url(cfg.database_url).database
        or collection == VECTOR_COLLECTION
        or bucket == cfg.s3_bucket
    ):
        raise ValueError("Restore cannot target live data names")
    if vectors().collection_exists(collection):
        raise ValueError("Restore collection already exists")
    s3 = objects()
    try:
        s3.head_bucket(Bucket=bucket)
    except ClientError as exc:
        if exc.response.get("ResponseMetadata", {}).get("HTTPStatusCode") != 404:
            raise
    else:
        raise ValueError("Restore bucket already exists")
    # createdb refuses an existing database. New targets remain isolated if restore fails partway.
    postgres('createdb -U "$POSTGRES_USER" "$1"', database)
    with (root / "database.dump").open("rb") as dump:
        postgres(
            'pg_restore -U "$POSTGRES_USER" --exit-on-error --single-transaction --no-owner -d "$1"',
            database,
            stdin=dump,
        )
    with qdrant_http() as client, (root / "vectors.snapshot").open("rb") as snapshot:
        response = client.post(
            f"/collections/{collection}/snapshots/upload",
            params={"wait": "true", "priority": "snapshot", "checksum": data["vectors_sha256"]},
            files={"snapshot": ("vectors.snapshot", snapshot, "application/octet-stream")},
        )
        response.raise_for_status()
    if vectors().count(collection, exact=True).count != data["vector_count"]:
        raise RuntimeError("Restored Qdrant point count differs from the backup")
    s3.create_bucket(Bucket=bucket)
    for index, item in enumerate(data["objects"]):
        with (root / "objects" / str(index)).open("rb") as asset:
            s3.put_object(Bucket=bucket, Key=item["key"], Body=asset, ContentType=item["content_type"])
        if s3.head_object(Bucket=bucket, Key=item["key"])["ContentLength"] != item["bytes"]:
            raise RuntimeError("A restored object size differs from the backup")
    print(
        f"Restored {database}, {data['vector_count']} points to {collection}, and {len(data['objects'])} objects to {bucket}."
    )


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    actions = parser.add_subparsers(dest="action", required=True)
    capture = actions.add_parser("backup")
    capture.add_argument("destination", type=Path)
    capture.add_argument(
        "--quiesced",
        action="store_true",
        required=True,
        help="Confirm that API and worker writes are paused.",
    )
    recovery = actions.add_parser("restore")
    recovery.add_argument("destination", type=Path)
    recovery.add_argument("--name", required=True, help="Unique lowercase alphanumeric restore suffix.")
    args = parser.parse_args()
    if args.action == "backup":
        backup(args.destination)
    elif re.fullmatch(r"[a-z][a-z0-9]{0,19}", args.name):
        restore(args.destination, args.name)
    else:
        parser.error("--name must start with a lowercase letter and have up to 20 letters or digits")


if __name__ == "__main__":
    main()
