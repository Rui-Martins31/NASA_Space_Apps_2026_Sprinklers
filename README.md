# NASA Space Apps 2026 – Sprinklers

Harmonized burning calendar (MODIS + VIIRS FIRMS).

## Architecture
Colab (processes, via Drive) → `metrics/` on Drive → backend (Flask) → frontend.
The data is not in Git: see [data/README.md](data/README.md).

## Quick start
Two terminals:

```bash
# 1. backend (Flask, 127.0.0.1:8080) — with mock data
cd backend
python3 -m venv .venv && .venv/bin/pip install -r requirements.txt
.venv/bin/python main.py                    # mock data (test/mock_data/)
# DATABASE_URL='...' .venv/bin/python main.py  # real data from the hosted database (TiDB)

# 2. frontend (Vite, http://localhost:5173) — proxies /api to the backend
cd frontend
npm install
npm run dev
```

API contract: [spec/api/frontend-backend.md](spec/api/frontend-backend.md).
Real data from the Drive: see [data/README.md](data/README.md).

Running without paid subscriptions, measurements and local publishing: [data/OPERACAO_GRATUITA.md](data/OPERACAO_GRATUITA.md).
