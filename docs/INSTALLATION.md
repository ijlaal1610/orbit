# Installation — Zorin OS / Ubuntu

ORBIT Phase 1 is designed for a regular desktop or laptop. No Raspberry Pi, ESP32, SDR, or motor hardware is required.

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

Edit `.env` and set the actual station coordinates. Leave them blank if the installation location is not yet finalized.

## Run

```bash
uvicorn orbit.api:app --host 127.0.0.1 --port 8000 --reload
```

Open http://127.0.0.1:8000. API documentation is at http://127.0.0.1:8000/api/docs.

## Tests

```bash
pytest
```

## Offline behaviour

After a successful catalogue refresh, cached orbital elements can be used without internet access. Their accuracy degrades with age, particularly for low-Earth-orbit objects. The API reports the catalogue update time; refresh before planning observations whenever possible.
