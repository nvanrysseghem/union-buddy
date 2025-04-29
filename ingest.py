#!/usr/bin/env python3
import argparse
from google.cloud import storage, aiplatform

def parse_args():
    p = argparse.ArgumentParser(description="Upsert JSON into Matching Engine")
    p.add_argument("--project",   required=True)
    p.add_argument("--region",    required=True)
    p.add_argument("--bucket",    required=True)
    p.add_argument("--object",    required=True)
    p.add_argument("--index-id",  required=True)
    return p.parse_args()

def main():
    args = parse_args()

    # Init clients
    storage_client = storage.Client(project=args.project)
    aiplatform.init(project=args.project, location=args.region)

    # Download JSON from GCS
    blob = storage_client.bucket(args.bucket).blob(args.object)
    data = blob.download_as_text()

    # Upsert into Matching Engine Index
    index_endpoint = aiplatform.MatchingEngineIndexEndpoint(
        index_endpoint_name=f"projects/{args.project}/locations/{args.region}/indexEndpoints/{args.index_id}"
    )
    # TODO: replace the following with real upsert call:
    # index_endpoint.upsert(datapoints=[{"id": args.object, "featureVector": ..., "payload": data}])
    print(f"[Ingest] would upsert '{args.object}' into index '{args.index_id}'")

if __name__ == "__main__":
    main()
