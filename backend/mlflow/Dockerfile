FROM ghcr.io/mlflow/mlflow:v2.19.0

# The base image doesn't bundle Postgres or S3 clients — needed for
# --backend-store-uri postgresql://... and s3://mlflow/ artifact storage.
RUN pip install --no-cache-dir psycopg2-binary boto3

COPY entrypoint.sh /entrypoint.sh
RUN chmod +x /entrypoint.sh
ENTRYPOINT ["/entrypoint.sh"]
