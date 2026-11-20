#!/bin/sh
# PG_PASSWORD contains characters (e.g. '@') that aren't valid unescaped in
# a URL's userinfo segment — same issue as backend/core/config.py's
# database_url, fixed the same way (encode in Python, not raw shell/compose
# string substitution, which is why this isn't just a `command:` override
# in docker-compose.yml).
set -e
ENCODED_PASSWORD=$(python3 -c "from urllib.parse import quote_plus; import os; print(quote_plus(os.environ['PG_PASSWORD']))")

exec mlflow server \
  --host 0.0.0.0 --port 5000 \
  --backend-store-uri "postgresql://${PG_USER}:${ENCODED_PASSWORD}@postgres_db:5432/mlflow" \
  --artifacts-destination s3://mlflow/ \
  --serve-artifacts
