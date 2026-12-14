from datetime import datetime, timedelta, timezone
import json

from orbit.catalogue import catalogue_age_seconds, catalogue_is_fresh, catalogue_is_stale


def test_catalogue_age_and_freshness(tmp_path):
    updated = datetime(2026, 12, 14, 12, 0, tzinfo=timezone.utc)
    path = tmp_path / "satellites" / "catalogue.json"
    path.parent.mkdir(parents=True)
    path.write_text(json.dumps({"updated_at": updated.isoformat(), "satellites": []}))
    now = updated + timedelta(hours=2)
    assert catalogue_age_seconds(tmp_path, now) == 7200
    assert catalogue_is_fresh(tmp_path, now=now)
    assert not catalogue_is_stale(tmp_path, now=now)


def test_catalogue_stale_after_refresh_window(tmp_path):
    assert catalogue_is_stale(tmp_path)
    path = tmp_path / "satellites" / "catalogue.json"
    path.parent.mkdir(parents=True)
    path.write_text(json.dumps({"updated_at": "2026-12-12T00:00:00+00:00"}))
    now = datetime(2026, 12, 14, 12, 0, tzinfo=timezone.utc)
    assert catalogue_is_stale(tmp_path, now=now)
    assert not catalogue_is_fresh(tmp_path, now=now)
