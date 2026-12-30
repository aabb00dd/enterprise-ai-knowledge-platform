"""Fixture provenance and workspace defaults for evaluation runs."""

import hashlib
import json
from pathlib import Path

ROOT = Path(__file__).resolve().parent
SUITES = ("legacy", "stress", "manuals")
WORKSPACES = ("forge", "harbor", "public")
STRESS_FILES = ("fixtures/stress-corpus.json", "data/stress-dev.jsonl", "data/stress-heldout.jsonl")


def verify_stress_manifest():
    manifest = json.loads((ROOT / "data/stress-manifest.json").read_text())
    if set(manifest["files"]) != set(STRESS_FILES):
        raise ValueError("Stress fixture manifest has an unexpected file list")
    for path, digest in manifest["files"].items():
        if hashlib.sha256((ROOT / path).read_bytes()).hexdigest() != digest:
            raise ValueError(f"Frozen stress fixture differs from its manifest: {path}")
    return manifest


def workspace_for(suite, workspace=None):
    return workspace or {"legacy": "forge", "stress": "harbor", "manuals": "public"}[suite]
