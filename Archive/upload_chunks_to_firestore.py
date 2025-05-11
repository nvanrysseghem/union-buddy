#!/usr/bin/env python3
"""
Upload contract chunks from JSONL file to Firestore, optimized for 3072-dimensional embeddings
Reads the output from embed.py and uploads to Firestore for retrieval
Includes database creation functionality
"""

import os
import json
import logging
import time
from pathlib import Path
from dotenv import load_dotenv
from google.cloud import firestore
from google.api_core.exceptions import NotFound, PermissionDenied, Forbidden
from tqdm import tqdm
import hashlib
import subprocess

# Load environment variables
load_dotenv()

# Configuration
JSONL_PATH = Path(os.getenv("OUTPUT_JSONL", "Stellantis_National_Hourly.jsonl"))
COLLECTION_NAME = os.getenv("FIRESTORE_COLLECTION", "contract_chunks")
DATABASE_ID = os.getenv("FIRESTORE_DATABASE_ID", "(default)")
PROJECT_ID = os.getenv("GOOGLE_CLOUD_PROJECT", "animated-spider-427401-f6")
# This is critical - use separate documents for 3072-dimensional embeddings
STORE_EMBEDDINGS_SEPARATELY = True
# Other settings
MAX_RETRIES = int(os.getenv("MAX_RETRIES", 3))
RETRY_DELAY = float(os.getenv("RETRY_DELAY", 2))
NEIGHBOR_COUNT = int(os.getenv("NEIGHBOR_COUNT", 15))
DATABASE_LOCATION = os.getenv("DATABASE_LOCATION", "us-central1")

# Setup logging
logging.basicConfig(
    level=logging.INFO,
    format='[%(asctime)s] %(levelname)s: %(message)s',
    datefmt='%Y-%m-%d %H:%M:%S'
)

def create_firestore_database(project_id, database_id, location=DATABASE_LOCATION):
    """Create a Firestore database using gcloud command line tool if it doesn't exist"""
    try:
        # Check if database exists by trying to initialize client
        try:
            db = firestore.Client(project=project_id, database=database_id)
            # Try a simple operation to verify database exists
            db.collection('test').document('test').get()
            logging.info(f"Database {database_id} already exists and is accessible in project {project_id}")
            return True
        except (NotFound, PermissionDenied, Forbidden) as e:
            # Database likely doesn't exist or user doesn't have access
            logging.info(f"Database not found or not accessible: {e}")
            
        # Use gcloud to create the database
        logging.info(f"Creating database {database_id} in project {project_id}...")
        cmd = [
            "gcloud", "firestore", "databases", "create", 
            "--project", project_id,
            "--location", location,
            "--database", database_id
        ]
        
        result = subprocess.run(cmd, capture_output=True, text=True)
        
        if result.returncode == 0:
            logging.info(f"Successfully created database {database_id}")
            return True
        else:
            logging.error(f"Failed to create database: {result.stderr}")
            # Try alternative approach if gcloud command fails
            raise Exception(f"gcloud command failed: {result.stderr}")
            
    except Exception as e:
        logging.error(f"Failed to create database: {e}")
        logging.info("You may need to create the database manually through the GCP Console.")
        logging.info("Visit https://console.cloud.google.com/firestore/databases to create a database.")
        logging.info(f"Make sure to create a database with ID '{database_id}' in project '{project_id}'")
        raise

def process_chunk(db, collection_ref, chunk):
    """Process a single chunk and upload it to Firestore with separate embedding storage"""
    try:
        # Get chunk ID or create one
        chunk_id = chunk.get('id')
        if not chunk_id:
            content_hash = hashlib.md5(json.dumps(chunk).encode()).hexdigest()
            chunk_id = f"chunk-hash-{content_hash[:10]}"
        
        # Parse the data field (it's a JSON string)
        data_json = chunk.get('data', '{}')
        try:
            data = json.loads(data_json)
        except json.JSONDecodeError:
            data = {}
        
        # Extract metadata
        text = data.get('text', '')
        page = data.get('page', 0)
        heading = data.get('heading', '')
        clauses = data.get('clauses', [])
        topics = data.get('topics', [])
        article = data.get('article', '')
        dates = data.get('dates', [])
        
        # Get the embedding
        embedding = chunk.get('embedding')
        embedding_dimensions = len(embedding) if embedding else 0
        
        # Extract additional metadata
        relevance_score = data.get('relevance_score', 0)
        topic_count = data.get('topic_count', 0)
        
        # Prepare document without embedding
        doc_data = {
            'text': text,
            'metadata': {
                'page': page,
                'heading': heading,
                'clauses': clauses,
                'chunk_id': chunk_id,
                'topics': topics,
                'article': article,
                'dates': dates,
                'has_embedding': embedding is not None,
                'char_length': len(text),
                'model': 'text-embedding-3-large',
                'embedding_dimensions': embedding_dimensions,
                'timestamp': firestore.SERVER_TIMESTAMP,
                'relevance_score': relevance_score,
                'topic_count': topic_count,
                'neighbor_count_optimization': NEIGHBOR_COUNT,
                'embedding_storage': 'separate' if embedding else 'none'
            }
        }
        
        # Store main document
        doc_ref = collection_ref.document(chunk_id)
        doc_ref.set(doc_data)
        
        # Store embedding separately if available
        if embedding:
            embedding_ref = collection_ref.document(f"{chunk_id}_embedding")
            embedding_ref.set({
                'embedding': embedding,
                'chunk_id': chunk_id,
                'timestamp': firestore.SERVER_TIMESTAMP
            })
        
        return True
    except Exception as e:
        logging.error(f"Error processing chunk {chunk.get('id', 'unknown')}: {e}")
        return False

def upload_chunks_to_firestore(jsonl_path, collection_name, database_id, project_id):
    """Upload chunks to Firestore using individual document approach"""
    try:
        # Initialize client with specific project
        db = firestore.Client(project=project_id, database=database_id)
        logging.info(f"Connecting to Firestore database: {database_id} in project: {project_id}")
        
        collection_ref = db.collection(collection_name)
        
        # Check if file exists
        if not jsonl_path.exists():
            raise FileNotFoundError(f"JSONL file not found: {jsonl_path}")
        
        logging.info(f"Reading chunks from: {jsonl_path}")
        
        # Load chunks
        chunks = []
        with open(jsonl_path, 'r') as f:
            for line in f:
                if line.strip():
                    try:
                        chunks.append(json.loads(line))
                    except json.JSONDecodeError as e:
                        logging.warning(f"Skipping invalid JSON line: {e}")
        
        total_chunks = len(chunks)
        logging.info(f"Found {total_chunks} chunks to upload")
        
        if total_chunks == 0:
            logging.warning("No chunks found in file!")
            return
        
        # Check embedding dimensions
        if 'embedding' in chunks[0]:
            embedding_dimensions = len(chunks[0]['embedding'])
            logging.info(f"Detected embedding dimensions: {embedding_dimensions}")
        
        # Upload chunks individually
        successful_count = 0
        failed_count = 0
        
        logging.info("Using separate document storage for large 3072-dimensional embeddings")
        
        with tqdm(total=total_chunks, desc="Uploading chunks") as progress_bar:
            for chunk in chunks:
                success = process_chunk(db, collection_ref, chunk)
                if success:
                    successful_count += 1
                else:
                    failed_count += 1
                progress_bar.update(1)
        
        logging.info(f"Upload complete! Successfully uploaded: {successful_count}, Failed: {failed_count}")
        
        # Verify a few documents if some were uploaded
        if successful_count > 0:
            logging.info("Verifying upload with sample documents...")
            sample_size = min(3, successful_count)
            available_ids = [chunk['id'] for chunk in chunks[:20] if 'id' in chunk]
            
            if available_ids:
                sample_ids = available_ids[:sample_size]
                verified_count = 0
                
                for chunk_id in sample_ids:
                    try:
                        doc = collection_ref.document(chunk_id).get()
                        if doc.exists:
                            verified_count += 1
                            doc_data = doc.to_dict()
                            text_preview = doc_data.get('text', '')[:50] + '...'
                            logging.info(f"✓ Verified {chunk_id}: {text_preview}")
                        else:
                            logging.warning(f"✗ Document {chunk_id} not found")
                    except Exception as e:
                        logging.error(f"Error verifying {chunk_id}: {e}")
                
                if verified_count == sample_size:
                    logging.info("✓ All sample documents verified")
                else:
                    logging.warning(f"⚠ Only {verified_count}/{sample_size} verified")
    
    except Exception as e:
        logging.error(f"Upload failed: {e}")
        raise

def main():
    """Main entry point"""
    try:
        # Check for credentials
        if not os.environ.get('GOOGLE_APPLICATION_CREDENTIALS'):
            logging.warning("GOOGLE_APPLICATION_CREDENTIALS not set. Using default credentials.")
        
        logging.info(f"Starting process with project ID: {PROJECT_ID}")
        logging.info(f"Target database: {DATABASE_ID}")
        
        # Ensure database exists
        logging.info(f"Ensuring database exists (creating if needed)...")
        create_firestore_database(PROJECT_ID, DATABASE_ID)
        
        logging.info(f"Starting upload to Firestore database: {DATABASE_ID}")
        logging.info(f"Using collection: {COLLECTION_NAME}")
        logging.info(f"Using JSONL file: {JSONL_PATH}")
        logging.info(f"Vector search optimization: Using {NEIGHBOR_COUNT} neighbors for retrieval")
        logging.info("Using separate document storage for 3072-dimensional embeddings")
        
        start_time = time.time()
        upload_chunks_to_firestore(JSONL_PATH, COLLECTION_NAME, DATABASE_ID, PROJECT_ID)
        elapsed_time = time.time() - start_time
        
        logging.info(f"Process completed in {elapsed_time:.2f} seconds")
        
    except Exception as e:
        logging.error(f"Process failed: {e}")
        raise

if __name__ == "__main__":
    main()
