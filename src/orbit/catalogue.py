"""Download and cache public CelesTrak GP/OMM catalogue data."""

from __future__ import annotations

import json
from datetime import datetime, timezone
from pathlib import Path
from typing import Any

import requests

CELESTRAK_URL = "https://celestrak.org/NORAD/elements/gp.php"


class CatalogueError(RuntimeError):
    """Raised when catalogue data cannot be retrieved or parsed."""


def catalogue_path(data_dir: Path) -> Path:
    return data_dir / "satellites" / "catalogue.json"


def load_catalogue(data_dir: Path) -> dict[str, Any]:
    path = catalogue_path(data_dir)
    if not path.exists():
        return {"source": "CelesTrak", "updated_at": None, "satellites": []}
    try:
        return json.loads(path.read_text(encoding="utf-8"))
    except (OSError, json.JSONDecodeError) as exc:
        raise CatalogueError(f"Unable to read catalogue cache: {exc}") from exc


def refresh_catalogue(data_dir: Path, group: str = "stations") -> dict[str, Any]:
    """Fetch OMM JSON from CelesTrak and atomically replace the local cache."""
    if not group or not group.replace("-", "").replace("_", "").isalnum():
        raise CatalogueError("Invalid CelesTrak group name")
    try:
        response = requests.get(
            CELESTRAK_URL,
            params={"GROUP": group, "FORMAT": "JSON"},
            timeout=30,
            headers={"User-Agent": "ORBIT-Ground-Station/0.1"},
        )
        response.raise_for_status()
        records = response.json()
    except (requests.RequestException, ValueError) as exc:
        raise CatalogueError(f"CelesTrak request failed: {exc}") from exc

    if not isinstance(records, list):
        raise CatalogueError("Unexpected catalogue format: expected a JSON array")

    satellites = []
    for item in records:
        if not isinstance(item, dict) or "NORAD_CAT_ID" not in item:
            continue
        satellites.append(item)

    payload = {
        "source": "CelesTrak GP/OMM JSON",
        "group": group,
        "updated_at": datetime.now(timezone.utc).isoformat(),
        "count": len(satellites),
        "satellites": satellites,
    }
    path = catalogue_path(data_dir)
    path.parent.mkdir(parents=True, exist_ok=True)
    temporary = path.with_suffix(".json.tmp")
    temporary.write_text(json.dumps(payload, indent=2), encoding="utf-8")
    temporary.replace(path)
    return payload
