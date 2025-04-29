#!/usr/bin/env python3
import argparse
from google.cloud import aiplatform
import json

def ingest(project, region, index_endpoint, jsonl):
    aiplatform.init(project=project, location=region)
    endpoint = aiplatform.MatchingEngineIndexEndpoint(index_endpoint_name=index_endpoint)
    # read and upsert
    with open(jsonl) as f:
        points = [json.loads(line) for line in f]
    vectors = [p["embedding"] for p in points]
    ids = [p["id"] for p in points]
    # Upsert call
    endpoint.upsert(datapoints=list(zip(ids, vectors)))
    print(f"Upserted {len(points)} vectors.")

if __name__ == "__main__":
    p = argparse.ArgumentParser()
    p.add_argument("--project", required=True)
    p.add_argument("--region", required=True)
    p.add_argument("--index_endpoint", required=True)
    p.add_argument("--jsonl", required=True)
    args = p.parse_args()
    ingest(args.project, args.region, args.index_endpoint, args.jsonl)
