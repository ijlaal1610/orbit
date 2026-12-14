"""Local SQLite storage for ORBIT observation sessions and mission history."""

from __future__ import annotations

import json
import sqlite3
from contextlib import contextmanager
from datetime import datetime, timezone
from pathlib import Path
from typing import Any, Iterator


def _utc_now() -> str:
    return datetime.now(timezone.utc).isoformat()


def _normalise_time(value: str, field: str) -> str:
    try:
        parsed = datetime.fromisoformat(value.replace("Z", "+00:00"))
    except (AttributeError, TypeError, ValueError) as exc:
        raise ValueError(f"{field} must be a valid ISO-8601 datetime") from exc
    if parsed.tzinfo is None:
        raise ValueError(f"{field} must include a timezone (use UTC, Z, or an offset)")
    return parsed.astimezone(timezone.utc).isoformat()


def _connect(data_dir: Path) -> sqlite3.Connection:
    data_dir.mkdir(parents=True, exist_ok=True)
    connection = sqlite3.connect(data_dir / "observations.sqlite3")
    connection.row_factory = sqlite3.Row
    connection.execute("PRAGMA foreign_keys = ON")
    return connection


@contextmanager
def _database(data_dir: Path) -> Iterator[sqlite3.Connection]:
    connection = _connect(data_dir)
    try:
        yield connection
        connection.commit()
    except Exception:
        connection.rollback()
        raise
    finally:
        connection.close()


def initialise_database(data_dir: Path) -> None:
    with _database(data_dir) as connection:
        connection.execute(
            """CREATE TABLE IF NOT EXISTS observations (
                id INTEGER PRIMARY KEY AUTOINCREMENT,
                satellite_norad_id TEXT,
                satellite_name TEXT NOT NULL,
                scheduled_start TEXT NOT NULL,
                scheduled_end TEXT NOT NULL,
                observed_start TEXT,
                observed_end TEXT,
                status TEXT NOT NULL DEFAULT 'planned'
                    CHECK (status IN ('planned', 'observing', 'completed', 'skipped')),
                notes TEXT NOT NULL DEFAULT '',
                data_source TEXT NOT NULL DEFAULT 'CelesTrak GP/OMM',
                orbital_epoch TEXT,
                created_at TEXT NOT NULL,
                updated_at TEXT NOT NULL
            )"""
        )
        connection.execute(
            "CREATE INDEX IF NOT EXISTS idx_observations_start ON observations(scheduled_start)"
        )
        connection.execute(
            """CREATE TABLE IF NOT EXISTS observation_assets (
                id INTEGER PRIMARY KEY AUTOINCREMENT,
                observation_id INTEGER NOT NULL REFERENCES observations(id) ON DELETE CASCADE,
                asset_type TEXT NOT NULL CHECK (asset_type IN ('capture', 'satdump_job', 'product')),
                asset_id TEXT NOT NULL,
                relative_path TEXT NOT NULL DEFAULT '',
                created_at TEXT NOT NULL,
                UNIQUE (observation_id, asset_type, asset_id, relative_path)
            )"""
        )
        connection.execute(
            "CREATE INDEX IF NOT EXISTS idx_observation_assets_observation ON observation_assets(observation_id)"
        )


def _row_to_dict(row: sqlite3.Row) -> dict[str, Any]:
    return dict(row)


def create_observation(data_dir: Path, payload: dict[str, Any]) -> dict[str, Any]:
    initialise_database(data_dir)
    name = str(payload.get("satellite_name", "")).strip()
    if not name or len(name) > 200:
        raise ValueError("satellite_name is required and must be at most 200 characters")
    norad_id = str(payload.get("satellite_norad_id", "")).strip() or None
    if norad_id and len(norad_id) > 20:
        raise ValueError("satellite_norad_id must be at most 20 characters")
    start = _normalise_time(payload.get("scheduled_start"), "scheduled_start")
    end = _normalise_time(payload.get("scheduled_end"), "scheduled_end")
    if end <= start:
        raise ValueError("scheduled_end must be after scheduled_start")
    status = str(payload.get("status", "planned"))
    if status not in {"planned", "observing", "completed", "skipped"}:
        raise ValueError("status must be planned, observing, completed, or skipped")
    notes = str(payload.get("notes", ""))
    if len(notes) > 10000:
        raise ValueError("notes must be at most 10,000 characters")
    observed_start = payload.get("observed_start")
    observed_end = payload.get("observed_end")
    if observed_start:
        observed_start = _normalise_time(observed_start, "observed_start")
    if observed_end:
        observed_end = _normalise_time(observed_end, "observed_end")
    now = _utc_now()
    with _database(data_dir) as connection:
        cursor = connection.execute(
            """INSERT INTO observations (
                satellite_norad_id, satellite_name, scheduled_start, scheduled_end,
                observed_start, observed_end, status, notes, data_source, orbital_epoch,
                created_at, updated_at
            ) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)""",
            (
                norad_id, name, start, end, observed_start, observed_end, status, notes,
                str(payload.get("data_source", "CelesTrak GP/OMM"))[:200],
                str(payload.get("orbital_epoch", ""))[:80] or None, now, now,
            ),
        )
        row = connection.execute("SELECT * FROM observations WHERE id = ?", (cursor.lastrowid,)).fetchone()
        return _row_to_dict(row)


def list_observations(data_dir: Path, status: str | None = None, limit: int = 200) -> list[dict[str, Any]]:
    initialise_database(data_dir)
    if status and status not in {"planned", "observing", "completed", "skipped"}:
        raise ValueError("Invalid observation status")
    with _database(data_dir) as connection:
        if status:
            rows = connection.execute(
                "SELECT * FROM observations WHERE status = ? ORDER BY scheduled_start DESC LIMIT ?",
                (status, limit),
            ).fetchall()
        else:
            rows = connection.execute(
                "SELECT * FROM observations ORDER BY scheduled_start DESC LIMIT ?", (limit,)
            ).fetchall()
        return [_row_to_dict(row) for row in rows]


def update_observation(data_dir: Path, observation_id: int, payload: dict[str, Any]) -> dict[str, Any] | None:
    initialise_database(data_dir)
    allowed = {"status", "notes", "observed_start", "observed_end"}
    changes = {key: value for key, value in payload.items() if key in allowed}
    if not changes:
        raise ValueError("Provide at least one supported field: status, notes, observed_start, observed_end")
    if "status" in changes and changes["status"] not in {"planned", "observing", "completed", "skipped"}:
        raise ValueError("Invalid status")
    if "notes" in changes:
        changes["notes"] = str(changes["notes"])
        if len(changes["notes"]) > 10000:
            raise ValueError("notes must be at most 10,000 characters")
    for field in ("observed_start", "observed_end"):
        if field in changes and changes[field] is not None:
            changes[field] = _normalise_time(changes[field], field)
    changes["updated_at"] = _utc_now()
    assignments = ", ".join(f"{field} = ?" for field in changes)
    values = list(changes.values()) + [observation_id]
    with _database(data_dir) as connection:
        connection.execute(f"UPDATE observations SET {assignments} WHERE id = ?", values)
        row = connection.execute("SELECT * FROM observations WHERE id = ?", (observation_id,)).fetchone()
        return _row_to_dict(row) if row else None


def export_observations(data_dir: Path, file_format: str) -> tuple[str, str]:
    records = list_observations(data_dir, limit=10000)
    if file_format == "json":
        return json.dumps(records, indent=2), "application/json"
    if file_format == "csv":
        import csv
        import io

        output = io.StringIO()
        fields = list(records[0]) if records else [
            "id", "satellite_norad_id", "satellite_name", "scheduled_start", "scheduled_end",
            "observed_start", "observed_end", "status", "notes", "data_source",
            "orbital_epoch", "created_at", "updated_at",
        ]
        writer = csv.DictWriter(output, fieldnames=fields)
        writer.writeheader()
        writer.writerows(records)
        return output.getvalue(), "text/csv; charset=utf-8"
    raise ValueError("format must be csv or json")


def link_observation_asset(
    data_dir: Path,
    observation_id: int,
    asset_type: str,
    asset_id: str,
    relative_path: str | None = None,
) -> dict[str, Any] | None:
    """Attach a validated capture, SatDump job, or individual product to a session."""
    import re

    if asset_type not in {"capture", "satdump_job", "product"}:
        raise ValueError("asset_type must be capture, satdump_job, or product")
    identifier = str(asset_id).strip()
    if not re.fullmatch(r"[a-f0-9]{12}", identifier):
        raise ValueError("asset_id must be a 12-character hexadecimal identifier")
    if asset_type == "product":
        path = str(relative_path or "").strip()
        if not path or len(path) > 500 or path.startswith(("/", "\\")) or "\\" in path or any(part in {"", ".", ".."} for part in path.split("/")):
            raise ValueError("product relative_path must be a safe path within the SatDump job output")
        relative_path = path
    else:
        if relative_path is not None:
            raise ValueError("relative_path is only valid for product assets")
        relative_path = ""
    initialise_database(data_dir)
    with _database(data_dir) as connection:
        observation = connection.execute("SELECT id FROM observations WHERE id = ?", (observation_id,)).fetchone()
        if observation is None:
            return None
        connection.execute(
            """INSERT OR IGNORE INTO observation_assets
               (observation_id, asset_type, asset_id, relative_path, created_at)
               VALUES (?, ?, ?, ?, ?)""",
            (observation_id, asset_type, identifier, relative_path, _utc_now()),
        )
        row = connection.execute(
            """SELECT * FROM observation_assets
               WHERE observation_id = ? AND asset_type = ? AND asset_id = ?
                 AND relative_path = ?""",
            (observation_id, asset_type, identifier, relative_path),
        ).fetchone()
        return _row_to_dict(row)


def list_observation_assets(data_dir: Path, observation_id: int) -> list[dict[str, Any]] | None:
    initialise_database(data_dir)
    with _database(data_dir) as connection:
        exists = connection.execute("SELECT id FROM observations WHERE id = ?", (observation_id,)).fetchone()
        if exists is None:
            return None
        rows = connection.execute(
            "SELECT * FROM observation_assets WHERE observation_id = ? ORDER BY created_at, id",
            (observation_id,),
        ).fetchall()
        return [_row_to_dict(row) for row in rows]


def list_all_observation_assets(data_dir: Path) -> list[dict[str, Any]]:
    initialise_database(data_dir)
    with _database(data_dir) as connection:
        rows = connection.execute(
            """SELECT a.*, o.satellite_name
               FROM observation_assets a
               JOIN observations o ON o.id = a.observation_id
               ORDER BY a.created_at DESC, a.id DESC"""
        ).fetchall()
        return [_row_to_dict(row) for row in rows]


def unlink_observation_asset(data_dir: Path, observation_id: int, asset_link_id: int) -> bool:
    initialise_database(data_dir)
    with _database(data_dir) as connection:
        cursor = connection.execute(
            "DELETE FROM observation_assets WHERE id = ? AND observation_id = ?",
            (asset_link_id, observation_id),
        )
        return cursor.rowcount > 0
