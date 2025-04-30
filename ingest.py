#!/usr/bin/env python3
import argparse
import json
from google.cloud import aiplatform, storage

def download_jsonl(gcs_uri: str, dst: str) -> str:
    """
    Download a JSONL file from Google Cloud Storage to a local path.

    Args:
        gcs_uri: GCS URI, e.g. "gs://bucket_name/path/to/file.jsonl".
        dst: Local destination file path.

    Returns:
        The local file path where the JSONL was downloaded.
    """
    client = storage.Client()
    # Remove "gs://" and split into bucket and blob path
    _, path = gcs_uri.split("gs://", 1)
    bucket_name, blob_path = path.split("/", 1)
    bucket = client.bucket(bucket_name)
    blob = bucket.blob(blob_path)
    blob.download_to_filename(dst)
    return dst


def ingest(project: str, region: str, index_name: str, jsonl_path: str):
    """
    Initialize Vertex AI and upsert datapoints into a Matching Engine index.

    Args:
        project: GCP project ID.
        region: GCP region (e.g., 'us-central1').
        index_name: Full resource name of the Matching Engine index, e.g.
            'projects/PROJECT_ID/locations/REGION/indexes/INDEX_ID'.
        jsonl_path: Local path or GCS URI to the JSONL file with 'id' and 'embedding'.
    """
    # Download JSONL if it's a GCS URI
    if jsonl_path.startswith("gs://"):
        local_path = "/tmp/data.jsonl"
        print(f"Downloading JSONL from {jsonl_path} to {local_path}")
        jsonl_path = download_jsonl(jsonl_path, local_path)

    # Initialize Vertex AI
    aiplatform.init(project=project, location=region)

    # Reference the Matching Engine index for upserting
    index = aiplatform.MatchingEngineIndex(index_name=index_name)

    # Load datapoints from the JSONL file
    with open(jsonl_path, 'r') as f:
        points = [json.loads(line) for line in f]
    ids = [p['id'] for p in points]
    vectors = [p['embedding'] for p in points]

    # Upsert vectors into the index
    index.upsert_datapoints(datapoints=list(zip(ids, vectors)))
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
        help="GCP region, e.g. us-central1."
    )
    parser.add_argument(
        "--index_endpoint", dest="index_name", required=True,
        help=(
            "Full resource name of the Matching Engine index, "
            "e.g. 'projects/PROJECT_ID/locations/REGION/indexes/INDEX_ID'."
        )
    )
    parser.add_argument(
        "--jsonl", required=True,
        help="Local path or GCS URI to the JSONL file with 'id' and 'embedding'."
    )
    args = parser.parse_args()
    ingest(args.project, args.region, args.index_name, args.jsonl)
