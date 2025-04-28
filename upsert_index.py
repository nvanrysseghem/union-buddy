#!/usr/bin/env python3
import os
import json
from google.cloud import aiplatform
import argparse

def upsert(json_path: str, project: str, region: str, index_id: str):
    # Initialize Vertex AI
    aiplatform.init(project=project, location=region)
    index = aiplatform.MatchingEngineIndex(index_id=index_id)

    # Load your JSON (array of records)
    with open(json_path, 'r') as f:
        data = json.load(f)

    datapoints = []
    for rec in data:
        # rec["data"] might itself be a JSON‐string if you wrapped payload in an inner field
        # Adjust this if your JSON structure is different
        payload = {}
        if "text" in rec:
            payload["text"] = rec["text"]
        # copy any other metadata fields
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
        help="Path to the JSON file from GCS to upsert"
    )
    args = parser.parse_args()

    upsert(
        json_path=args.json_path,
        project=os.getenv("PROJECT_ID"),
        region=os.getenv("REGION", "us-central1"),
        index_id=os.getenv("INDEX_ID")
    )
