#!/usr/bin/env pyth on3
import argparse
import os
import json
from google.cloud import aiplatform
from google.cloud import storage

def convert_jsonl_to_vertex_format(source_path, target_path=None):
    """
    Convert a JSONL file with 3072-dimensional embeddings to the correct format for Vector Search.
    
    Args:
        source_path: Path to the source JSONL file
        target_path: Path to the output file (defaults to source_path with _vertex suffix)
    """
    if target_path is None:
        # Create default target path
        base, ext = os.path.splitext(source_path)
        target_path = f"{base}_vertex{ext}"
    
    print(f"Converting {source_path} to Vector Search format at {target_path}")
    
    with open(source_path, 'r') as infile, open(target_path, 'w') as outfile:
        line_count = 0
        valid_count = 0
        
        for line in infile:
            line_count += 1
            try:
                data = json.loads(line.strip())
                
                # Check for required fields
                if 'id' not in data or 'embedding' not in data:
                    print(f"Line {line_count}: Missing required fields (id, embedding)")
                    continue
                
                # Check embedding dimensions
                embedding = data['embedding']
                if len(embedding) != 3072:
                    print(f"Line {line_count}: Expected 3072 dimensions, got {len(embedding)}")
                
                # Create Vertex AI format
                vertex_data = {
                    "id": data['id'],
                    "embedding": embedding
                }
                
                # Add optional text field if available
                if 'text' in data:
                    vertex_data['text'] = data['text']
                elif 'data' in data:
                    # Try to extract text from the data field
                    try:
                        data_obj = json.loads(data['data'])
                        if 'text' in data_obj:
                            vertex_data['text'] = data_obj['text']
                    except:
                        pass
                
                # Write to output file
                outfile.write(json.dumps(vertex_data) + '\n')
                valid_count += 1
                
            except json.JSONDecodeError:
                print(f"Line {line_count}: Invalid JSON")
            except Exception as e:
                print(f"Line {line_count}: Error - {str(e)}")
    
    print(f"Conversion complete! Processed {line_count} lines, wrote {valid_count} valid records.")
    return target_path

def upload_to_gcs(local_file, bucket_name, destination_blob_name=None):
    """Upload a file to Google Cloud Storage"""
    if destination_blob_name is None:
        destination_blob_name = os.path.basename(local_file)
    
    storage_client = storage.Client()
    bucket = storage_client.bucket(bucket_name)
    blob = bucket.blob(destination_blob_name)
    
    print(f"Uploading {local_file} to gs://{bucket_name}/{destination_blob_name}")
    blob.upload_from_filename(local_file)
    print(f"File {local_file} uploaded to gs://{bucket_name}/{destination_blob_name}")
    
    return f"gs://{bucket_name}/{destination_blob_name}"

def ingest_batch(project: str, region: str, index_name: str, gcs_prefix: str, complete_overwrite: bool, local_file: str = None):
    """
    Trigger a batch update on a Vertex AI Vector Search index.

    Args:
        project:           GCP project ID.
        region:            GCP region (e.g. 'us-central1').
        index_name:        Full resource name of the index, e.g.
                           'projects/…/locations/us-central1/indexes/…'.
        gcs_prefix:        GCS directory URI containing your .json/.csv/.avro files,
                           e.g. 'gs://vertex_indexes/'.
        complete_overwrite:
                           If True, replaces the entire index; if False,
                           applies this as a delta update.
        local_file:        Optional local JSONL file to process and upload
    """
    # Convert local file if provided
    if local_file and os.path.exists(local_file):
        # Check if this is a GCS path or a local file
        if gcs_prefix.startswith('gs://'):
            # Parse bucket and path
            bucket_name = gcs_prefix.split('/')[2]
            prefix_path = '/'.join(gcs_prefix.split('/')[3:])
            
            # Convert the file
            converted_file = convert_jsonl_to_vertex_format(local_file)
            
            # Upload to GCS
            destination_blob = f"{prefix_path}/{os.path.basename(converted_file)}"
            gcs_path = upload_to_gcs(converted_file, bucket_name, destination_blob)
            
            # Update gcs_prefix to point to the specific file
            gcs_prefix = gcs_path
    
    # Initialize the SDK
    aiplatform.init(project=project, location=region)

    # Reference your existing index
    index = aiplatform.MatchingEngineIndex(index_name=index_name)
    
    print(f"Starting batch update on index {index_name}")
    print(f"Using data from: {gcs_prefix}")
    print(f"Complete overwrite: {complete_overwrite}")

    # Perform the batch update (this will print the LRO ID and wait)
    index.update_embeddings(
        contents_delta_uri=gcs_prefix,
        is_complete_overwrite=complete_overwrite
    )

    # Once update_embeddings returns, the operation is done
    print("✅ Batch update complete.")

if __name__ == "__main__":
    parser = argparse.ArgumentParser(
        description="Batch‐update a Vector Search index from a GCS directory"
    )
    parser.add_argument("--project",        required=True, help="GCP project ID.")
    parser.add_argument("--region",         required=True, help="GCP region (e.g. us-central1).")
    parser.add_argument(
        "--index_endpoint",
        dest="index_name",
        required=True,
        help="Full resource name of the index."
    )
    parser.add_argument(
        "--gcs_prefix",
        required=True,
        help="GCS directory URI (e.g. gs://vertex_indexes/)."
    )
    parser.add_argument(
        "--complete_overwrite",
        action="store_true",
        help="If set, do a full overwrite instead of a delta update."
    )
    parser.add_argument(
        "--local_file",
        help="Local JSONL file to process and upload."
    )
    args = parser.parse_args()

    ingest_batch(
        project=args.project,
        region=args.region,
        index_name=args.index_name,
        gcs_prefix=args.gcs_prefix,
        complete_overwrite=args.complete_overwrite,
        local_file=args.local_file
    )
