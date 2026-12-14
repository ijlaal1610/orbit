from datetime import datetime, timedelta, timezone

import pytest

from orbit.segments import SegmentPlanError, plan_capture_segments


def test_segment_plan_splits_long_pass_into_contiguous_bounded_segments():
    start = datetime(2026, 12, 14, 10, tzinfo=timezone.utc)
    plan = plan_capture_segments(
        start, start + timedelta(seconds=1000), 250_000,
        maximum_duration_seconds=480,
    )
    assert [item["duration_seconds"] for item in plan] == [480.0, 480.0, 40.0]
    assert [item["index"] for item in plan] == [0, 1, 2]
    assert plan[0]["retune_required_before"] is False
    assert plan[1]["retune_required_before"] is True
    assert all(item["estimated_bytes"] <= 256 * 1024 * 1024 for item in plan)
    assert all(item["partial"] for item in plan)
    assert plan[0]["end_at"] == plan[1]["start_at"]
    assert plan[1]["end_at"] == plan[2]["start_at"]
    assert plan[-1]["end_at"] == (start + timedelta(seconds=1000)).isoformat()


def test_segment_plan_uses_byte_cap_when_it_is_more_restrictive():
    start = datetime(2026, 12, 14, 10, tzinfo=timezone.utc)
    plan = plan_capture_segments(
        start, start + timedelta(seconds=20), 1_000,
        maximum_duration_seconds=20, maximum_bytes=10_000,
    )
    assert [item["duration_seconds"] for item in plan] == [5.0, 5.0, 5.0, 5.0]
    assert all(item["estimated_bytes"] == 10_000 for item in plan)


def test_segment_plan_normalizes_timezones_to_utc():
    start = datetime(2026, 12, 14, 15, 30, tzinfo=timezone(timedelta(hours=5, minutes=30)))
    plan = plan_capture_segments(start, start + timedelta(seconds=2), 250_000)
    assert plan[0]["start_at"] == "2026-12-14T10:00:00+00:00"


@pytest.mark.parametrize("start,end", [
    (datetime(2026, 12, 14), datetime(2026, 12, 14, 1)),
    (datetime(2026, 12, 14, tzinfo=timezone.utc), datetime(2026, 12, 14, tzinfo=timezone.utc)),
    (datetime(2026, 12, 14, tzinfo=timezone.utc), datetime(2026, 12, 13, tzinfo=timezone.utc)),
])
def test_segment_plan_rejects_invalid_time_windows(start, end):
    with pytest.raises(SegmentPlanError):
        plan_capture_segments(start, end, 250_000)


def test_segment_plan_rejects_invalid_receiver_settings():
    start = datetime(2026, 12, 14, tzinfo=timezone.utc)
    end = start + timedelta(seconds=5)
    with pytest.raises(SegmentPlanError, match="sample_rate"):
        plan_capture_segments(start, end, 0)
    with pytest.raises(SegmentPlanError, match="less than one second"):
        plan_capture_segments(start, end, 10_000, maximum_bytes=1)
    with pytest.raises(SegmentPlanError, match="exceeding the limit"):
        plan_capture_segments(start, start + timedelta(seconds=100), 1_000,
                              maximum_duration_seconds=1, maximum_segments=10)
