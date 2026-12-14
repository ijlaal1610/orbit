"""Configuration helpers for the ORBIT service."""

from __future__ import annotations

import os
from dataclasses import dataclass
from pathlib import Path

from dotenv import load_dotenv

load_dotenv()


def _optional_float(name: str) -> float | None:
    raw = os.getenv(name, "").strip()
    return float(raw) if raw else None


@dataclass(frozen=True)
class Settings:
    station_name: str
    latitude: float | None
    longitude: float | None
    elevation_m: float
    data_dir: Path
    catalogue_group: str

    @classmethod
    def from_env(cls) -> "Settings":
        latitude = _optional_float("ORBIT_LATITUDE")
        longitude = _optional_float("ORBIT_LONGITUDE")
        if latitude is not None and not -90 <= latitude <= 90:
            raise ValueError("ORBIT_LATITUDE must be between -90 and 90")
        if longitude is not None and not -180 <= longitude <= 180:
            raise ValueError("ORBIT_LONGITUDE must be between -180 and 180")
        return cls(
            station_name=os.getenv("ORBIT_STATION_NAME", "").strip(),
            latitude=latitude,
            longitude=longitude,
            elevation_m=float(os.getenv("ORBIT_ELEVATION_M", "0")),
            data_dir=Path(os.getenv("ORBIT_DATA_DIR", "./data")),
            catalogue_group=os.getenv("ORBIT_CELESTRAK_GROUP", "stations"),
        )

    @property
    def station_configured(self) -> bool:
        return self.latitude is not None and self.longitude is not None
