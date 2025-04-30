from google.cloud.aiplatform_v1.types import IndexDatapoint
``` :contentReference[oaicite:0]{index=0}

With that one-line swap, the rest of the code you already have will work unchanged:

```python
#!/usr/bin/env python3
import argparse
import json
from google.cloud import aiplatform, storage
from google.cloud.aiplatform_v1.types import IndexDatapoint

def download_jsonl(gcs_uri: str, dst: str) -> str:
    client = storage.Client()
    bucket_name, blob_path = gcs_uri[len("gs://"):].split("/", 1)
    bucket = client.bucket(bucket_name)
    blob = bucket.blob(blob_path)
    blob.download_to_filename(dst)
    return dst

def ingest(project: str, region: str, index_name: str, jsonl_path: str):
    if jsonl_path.startswith("gs://"):
        local_path = "/tmp/data.jsonl"
        print(f"Downloading JSONL from {jsonl_path} to {local_path}")
        jsonl_path = download_jsonl(jsonl_path, local_path)

    aiplatform.init(project=project, location=region)
    index = aiplatform.MatchingEngineIndex(index_name=index_name)

    with open(jsonl_path, 'r') as f:
        points = [json.loads(line) for line in f]

    datapoint_objs = [
        IndexDatapoint(datapoint_id=p['id'], feature_vector=p['embedding'])
        for p in points
    ]

    index.upsert_datapoints(datapoints=datapoint_objs)
    print(f"Upserted {len(datapoint_objs)} vectors into {index_name}.")

if __name__ == "__main__":
    parser = argparse.ArgumentParser(
        description="Ingest vectors into a Matching Engine index."
    )
    parser.add_argument("--project", required=True, help="GCP project ID.")
    parser.add_argument("--region", required=True, help="GCP region (e.g., us-central1).")
    parser.add_argument(
        "--index_endpoint", dest="index_name", required=True,
        help="Full resource name of the Matching Engine index."
    )
    parser.add_argument(
        "--jsonl", required=True,
        help="Path (local or gs://) to a JSONL file with 'id' and 'embedding'."
    )
    args = parser.parse_args()
    ingest(args.project, args.region, args.index_name, args.jsonl)
