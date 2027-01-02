FROM python:3.11-slim

WORKDIR /app

COPY deploy/mlflow/requirements.txt .

RUN pip install --no-cache-dir -r requirements.txt

EXPOSE 10000

CMD ["mlflow", "server", "--host", "0.0.0.0", "--port", "10000", "--backend-store-uri", "/mlflow/mlflow.db", "--serve-artifacts", "--artifacts-destination", "/mlflow/artifacts"]
