import json
import os
from google.cloud import aiplatform
import argparse

def upsert(json_path: str, project: str, region: str, index_id: str):
    aiplatform.init(project=project, location=region)
    index = aiplatform.MatchingEngineIndex(index_id=index_id)

    with open(json_path) as f:
        data = json.load(f)

    datapoints = []
    for rec in data:
        datapoints.append(
            aiplatform.MatchEngineIndexDatapoint(
                datapoint_id=rec["id"],
                feature_vector=rec["embedding"],
                feature_payload={
                    "text": rec.get("text", ""),
                    **{k: v for k, v in rec.items() if k not in {"id", "embedding", "text"}}
                }
            )
        )

    index.upsert_datapoints(datapoints=datapoints)
    print(f"Upserted {len(datapoints)} datapoints to {index_id}")

if __name__ == "__main__":
    parser = argparse.ArgumentParser()
    parser.add_argument("--json-path", required=True, help="Path to JSON file to upsert")
    args = parser.parse_args()

    upsert(
        json_path=args.json_path,
        project=os.getenv("PROJECT_ID"),
        region=os.getenv("REGION", "us-central1"),
        index_id=os.getenv("INDEX_ID")
    )
