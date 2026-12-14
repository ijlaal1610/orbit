from orbit import autonomy


class FakeResponse:
    def __init__(self, payload):
        self.payload = payload

    def raise_for_status(self):
        return None

    def json(self):
        return self.payload


def test_satnogs_sync_imports_only_active_confirmed_downlinks(tmp_path, monkeypatch):
    responses = [
        FakeResponse([
            {"sat_id": "sat-1", "norad_cat_id": 25544, "name": "ISS"},
            {"sat_id": "sat-2", "norad_cat_id": 28654, "name": "NOAA 18"},
        ]),
        FakeResponse([
            {"uuid": "tx-1", "satellite": "sat-1", "alive": True, "unconfirmed": False,
             "downlink_low": 145800000, "downlink_high": 145800000, "mode": "FM",
             "description": "VHF voice RHCP"},
            {"uuid": "tx-2", "satellite": "sat-2", "alive": True, "unconfirmed": True,
             "downlink_low": 137100000, "downlink_high": 137100000, "mode": "APT",
             "description": "unconfirmed APT"},
            {"uuid": "tx-3", "satellite": "sat-2", "alive": False, "unconfirmed": False,
             "downlink_low": 137900000, "downlink_high": 137900000, "mode": "APT",
             "description": "inactive APT"},
        ]),
    ]
    monkeypatch.setattr(autonomy.requests, "get", lambda *args, **kwargs: responses.pop(0))
    result = autonomy.refresh_satnogs_signals(tmp_path)
    assert result["satellite_count"] == 1
    assert result["transmitter_count"] == 1
    catalogue = autonomy.load_signal_catalogue(tmp_path)
    signal = catalogue["satellites"]["25544"][0]
    assert signal["frequency_hz"] == 145800000
    assert signal["modulation"] == "FM"
    assert signal["polarization"] == "RHCP"
    assert "CC BY-SA 4.0" in signal["source"]


def test_signal_catalogue_merges_operator_and_satnogs_entries(tmp_path):
    autonomy.save_signal_catalogue(tmp_path, {"satellites": {"25544": [{
        "frequency_hz": 145900000, "modulation": "BPSK",
        "polarization": "RHCP", "source": "operator verified",
    }]}})
    path = tmp_path / "satnogs_signal_catalogue.json"
    path.write_text('{"satellites":{"25544":[{"frequency_hz":145800000,"modulation":"FM","polarization":"RHCP","source":"SatNOGS"}]}}')
    merged = autonomy.load_signal_catalogue(tmp_path)
    assert len(merged["satellites"]["25544"]) == 2



def test_operator_signal_overrides_matching_community_entry(tmp_path):
    autonomy.save_signal_catalogue(tmp_path, {"satellites": {"25544": [{
        "frequency_hz": 145800000, "modulation": "FM",
        "polarization": "RHCP", "source": "operator correction",
    }]}})
    path = tmp_path / "satnogs_signal_catalogue.json"
    path.write_text('{"satellites":{"25544":[{"frequency_hz":145800000,"modulation":"FM","polarization":"RHCP","source":"SatNOGS"}]}}')
    merged = autonomy.load_signal_catalogue(tmp_path)
    assert merged["satellites"]["25544"][0]["source"] == "operator correction"
