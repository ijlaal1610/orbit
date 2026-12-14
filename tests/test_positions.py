from datetime import datetime, timezone

import pytest

from orbit.passes import satellite_positions


def test_satellite_positions_returns_empty_list_for_empty_catalogue():
    assert satellite_positions([]) == []


def test_satellite_positions_rejects_naive_datetime():
    with pytest.raises(ValueError, match="timezone-aware"):
        satellite_positions([], moment=datetime(2026, 12, 14, 12, 0, 0))


def test_satellite_positions_accepts_aware_datetime_with_empty_catalogue():
    moment = datetime(2026, 12, 14, 12, 0, 0, tzinfo=timezone.utc)
    assert satellite_positions([], moment=moment) == []
