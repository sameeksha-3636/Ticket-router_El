
import os
import json
import time
import requests
import pandas as pd

from datetime import datetime, timezone
from evidently import Report
from evidently.presets import DataDriftPreset


API_URL = os.getenv(
    "TICKETROUTER_API_URL",
    "https://ticketrouter-api.onrender.com/api/tickets"
)

REFERENCE_PATH = "reference_monitoring.csv"
REPORT_DIR = "reports"


def build_monitoring_features(
    df,
    text_column=None,
    queue_column="queue"
):
    """Create privacy-safe monitoring features."""

    if text_column:
        text = df[text_column].fillna("").astype(str)
    else:
        text = (
            df["subject"].fillna("").astype(str)
            + " "
            + df["description"].fillna("").astype(str)
        )

    return pd.DataFrame({
        "text_length": text.str.len().astype("float64"),
        "word_count": text.str.split().str.len().astype("float64"),
        "queue": df[queue_column].astype(str)
    })


def fetch_production_tickets(max_attempts=5, retry_delay=15):
    retryable_statuses = {502, 503, 504}
    last_error = None

    for attempt in range(1, max_attempts + 1):
        try:
            response = requests.get(API_URL, timeout=60)
            if response.status_code in retryable_statuses and attempt < max_attempts:
                print(
                    f"API returned HTTP {response.status_code} "
                    f"(attempt {attempt}/{max_attempts}); retrying in {retry_delay}s..."
                )
                time.sleep(retry_delay)
                continue
            response.raise_for_status()
            break
        except (requests.exceptions.Timeout, requests.exceptions.ConnectionError) as exc:
            last_error = exc
            if attempt == max_attempts:
                raise
            print(
                f"API request failed ({exc}) "
                f"(attempt {attempt}/{max_attempts}); retrying in {retry_delay}s..."
            )
            time.sleep(retry_delay)
    else:
        raise last_error or RuntimeError("Failed to reach production tickets API.")

    tickets = response.json().get("tickets", [])

    if not tickets:
        return pd.DataFrame(columns=["subject", "description", "queue"])

    return pd.DataFrame([
        {
            "subject": t.get("subject") or "",
            "description": t.get("description") or "",
            "queue": t.get("predicted_queue")
        }
        for t in tickets
    ])


def run_monitoring():
    os.makedirs(REPORT_DIR, exist_ok=True)

    # Load the privacy-safe baseline artifact.
    # This file is committed to GitHub and requires no DVC access.
    reference = pd.read_csv(REFERENCE_PATH)

    required_columns = {"text_length", "word_count", "queue"}
    if not required_columns.issubset(reference.columns):
        raise ValueError(
            f"Reference dataset missing columns: "
            f"{required_columns - set(reference.columns)}"
        )

    reference["text_length"] = reference["text_length"].astype("float64")
    reference["word_count"] = reference["word_count"].astype("float64")
    reference["queue"] = reference["queue"].astype(str)

    production_raw = fetch_production_tickets()

    if production_raw.empty:
        print(
            "No production tickets available yet "
            "(the Render API returned 0 tickets); skipping drift report."
        )
        return None

    current = build_monitoring_features(production_raw)

    report = Report([DataDriftPreset()])

    snapshot = report.run(
        current_data=current,
        reference_data=reference
    )

    report_data = snapshot.dict()

    dataset_metric = next(
        m for m in report_data["metrics"]
        if m["metric_name"].startswith("DriftedColumnsCount")
    )

    drifted_count = int(dataset_metric["value"]["count"])
    drift_share = float(dataset_metric["value"]["share"])

    features = []

    for metric in report_data["metrics"]:
        if metric["metric_name"].startswith("ValueDrift"):
            score = float(metric["value"])
            threshold = float(metric["config"]["threshold"])

            features.append({
                "feature": metric["config"]["column"],
                "method": metric["config"]["method"],
                "threshold": threshold,
                "drift_score": score,
                "drift_detected": bool(score > threshold)
            })

    status = "DRIFT DETECTED" if drift_share >= 0.5 else "NORMAL"

    output = {
        "timestamp": datetime.now(timezone.utc).isoformat(),
        "status": status,
        "reference_records": len(reference),
        "current_records": len(current),
        "total_columns": len(features),
        "drifted_columns": drifted_count,
        "drift_share": drift_share,
        "features": features
    }

    timestamp = datetime.now(timezone.utc).strftime("%Y%m%d_%H%M%S")

    json_path = f"{REPORT_DIR}/monitoring_status_{timestamp}.json"
    html_path = f"{REPORT_DIR}/drift_report_{timestamp}.html"

    with open(json_path, "w") as f:
        json.dump(output, f, indent=2)

    snapshot.save_html(html_path)

    print(json.dumps(output, indent=2))
    print(f"\nHTML report: {html_path}")
    print(f"JSON report: {json_path}")

    return output


if __name__ == "__main__":
    run_monitoring()
