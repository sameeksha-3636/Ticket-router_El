"""Idempotently seed the MLflow tracking database from mlflow_seed.json."""

import json
import os
from pathlib import Path

from mlflow.entities import Metric, Param
from mlflow.tracking import MlflowClient

SEED_PATH = Path(os.getenv("MLFLOW_SEED_PATH", "mlflow_seed.json"))
TRACKING_URI = os.getenv("MLFLOW_TRACKING_URI", "sqlite:///mlflow.db")


def seed():
    if not SEED_PATH.exists():
        print(f"No seed file found at {SEED_PATH}; skipping.")
        return

    data = json.loads(SEED_PATH.read_text(encoding="utf-8"))
    client = MlflowClient(tracking_uri=TRACKING_URI)

    for exp_data in data.get("experiments", []):
        name = exp_data["name"]
        runs = exp_data.get("runs", [])
        if name == "Default" and not runs:
            continue

        exp = client.get_experiment_by_name(name)
        if exp is None:
            exp_id = client.create_experiment(name)
            print(f"Created experiment '{name}' (id={exp_id})")
        else:
            exp_id = exp.experiment_id

        existing = client.search_runs([exp_id], max_results=1000)
        existing_orig_ids = {
            r.data.tags.get("original_colab_run_id") for r in existing
        }

        added = 0
        for run_data in runs:
            orig_id = run_data["original_run_id"]
            if orig_id in existing_orig_ids:
                continue

            tags = {
                t["key"]: str(t["value"])
                for t in run_data.get("tags", [])
                if not t["key"].startswith("mlflow.")
                or t["key"] in ("mlflow.runName", "mlflow.source.name", "mlflow.source.type", "mlflow.user")
            }
            tags["original_colab_run_id"] = orig_id
            run_name = run_data.get("name") or tags.get("mlflow.runName") or orig_id[:8]
            tags["mlflow.runName"] = run_name

            created = client.create_run(
                experiment_id=exp_id,
                start_time=run_data.get("start_time"),
                tags=tags,
                run_name=run_name,
            )
            rid = created.info.run_id

            params = [
                Param(p["key"], str(p["value"]))
                for p in run_data.get("params", [])
            ]
            metrics = [
                Metric(
                    m["key"],
                    float(m["value"]),
                    int(m.get("timestamp") or 0),
                    int(m.get("step") or 0),
                )
                for m in run_data.get("metrics", [])
            ]
            if params or metrics:
                client.log_batch(rid, metrics=metrics, params=params)

            status = run_data.get("status", "FINISHED")
            if status not in ("FINISHED", "FAILED", "KILLED"):
                status = "FINISHED"
            client.set_terminated(
                rid,
                status=status,
                end_time=run_data.get("end_time"),
            )
            added += 1

        print(f"Experiment '{name}': seeded {added} new run(s)")


if __name__ == "__main__":
    seed()
