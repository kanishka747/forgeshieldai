"""
Setup-Time Downloader for Offline AI-Image ONNX Detector Weights.

Run ONCE during installation/setup (`python scripts/download_ai_image_model.py`).
Runtime inference in `forensics/synthetic_image_detector.py` NEVER downloads
weights over the internet — it reads only from the local model path.

Variants:
  - community-forensics-mit (default):
      Repo: buildborderless/CommunityForensics-DeepfakeDet-ViT
      File: onnx/model_int8.onnx (~22 MB)
      License: MIT (permissive, commercial/enterprise compatible)
  - gpttrace-ccbysa:
      Repo: nakas/gpttrace-cf-vit-ft-v1
      File: onnx/model_int8.onnx (~23 MB)
      License: CC BY-SA 4.0 (share-alike inherited from DRAGON training set)
"""
from __future__ import annotations

import argparse
import sys
from pathlib import Path

import httpx

BASE_DIR = Path(__file__).resolve().parent.parent
MODELS_DIR = BASE_DIR / "forensics" / "models"

VARIANTS = {
    "community-forensics-mit": {
        "repo": "buildborderless/CommunityForensics-DeepfakeDet-ViT",
        "url": "https://huggingface.co/buildborderless/CommunityForensics-DeepfakeDet-ViT/resolve/main/onnx/model_int8.onnx",
        "filename": "community_forensics_vit_s_int8.onnx",
        "license": "MIT",
    },
    "gpttrace-ccbysa": {
        "repo": "nakas/gpttrace-cf-vit-ft-v1",
        "url": "https://huggingface.co/nakas/gpttrace-cf-vit-ft-v1/resolve/main/onnx/model_int8.onnx",
        "filename": "community_forensics_vit_s_int8.onnx",
        "license": "CC BY-SA 4.0",
    },
}


def download_model(variant: str = "community-forensics-mit", output_path: Path | None = None, force: bool = False) -> Path:
    spec = VARIANTS[variant]
    target = output_path or (MODELS_DIR / spec["filename"])
    target.parent.mkdir(parents=True, exist_ok=True)

    if target.exists() and target.stat().st_size > 1_000_000 and not force:
        print(f"[setup] Model already exists at {target} ({target.stat().st_size / (1024*1024):.2f} MB). Use --force to overwrite.")
        return target

    print(f"[setup] Downloading {spec['repo']} (License: {spec['license']})...")
    print(f"[setup] URL: {spec['url']}")
    tmp_path = target.with_suffix(".onnx.tmp")
    with httpx.stream("GET", spec["url"], follow_redirects=True, timeout=120.0) as resp:
        resp.raise_for_status()
        with open(tmp_path, "wb") as f:
            for chunk in resp.iter_bytes(chunk_size=65536):
                if chunk:
                    f.write(chunk)
    tmp_path.replace(target)
    size_mb = target.stat().st_size / (1024 * 1024)
    print(f"[setup] Saved offline ONNX model to {target} ({size_mb:.2f} MB)")
    return target


def main() -> int:
    parser = argparse.ArgumentParser(description="Download local ONNX AI-image classifier weights during installation.")
    parser.add_argument("--variant", choices=list(VARIANTS.keys()), default="community-forensics-mit")
    parser.add_argument("--output", type=Path, default=None)
    parser.add_argument("--force", action="store_true")
    args = parser.parse_args()
    try:
        path = download_model(variant=args.variant, output_path=args.output, force=args.force)
        import onnxruntime as ort
        sess = ort.InferenceSession(str(path), providers=["CPUExecutionProvider"])
        inputs = [(i.name, i.shape, i.type) for i in sess.get_inputs()]
        outputs = [(o.name, o.shape, o.type) for o in sess.get_outputs()]
        print(f"[setup] Verified ONNX Runtime session load: inputs={inputs}, outputs={outputs}")
        return 0
    except Exception as exc:
        print(f"[setup] ERROR: {exc}", file=sys.stderr)
        return 1


if __name__ == "__main__":
    raise SystemExit(main())
