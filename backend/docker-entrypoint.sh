#!/bin/sh
set -e
# Wait for PostgreSQL, create DB if needed, migrate
python -m scripts.init_db
# Public dataset + model (first run only)
if [ ! -f artifacts/model.joblib ]; then
  python -m scripts.fetch_uci
  python -m app.ml.train
fi
# Seed once (idempotent: skipped when users already exist)
python -m scripts.seed
exec uvicorn app.main:app --host 0.0.0.0 --port 8000
