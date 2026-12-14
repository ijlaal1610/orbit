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



def get_observation_intelligence(data_dir: Path, limit: int = 100, now: datetime | None = None) -> dict[str, Any]:
    """Return mission counts and a chronological timeline with non-persistent derived states.

    A planned session past its scheduled end is reported as missed in this view;
    its stored status is deliberately not changed automatically.
    """
    if not 1 <= limit <= 500:
        raise ValueError("limit must be between 1 and 500")
    initialise_database(data_dir)
    current = (now or datetime.now(timezone.utc)).astimezone(timezone.utc)
    current_text = current.isoformat()
    with _database(data_dir) as connection:
        rows = connection.execute(
            "SELECT * FROM observations ORDER BY scheduled_start DESC, id DESC"
        ).fetchall()
        asset_rows = connection.execute(
            "SELECT observation_id, COUNT(*) AS asset_count FROM observation_assets GROUP BY observation_id"
        ).fetchall()

    asset_counts = {row["observation_id"]: row["asset_count"] for row in asset_rows}
    records = [_row_to_dict(row) for row in rows]
    counts = {
        "total": len(records), "planned": 0, "upcoming": 0, "in_window": 0,
        "active": 0, "completed": 0, "missed": 0, "skipped": 0,
        "linked_assets": sum(asset_counts.values()),
    }
    timeline = []
    upcoming_records = []
    for record in records:
        start, end, status = record["scheduled_start"], record["scheduled_end"], record["status"]
        if status == "planned":
            counts["planned"] += 1
            if end < current_text:
                mission_state = "missed"
                counts["missed"] += 1
            elif start > current_text:
                mission_state = "upcoming"
                counts["upcoming"] += 1
                upcoming_records.append(record)
            else:
                mission_state = "in_window"
                counts["in_window"] += 1
        else:
            mission_state = status
            if status == "observing":
                counts["active"] += 1
            elif status == "completed":
                counts["completed"] += 1
            elif status == "skipped":
                counts["skipped"] += 1
        timeline.append({**record, "mission_state": mission_state, "asset_count": asset_counts.get(record["id"], 0)})

    # Select sessions nearest to the present (rather than distant future bookings),
    # then restore chronological order for the UI.
    timeline.sort(
        key=lambda item: abs(
            (datetime.fromisoformat(item["scheduled_start"]) - current).total_seconds()
        )
    )
    timeline = timeline[:limit]
    timeline.sort(key=lambda item: item["scheduled_start"])
    next_observation = min(upcoming_records, key=lambda item: item["scheduled_start"], default=None)
    return {
        "generated_at": current_text,
        "counts": counts,
        "next_observation": next_observation,
        "timeline": timeline,
    }


def create_observations_from_passes(data_dir: Path, selected_passes: list[dict[str, Any]]) -> dict[str, Any]:
    """Create planned sessions from reviewed pass predictions without duplicating them."""
    import re

    if not isinstance(selected_passes, list) or not selected_passes:
        raise ValueError("Select at least one predicted pass")
    if len(selected_passes) > 100:
        raise ValueError("A maximum of 100 passes can be scheduled at once")

    prepared: list[dict[str, Any]] = []
    seen: set[tuple[str, str, str]] = set()
    now = datetime.now(timezone.utc)
    for index, item in enumerate(selected_passes):
        if not isinstance(item, dict):
            raise ValueError(f"Pass {index + 1} must be an object")
        name = str(item.get("name", "")).strip()
        norad_id = str(item.get("norad_id", "")).strip()
        if not name or len(name) > 200:
            raise ValueError(f"Pass {index + 1}: satellite name is required and must be at most 200 characters")
        if not re.fullmatch(r"[0-9]{1,20}", norad_id):
            raise ValueError(f"Pass {index + 1}: a numeric NORAD ID is required")
        start = _normalise_time(item.get("rise"), f"pass {index + 1} rise")
        end = _normalise_time(item.get("set"), f"pass {index + 1} set")
        if end <= start:
            raise ValueError(f"Pass {index + 1}: set time must be after rise time")
        if datetime.fromisoformat(start) <= now:
            raise ValueError(f"Pass {index + 1}: only upcoming passes can be scheduled")
        key = (norad_id, start, end)
        if key in seen:
            continue
        seen.add(key)
        peak = item.get("culmination")
        peak_text = _normalise_time(peak, f"pass {index + 1} culmination") if peak else ""
        if peak_text and not start <= peak_text <= end:
            raise ValueError(f"Pass {index + 1}: culmination must fall between rise and set")
        elevation = item.get("minimum_elevation_deg", 10)
        try:
            elevation = float(elevation)
        except (TypeError, ValueError) as exc:
            raise ValueError(f"Pass {index + 1}: minimum elevation must be numeric") from exc
        if not 0 <= elevation <= 90:
            raise ValueError(f"Pass {index + 1}: minimum elevation must be between 0 and 90")
        epoch = str(item.get("orbital_epoch", ""))[:80] or None
        notes = f"Automatically scheduled from reviewed pass prediction. Peak: {peak_text or 'not supplied'}. Minimum elevation: {elevation:g}°."
        prepared.append({
            "satellite_name": name,
            "satellite_norad_id": norad_id,
            "scheduled_start": start,
            "scheduled_end": end,
            "notes": notes,
            "data_source": "CelesTrak GP/OMM",
            "orbital_epoch": epoch,
        })

    initialise_database(data_dir)
    created: list[dict[str, Any]] = []
    duplicates: list[dict[str, Any]] = []
    with _database(data_dir) as connection:
        connection.execute("BEGIN IMMEDIATE")
        for payload in prepared:
            key = (payload["satellite_norad_id"], payload["scheduled_start"], payload["scheduled_end"])
            existing = connection.execute(
                """SELECT * FROM observations
                   WHERE satellite_norad_id = ? AND scheduled_start = ? AND scheduled_end = ?
                   ORDER BY id LIMIT 1""",
                key,
            ).fetchone()
            if existing:
                duplicates.append(_row_to_dict(existing))
                continue
            timestamp = _utc_now()
            cursor = connection.execute(
                """INSERT INTO observations (
                    satellite_norad_id, satellite_name, scheduled_start, scheduled_end,
                    status, notes, data_source, orbital_epoch, created_at, updated_at
                ) VALUES (?, ?, ?, ?, 'planned', ?, ?, ?, ?, ?)""",
                (
                    payload["satellite_norad_id"], payload["satellite_name"],
                    payload["scheduled_start"], payload["scheduled_end"], payload["notes"],
                    payload["data_source"], payload["orbital_epoch"], timestamp, timestamp,
                ),
            )
            row = connection.execute("SELECT * FROM observations WHERE id = ?", (cursor.lastrowid,)).fetchone()
            created.append(_row_to_dict(row))
    return {"created": created, "duplicates": duplicates}
