#!/usr/bin/env python3
import argparse
from google.cloud import aiplatform

def ingest_batch(project: str, region: str, index_name: str, gcs_prefix: str, complete_overwrite: bool):
    """
    Trigger a batch update on a Matching Engine index.

    Args:
        project:           GCP project ID.
        region:            GCP region (e.g. 'us-central1').
        index_name:        Full resource name of the Matching Engine index,
                           e.g. 'projects/PROJECT_ID/locations/REGION/indexes/INDEX_ID'.
        gcs_prefix:        A GCS *directory* URI containing one or more JSONL files
                           with your embeddings, e.g. 'gs://vertex_indexes/' :contentReference[oaicite:0]{index=0}.
        complete_overwrite:
                           If True, replaces the entire index contents; if False,
                           applies your JSONL as a delta (insert/update/delete).
    """
    # Initialize Vertex AI
    aiplatform.init(project=project, location=region)

    # Reference your existing index
    index = aiplatform.MatchingEngineIndex(index_name=index_name)

    # Kick off the batch update
    index.update_embeddings(
        contents_delta_uri=gcs_prefix,
        is_complete_overwrite=complete_overwrite
    )
    mode = "full overwrite" if complete_overwrite else "delta update"
    print(f"✅ Started batch {mode} from {gcs_prefix} into {index_name}")

if __name__ == "__main__":
    parser = argparse.ArgumentParser(
        description="Batch‐update a Matching Engine index from GCS JSONL"
    )
    parser.add_argument("--project",
                        required=True,
                        help="GCP project ID.")
    parser.add_argument("--region",
                        required=True,
                        help="GCP region (e.g. us-central1).")
    parser.add_argument("--index_endpoint",
                        dest="index_name",
                        required=True,
                        help="Full resource name of the Matching Engine index.")
    parser.add_argument("--gcs_prefix",
                        required=True,
                        help="GCS directory URI with JSONL files, e.g. gs://vertex_indexes/") 
    parser.add_argument("--complete_overwrite",
                        action="store_true",
                        help="If set, do a full overwrite instead of a delta update.")
    args = parser.parse_args()

    ingest_batch(
        project=args.project,
        region=args.region,
        index_name=args.index_name,
        gcs_prefix=args.gcs_prefix,
        complete_overwrite=args.complete_overwrite
    )
