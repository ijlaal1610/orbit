"""Safe discovery and serving of SatDump-generated products."""

from __future__ import annotations

import os
import re
from pathlib import Path, PurePosixPath
from urllib.parse import quote
from typing import Any

JOB_ID_PATTERN = re.compile(r"^[a-f0-9]{12}$")
IMAGE_TYPES = {
    ".png": "image/png",
    ".jpg": "image/jpeg",
    ".jpeg": "image/jpeg",
    ".webp": "image/webp",
    ".bmp": "image/bmp",
    ".tif": "image/tiff",
    ".tiff": "image/tiff",
}
DATA_TYPES = {
    ".json": "application/json",
    ".geojson": "application/geo+json",
    ".csv": "text/csv",
    ".txt": "text/plain",
    ".xml": "application/xml",
    ".kml": "application/vnd.google-earth.kml+xml",
}
MAX_PRODUCT_BYTES = 100 * 1024 * 1024
MAX_PRODUCTS = 250


def _job_output_dir(job_dir: Path, job_id: str) -> Path:
    if not JOB_ID_PATTERN.fullmatch(job_id):
        raise ValueError("Invalid SatDump job identifier")
    root = job_dir.resolve()
    candidate = root / f"job-{job_id}"
    if candidate.is_symlink():
        raise FileNotFoundError("SatDump output directory not found")
    output = candidate.resolve()
    if output.parent != root or not output.is_dir():
        raise FileNotFoundError("SatDump output directory not found")
    return output


def list_products(job_dir: Path, job_id: str) -> list[dict[str, Any]]:
    """List supported, bounded products without following symlinks."""
    output = _job_output_dir(job_dir, job_id)
    products: list[dict[str, Any]] = []
    stack = [output]
    while stack and len(products) < MAX_PRODUCTS:
        current = stack.pop()
        try:
            entries = sorted(os.scandir(current), key=lambda entry: entry.name.casefold())
        except OSError:
            continue
        for entry in entries:
            if entry.name.startswith(".") or entry.is_symlink():
                continue
            try:
                if entry.is_dir(follow_symlinks=False):
                    stack.append(Path(entry.path))
                    continue
                if not entry.is_file(follow_symlinks=False):
                    continue
                path = Path(entry.path)
                extension = path.suffix.lower()
                media_type = IMAGE_TYPES.get(extension) or DATA_TYPES.get(extension)
                size = entry.stat(follow_symlinks=False).st_size
                if not media_type or size <= 0 or size > MAX_PRODUCT_BYTES:
                    continue
                relative = path.relative_to(output).as_posix()
                is_image = extension in IMAGE_TYPES
                products.append({
                    "name": path.name,
                    "relative_path": relative,
                    "size_bytes": size,
                    "media_type": media_type,
                    "kind": "image" if is_image else "data",
                    "preview_url": (
                        f"/api/satdump/jobs/{job_id}/products/{quote(relative, safe='/')}"
                        if is_image else None
                    ),
                })
                if len(products) >= MAX_PRODUCTS:
                    break
            except OSError:
                continue
    return sorted(products, key=lambda item: (item["kind"] != "image", item["name"].casefold()))


def resolve_image_product(job_dir: Path, job_id: str, relative_path: str) -> tuple[Path, str]:
    """Resolve only a regular, supported image inside the selected job directory."""
    output = _job_output_dir(job_dir, job_id)
    candidate_name = PurePosixPath(relative_path)
    if candidate_name.is_absolute() or not candidate_name.parts or any(part in {"", ".", ".."} for part in candidate_name.parts):
        raise ValueError("Invalid product path")
    if "\\" in relative_path:
        raise ValueError("Invalid product path")
    candidate = output
    for part in candidate_name.parts:
        candidate = candidate / part
        if candidate.is_symlink():
            raise FileNotFoundError("Product not found")
    try:
        resolved = candidate.resolve(strict=True)
        resolved.relative_to(output)
        if not resolved.is_file():
            raise FileNotFoundError("Product not found")
        size = resolved.stat().st_size
    except (OSError, RuntimeError, ValueError) as exc:
        raise FileNotFoundError("Product not found") from exc
    media_type = IMAGE_TYPES.get(resolved.suffix.lower())
    if not media_type or size <= 0 or size > MAX_PRODUCT_BYTES:
        raise FileNotFoundError("Product not found")
    return resolved, media_type
