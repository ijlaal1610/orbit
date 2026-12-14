from orbit.config import Settings


def test_station_is_unconfigured_without_coordinates(monkeypatch, tmp_path):
    monkeypatch.setenv("ORBIT_DATA_DIR", str(tmp_path))
    monkeypatch.delenv("ORBIT_LATITUDE", raising=False)
    monkeypatch.delenv("ORBIT_LONGITUDE", raising=False)
    settings = Settings.from_env()
    assert settings.station_configured is False


def test_station_coordinates_are_validated(monkeypatch):
    monkeypatch.setenv("ORBIT_LATITUDE", "91")
    monkeypatch.setenv("ORBIT_LONGITUDE", "77")
    try:
        Settings.from_env()
    except ValueError as exc:
        assert "ORBIT_LATITUDE" in str(exc)
    else:
        raise AssertionError("Expected invalid latitude to raise ValueError")
