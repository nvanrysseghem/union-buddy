
import json
import os
import logging
from google.cloud import firestore
from tqdm import tqdm

# CONFIGURATION
PROJECT_ID = "animated-spider-427401-f6"
JSONL_PATH = "Stellantis_National_Hourly.jsonl"
COLLECTION_NAME = "document_chunks"

def load_chunks(jsonl_path):
    with open(jsonl_path, "r", encoding="utf-8") as f:
        for line in f:
            yield json.loads(line.strip())

def upload_chunks_to_firestore(jsonl_path, collection_name, project_id):
    logging.info(f"Connecting to Firestore for project: {project_id}")
    db = firestore.Client(project=project_id)
    collection_ref = db.collection(collection_name)

    logging.info(f"Uploading chunks to Firestore collection: {collection_name}")
    for chunk in tqdm(load_chunks(jsonl_path), desc="Uploading"):
        chunk_id = chunk.get("id") or chunk.get("chunk_id") or chunk.get("chunkId")
        if not chunk_id:
            logging.warning("Skipping chunk with no ID.")
            continue
        doc_ref = collection_ref.document(chunk_id)
        doc_ref.set(chunk)

    logging.info("✅ All chunks uploaded successfully.")

if __name__ == "__main__":
    logging.basicConfig(level=logging.INFO)
    if not os.path.exists(JSONL_PATH):
        logging.error(f"File not found: {JSONL_PATH}")
    else:
        upload_chunks_to_firestore(JSONL_PATH, COLLECTION_NAME, PROJECT_ID)
