#!/usr/bin/env python3
import argparse
import json
from google.cloud import aiplatform

def ingest(project: str, region: str, index_name: str, jsonl: str):
    """
    Initialize AI Platform and upsert datapoints into a Matching Engine index.

    Args:
        project: GCP project ID.
        region: GCP region (e.g., 'us-central1').
        index_name: Full resource name of the Matching Engine index, e.g.
            'projects/PROJECT_ID/locations/REGION/indexes/INDEX_ID'.
        jsonl: Path to the JSONL file with items containing 'id' and 'embedding'.
    """
    # Initialize Vertex AI
    aiplatform.init(project=project, location=region)

    # Reference the index (not an endpoint) for upserting
    index = aiplatform.MatchingEngineIndex(index_name=index_name)

    # Load datapoints
    with open(jsonl, 'r') as f:
        points = [json.loads(line) for line in f]
    ids = [p["id"] for p in points]
    vectors = [p["embedding"] for p in points]

    # Upsert vectors into the index
    index.upsert(datapoints=list(zip(ids, vectors)))
    print(f"Upserted {len(points)} vectors into {index_name}.")

if __name__ == "__main__":
    parser = argparse.ArgumentParser(
        description="Upsert datapoints into a Vertex AI Matching Engine index."
    )
    parser.add_argument(
        "--project", required=True,
        help="GCP project ID."
    )
    parser.add_argument(
        "--region", required=True,
        help="GCP region (e.g., us-central1)."
    )
    parser.add_argument(
        "--index_endpoint", required=True,
        dest="index_name",
        help=(
            "Full resource name of the Matching Engine index, "
            "e.g. 'projects/PROJECT_ID/locations/REGION/indexes/INDEX_ID'."
        )
    )
    parser.add_argument(
        "--jsonl", required=True,
        help="Path to the JSONL file with 'id' and 'embedding' fields."
    )
    args = parser.parse_args()
    ingest(args.project, args.region, args.index_name, args.jsonl)
