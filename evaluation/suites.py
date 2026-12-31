"""Fixture provenance and workspace defaults for evaluation runs."""

import hashlib
import json
from pathlib import Path

ROOT = Path(__file__).resolve().parent
SUITES = ("legacy", "stress", "manuals", "manuals-quality", "manuals-model")
WORKSPACES = ("forge", "harbor", "public")
STRESS_FILES = ("fixtures/stress-corpus.json", "data/stress-dev.jsonl", "data/stress-heldout.jsonl")


def verify_manifest(suite, files):
    manifest = json.loads((ROOT / f"data/{suite}-manifest.json").read_text())
    if set(manifest["files"]) != set(files):
        raise ValueError("Fixture manifest has an unexpected file list")
    for path, digest in manifest["files"].items():
        if hashlib.sha256((ROOT / path).read_bytes()).hexdigest() != digest:
            raise ValueError(f"Frozen fixture differs from its manifest: {path}")
    return manifest


def verify_stress_manifest():
    return verify_manifest("stress", STRESS_FILES)


def verify_quality_manifest():
    return verify_manifest(
        "manuals-quality",
        (
            "fixtures/manuals-quality-corpus.json",
            "data/manuals-quality-dev.jsonl",
            "data/manuals-quality-heldout.jsonl",
        ),
    )


def verify_model_manifest():
    return verify_manifest(
        "manuals-model",
        (
            "data/manuals-model-heldout.jsonl",
            "data/manuals-quality-dev.jsonl",
            "fixtures/manuals-quality-corpus.json",
        ),
    )


def workspace_for(suite, workspace=None):
    return (
        workspace
        or {
            "legacy": "forge",
            "stress": "harbor",
            "manuals": "public",
            "manuals-quality": "public",
            "manuals-model": "public",
        }[suite]
    )
