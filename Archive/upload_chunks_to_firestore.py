#!/usr/bin/env python3
"""
Upload contract chunks from JSONL file to Firestore
Reads the output from embed.py and uploads to Firestore for retrieval
"""

import os
import json
import logging
from pathlib import Path
from dotenv import load_dotenv
from google.cloud import firestore
from tqdm import tqdm

# Load environment variables
load_dotenv()

# Configuration
JSONL_PATH = Path(os.getenv("OUTPUT_JSONL", "Stellantis_National_Hourly.jsonl"))
COLLECTION_NAME = os.getenv("FIRESTORE_COLLECTION", "contract_chunks")
BATCH_SIZE = 500  # Firestore batch limit

# Setup logging
logging.basicConfig(
    level=logging.INFO,
    format='[%(asctime)s] %(levelname)s: %(message)s',
    datefmt='%Y-%m-%d %H:%M:%S'
)

def upload_chunks_to_firestore(jsonl_path: Path, collection_name: str = "contract_chunks"):
    """
    Upload chunks from JSONL file to Firestore
    
    Args:
        jsonl_path: Path to JSONL file created by embed.py
        collection_name: Firestore collection name
    """
    db = firestore.Client()
    collection_ref = db.collection(collection_name)
    
    if not jsonl_path.exists():
        raise FileNotFoundError(f"JSONL file not found: {jsonl_path}")
    
    logging.info(f"Reading chunks from: {jsonl_path}")
    
    chunks = []
    with open(jsonl_path, 'r') as f:
        for line in f:
            if line.strip():
                chunks.append(json.loads(line))
    
    total_chunks = len(chunks)
    logging.info(f"Found {total_chunks} chunks to upload")
    
    if total_chunks == 0:
        logging.warning("No chunks found in file!")
        return
    
    # Process in batches
    uploaded_count = 0
    failed_count = 0
    
    for i in tqdm(range(0, total_chunks, BATCH_SIZE), desc="Uploading batches"):
        batch = db.batch()
        batch_chunks = chunks[i:i + BATCH_SIZE]
        
        for chunk in batch_chunks:
            try:
                chunk_id = chunk.get('id')
                if not chunk_id:
                    logging.warning(f"Chunk missing ID, skipping: {chunk}")
                    failed_count += 1
                    continue
                
                # Parse the data field (it's a JSON string)
                data_json = chunk.get('data', '{}')
                data = json.loads(data_json)
                
                # Extract text and metadata
                text = data.get('text', '')
                page = data.get('page', 0)
                heading = data.get('heading', '')
                clauses = data.get('clauses', [])
                
                # Prepare document for Firestore
                doc_data = {
                    'text': text,
                    'metadata': {
                        'page': page,
                        'heading': heading,
                        'clauses': clauses,
                        'chunk_id': chunk_id
                    }
                }
                
                # Add to batch
                doc_ref = collection_ref.document(chunk_id)
                batch.set(doc_ref, doc_data)
                
            except Exception as e:
                logging.error(f"Error processing chunk {chunk.get('id', 'unknown')}: {e}")
                failed_count += 1
        
        try:
            # Commit the batch
            batch.commit()
            uploaded_count += len(batch_chunks) - failed_count
            logging.info(f"Uploaded batch {i//BATCH_SIZE + 1}/{(total_chunks + BATCH_SIZE - 1)//BATCH_SIZE}")
        except Exception as e:
            logging.error(f"Error committing batch: {e}")
            failed_count += len(batch_chunks)
    
    logging.info(f"Upload complete! Successfully uploaded: {uploaded_count}, Failed: {failed_count}")
    
    # Verify a few documents
    logging.info("Verifying upload with sample documents...")
    sample_size = min(3, uploaded_count)
    sample_ids = [chunk['id'] for chunk in chunks[:sample_size] if 'id' in chunk]
    
    for chunk_id in sample_ids:
        doc = collection_ref.document(chunk_id).get()
        if doc.exists:
            logging.info(f"✓ Verified {chunk_id}: {len(doc.to_dict().get('text', ''))} characters")
        else:
            logging.warning(f"✗ Could not verify {chunk_id}")

def main():
    """Main entry point"""
    try:
        # Check if service account credentials are set
        if not os.environ.get('GOOGLE_APPLICATION_CREDENTIALS'):
            logging.warning("GOOGLE_APPLICATION_CREDENTIALS not set. Using default credentials.")
        
        logging.info(f"Starting upload to Firestore collection: {COLLECTION_NAME}")
        upload_chunks_to_firestore(JSONL_PATH, COLLECTION_NAME)
        
    except Exception as e:
        logging.error(f"Upload failed: {e}")
        raise

if __name__ == "__main__":
    main()
