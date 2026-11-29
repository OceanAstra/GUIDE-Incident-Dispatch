# Runtime Environment & Prerequisites

## 1. Core Offline Verification (Zero External Packages, Zero API Keys)
- **Python**: CPython `>= 3.10` (tested on Python 3.10–3.13)
- **Dependencies**: Python standard library only (`reproduce_tables.py`, `smoke_test.py`, `run_r26_regression.py`, `measure_latency_and_router.py`).

## 2. Publication Figures & Tables (`generate_paper_assets.py`)
```bash
python3 -m pip install -r requirements.txt
```
Installs `numpy`, `matplotlib`, and `scipy` to regenerate the 300-DPI PDF/PNG figures and LaTeX tables.

## 3. Interactive Web Console (`web_console/`)
- **Backend**: Python `>= 3.10` with `fastapi`, `uvicorn`, and `pydantic`:
  ```bash
  python3 -m pip install -r web_console/backend/requirements.txt
  python3 web_console/backend/server.py
  ```
- **Frontend**: Node.js `>= 18` with npm:
  ```bash
  cd web_console/frontend
  npm install
  npm run dev
  ```
  Then open `http://localhost:5176` in your browser.
