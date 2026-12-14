"""Deterministic planning for bounded receive-only pass segments.

This module plans file-size-safe, contiguous recording windows. It does not start
hardware, guarantee gap-free RF coverage, or claim that a retune has zero downtime.
"""
from __future__ import annotations

import math
from datetime import datetime, timedelta, timezone
from typing import Any

from orbit.sdr import MAX_CAPTURE_BYTES


class SegmentPlanError(ValueError):
    """Invalid pass window or receiver settings."""


def plan_capture_segments(
    pass_start: datetime,
    pass_end: datetime,
    sample_rate: int,
    *,
    maximum_duration_seconds: int = 480,
    maximum_bytes: int = MAX_CAPTURE_BYTES,
    bytes_per_complex_sample: int = 2,
    maximum_segments: int = 10_000,
) -> list[dict[str, Any]]:
    """Return an ordered, contiguous segment plan bounded by duration and bytes.

    Times must be timezone-aware. Segment windows are half-open [start, end).
    The plan has no intentional overlap; real hardware may introduce retune gaps,
    which must be measured and recorded by the eventual execution coordinator.
    """
    if pass_start.tzinfo is None or pass_start.utcoffset() is None:
        raise SegmentPlanError("pass_start must be timezone-aware")
    if pass_end.tzinfo is None or pass_end.utcoffset() is None:
        raise SegmentPlanError("pass_end must be timezone-aware")
    start = pass_start.astimezone(timezone.utc)
    end = pass_end.astimezone(timezone.utc)
    if end <= start:
        raise SegmentPlanError("pass_end must be later than pass_start")
    if isinstance(sample_rate, bool) or not isinstance(sample_rate, int) or sample_rate <= 0:
        raise SegmentPlanError("sample_rate must be a positive integer")
    if isinstance(maximum_duration_seconds, bool) or not isinstance(maximum_duration_seconds, int) or maximum_duration_seconds <= 0:
        raise SegmentPlanError("maximum_duration_seconds must be a positive integer")
    if isinstance(maximum_bytes, bool) or not isinstance(maximum_bytes, int) or maximum_bytes <= 0:
        raise SegmentPlanError("maximum_bytes must be a positive integer")
    if isinstance(bytes_per_complex_sample, bool) or not isinstance(bytes_per_complex_sample, int) or bytes_per_complex_sample <= 0:
        raise SegmentPlanError("bytes_per_complex_sample must be a positive integer")
    if isinstance(maximum_segments, bool) or not isinstance(maximum_segments, int) or maximum_segments <= 0:
        raise SegmentPlanError("maximum_segments must be a positive integer")

    byte_limited_seconds = maximum_bytes // (sample_rate * bytes_per_complex_sample)
    segment_limit = min(maximum_duration_seconds, byte_limited_seconds)
    if segment_limit < 1:
        raise SegmentPlanError("Receiver settings allow less than one second per segment")

    total_seconds = (end - start).total_seconds()
    segment_count = math.ceil(total_seconds / segment_limit)
    if segment_count > maximum_segments:
        raise SegmentPlanError(
            f"Pass requires {segment_count} segments, exceeding the limit of {maximum_segments}"
        )

    segments: list[dict[str, Any]] = []
    cursor = start
    for index in range(segment_count):
        segment_end = min(end, cursor + timedelta(seconds=segment_limit))
        duration = (segment_end - cursor).total_seconds()
        estimated_bytes = math.ceil(duration * sample_rate * bytes_per_complex_sample)
        if estimated_bytes > maximum_bytes:
            raise SegmentPlanError("Calculated segment exceeds the configured byte limit")
        segments.append({
            "index": index,
            "start_at": cursor.isoformat(),
            "end_at": segment_end.isoformat(),
            "duration_seconds": duration,
            "sample_rate": sample_rate,
            "estimated_bytes": estimated_bytes,
            "status": "planned",
            "partial": segment_count > 1,
            "gap_before_seconds": 0.0,
            "retune_required_before": index > 0,
        })
        cursor = segment_end

    return segments
