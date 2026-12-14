# Installation — Zorin OS / Ubuntu

ORBIT Phase 2 runs on a regular desktop or laptop. No Raspberry Pi, ESP32, SDR, or motor hardware is required.

## Requirements

- Python 3.10+
- Internet connection for initial package installation and catalogue refresh
- Modern browser
- Linux (Zorin OS / Ubuntu recommended)

## Install

```bash
sudo apt update
sudo apt install -y python3 python3-venv python3-pip git

git clone https://github.com/ijlaal1610/orbit.git
cd orbit

python3 -m venv .venv
source .venv/bin/activate
python -m pip install --upgrade pip
pip install -e ".[dev]"

cp .env.example .env
```

Edit `.env` and set the actual station coordinates. Leave them blank if the installation location is not yet finalized. Set `ORBIT_DATA_DIR` if you want the catalogue cache and SQLite observation database stored outside the project directory; otherwise the default is `./data`.

## Run

```bash
uvicorn orbit.api:app --host 127.0.0.1 --port 8000 --reload
```

Open http://127.0.0.1:8000. API documentation is at http://127.0.0.1:8000/api/docs. The dashboard needs internet access for CesiumJS and map tiles.

## Observation database

On first start, ORBIT creates `observations.sqlite3` inside `ORBIT_DATA_DIR`. Observation sessions, notes, statuses, actual observation times, and source metadata are stored locally. Back up the data directory to preserve both the orbital cache and observation history. Use the dashboard's CSV or JSON export links for portable copies of the observation log.

## Tests

```bash
pytest
```

## Offline behaviour

After a successful catalogue refresh, cached orbital elements and the local observation database can be used without internet access. Orbital element accuracy degrades with age, particularly for low-Earth-orbit objects. Refresh before planning observations whenever possible. The 3D globe itself requires external browser assets and map tiles.
