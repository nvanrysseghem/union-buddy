import argparse
from google.cloud import aiplatform
import openai
import json
import os

def upsert_json(bucket, index_endpoint, deployed_index, project, region):
    # your ingest logic here...
    pass

if __name__ == "__main__":
    p = argparse.ArgumentParser()
    p.add_argument("--project", required=True)
    p.add_argument("--region", required=True)
    p.add_argument("--bucket", required=True)
    p.add_argument("--index-endpoint", required=True)
    p.add_argument("--deployed-index", required=True)
    args = p.parse_args()

    openai.api_key = os.getenv("OPENAI_API_KEY")
    aiplatform.init(project=args.project, location=args.region)
    upsert_json(
        bucket=args.bucket,
        index_endpoint=args.index_endpoint,
        deployed_index=args.deployed_index,
        project=args.project,
        region=args.region,
    )
