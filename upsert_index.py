#!/usr/bin/env python3
import os
import json
from google.cloud import aiplatform
import argparse

def upsert(jsonl_path: str, project: str, region: str, index_id: str):
    # Initialize Vertex AI
    aiplatform.init(project=project, location=region)
    index = aiplatform.MatchingEngineIndex(index_id=index_id)

    # Load JSONL: one JSON object per line
    data = []
    with open(jsonl_path, 'r') as f:
        for line in f:
            line = line.strip()
            if not line:
                continue
            try:
                record = json.loads(line)
                data.append(record)
            except json.JSONDecodeError as e:
                print(f"Warning: skipped invalid JSON line: {e}")

    datapoints = []
    for rec in data:
        # Build payload: include text and any other metadata
        payload = {}
        if "text" in rec:
            payload["text"] = rec["text"]
        for k, v in rec.items():
            if k not in ("id", "embedding", "text"):
                payload[k] = v

        datapoints.append(
            aiplatform.MatchEngineIndexDatapoint(
                datapoint_id=rec["id"],
                feature_vector=rec["embedding"],
                feature_payload=payload
            )
        )

    # Upsert them
    index.upsert_datapoints(datapoints=datapoints)
    print(f"Upserted {len(datapoints)} datapoints to index {index_id}")

if __name__ == "__main__":
    parser = argparse.ArgumentParser()
    parser.add_argument(
        "--json-path",
        required=True,
        help="Path to the JSONL file from GCS to upsert"
    )
    args = parser.parse_args()

    upsert(
        jsonl_path=args.json_path,
        project=os.getenv("PROJECT_ID"),
        region=os.getenv("REGION", "us-central1"),
        index_id=os.getenv("INDEX_ID")
    )
