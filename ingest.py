#!/usr/bin/env python3
import argparse
from google.cloud import aiplatform

def ingest_batch(project: str, region: str, index_name: str, gcs_prefix: str, complete_overwrite: bool):
    """
    Trigger a batch update on a Matching Engine (Vector Search) index.

    Args:
        project:           GCP project ID.
        region:            GCP region (e.g. 'us-central1').
        index_name:        Full resource name of the Matching Engine index,
                           e.g. 'projects/PROJECT_ID/locations/REGION/indexes/INDEX_ID'.
        gcs_prefix:        A GCS *directory* URI containing JSON/CSV/AVRO files,
                           e.g. 'gs://vertex_indexes/'.
        complete_overwrite:
                           If True, replaces the entire index; if False,
                           applies your files as a delta update.
    """
    # Initialize Vertex AI
    aiplatform.init(project=project, location=region)

    # Reference your existing index
    index = aiplatform.MatchingEngineIndex(index_name=index_name)

    # Start the batch update
    operation = index.update_embeddings(
        contents_delta_uri=gcs_prefix,
        is_complete_overwrite=complete_overwrite
    )
    print(f"🚀 Batch update started: {operation.operation.name}")
    # Optionally wait for it to finish:
    # operation.result(timeout=3600)
    # print("✅ Batch update complete.")

if __name__ == "__main__":
    parser = argparse.ArgumentParser(
        description="Batch‐update a Vector Search index from a GCS directory"
    )
    parser.add_argument(
        "--project", required=True, help="GCP project ID."
    )
    parser.add_argument(
        "--region", required=True, help="GCP region (e.g. us-central1)."
    )
    parser.add_argument(
        "--index_endpoint",
        dest="index_name",
        required=True,
        help="Full resource name of the Matching Engine (Vector Search) index."
    )
    parser.add_argument(
        "--gcs_prefix",
        required=True,
        help="GCS directory URI with supported files (e.g. gs://vertex_indexes/)."
    )
    parser.add_argument(
        "--complete_overwrite",
        action="store_true",
        help="If set, do a full overwrite instead of a delta update."
    )
    args = parser.parse_args()

    ingest_batch(
        project=args.project,
        region=args.region,
        index_name=args.index_name,
        gcs_prefix=args.gcs_prefix,
        complete_overwrite=args.complete_overwrite
    )
