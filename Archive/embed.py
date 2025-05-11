#!/usr/bin/env python3
"""
Improved contract chunking script with enhanced metadata extraction
and OpenAI's large embedding model for better semantic understanding
"""

import os
import json
import re
import time
import logging
from pathlib import Path
from typing import List, Dict, Tuple, Optional
from dotenv import load_dotenv
import pdfplumber
from tqdm import tqdm
from langchain.text_splitter import RecursiveCharacterTextSplitter
import openai

# Load environment variables
load_dotenv()
PDF_PATH = Path(os.getenv("PDF_PATH", "Stellantis_National_Hourly.pdf"))

# If OUTPUT_JSONL env var is set, use that; otherwise derive from PDF_PATH
if os.getenv("OUTPUT_JSONL"):
    OUTPUT_JSONL = Path(os.getenv("OUTPUT_JSONL"))
else:
    OUTPUT_JSONL = PDF_PATH.with_suffix(".jsonl")

# Enhanced configuration with better defaults - optimized for 15 neighbors
CHUNK_SIZE = int(os.getenv("CHUNK_SIZE", 800))  # Smaller chunks for more precise retrieval
CHUNK_OVERLAP = int(os.getenv("CHUNK_OVERLAP", 300))  # Larger overlap for better context continuity
# Force the use of the large embedding model regardless of environment variables
EMBED_MODEL = "text-embedding-3-large"  # Explicitly use the large model with 3072 dimensions
# The text-embedding-3-large model has 3072 dimensions by default
# Note: If explicitly setting dimensions in the API call, the limit is 1536
# We will not specify dimensions in the API call to get the full 3072 dimensions
EMBEDDING_DIMENSIONS = 3072  # Expected dimensions from text-embedding-3-large model
MAX_RETRIES = int(os.getenv("MAX_RETRIES", 5))  # Increased retries
RETRY_DELAY = float(os.getenv("RETRY_DELAY", 2))
BATCH_SIZE = int(os.getenv("BATCH_SIZE", 16))  # Optimized for large model with 3072 dimensions
NEIGHBOR_COUNT = int(os.getenv("NEIGHBOR_COUNT", 15))  # Vector search neighbor count

# Setup logging
logging.basicConfig(level=logging.INFO, format="[%(levelname)s] %(message)s")
openai.api_key = os.getenv("OPENAI_API_KEY")

# Original regex patterns for backward compatibility
SECTION_REGEX = re.compile(
    r"(Clause\s+\d+[^\n]+?)(?=(Clause\s+\d+|Section\s+\d+|$))",
    re.S
)
CLAUSE_REGEX = re.compile(
    r"(?:Clause|Section)?\s*(\d+(?:\.\d+)*)[^\n]*"
)

# Enhanced patterns for better metadata extraction - expanded for union contracts
ENHANCED_PATTERNS = {
    'article': re.compile(r'(Article\s+(\d+)[^\n]*)', re.IGNORECASE),
    'wages': re.compile(r'(wage[s]?|pay|compensation|salary|rate of pay|hourly rate)', re.IGNORECASE),
    'overtime': re.compile(r'(overtime|OT|time and a half|double time|premium pay)', re.IGNORECASE),
    'vacation': re.compile(r'(vacation|holiday[s]?|time off|PTO|paid leave)', re.IGNORECASE),
    'benefits': re.compile(r'(benefit[s]?|insurance|health|dental|vision|medical|healthcare)', re.IGNORECASE),
    'retirement': re.compile(r'(retirement|pension|401k|annuity)', re.IGNORECASE),
    'grievance': re.compile(r'(grievance|dispute|complaint|arbitration)', re.IGNORECASE),
    'seniority': re.compile(r'(seniority|tenure|service|longevity)', re.IGNORECASE),
    'layoff': re.compile(r'(layoff|reduction in force|RIF|job security)', re.IGNORECASE),
    'union_representation': re.compile(r'(union representative|shop steward|committee|representation)', re.IGNORECASE),
    'working_hours': re.compile(r'(working hours|shift|schedule|workweek|work day)', re.IGNORECASE),
    'discipline': re.compile(r'(discipline|suspension|termination|discharge|warning)', re.IGNORECASE),
    'safety': re.compile(r'(safety|health|hazard|protective|equipment|PPE)', re.IGNORECASE),
    'leave': re.compile(r'(leave of absence|FMLA|sick leave|bereavement|jury duty)', re.IGNORECASE),
}

def extract_text_by_page(path: Path):
    """Extract text from PDF with improved error handling"""
    try:
        with pdfplumber.open(str(path)) as pdf:
            for i, page in enumerate(pdf.pages, start=1):
                try:
                    yield i, page.extract_text() or ""
                except Exception as e:
                    logging.warning(f"Error extracting text from page {i}: {e}")
                    yield i, ""
    except Exception as e:
        logging.error(f"Failed to open PDF: {e}")
        raise

def split_sections(text: str):
    """Split text into contract sections with improved detection"""
    # First try the original section regex
    matches = list(SECTION_REGEX.finditer(text))
    
    # If no matches, try finding article boundaries
    if not matches:
        article_matches = list(ENHANCED_PATTERNS['article'].finditer(text))
        if article_matches:
            sections = []
            for idx, match in enumerate(article_matches):
                start = match.start()
                end = article_matches[idx + 1].start() if idx + 1 < len(article_matches) else len(text)
                sections.append(text[start:end].strip())
            return sections
        return [text]
    
    sections = []
    for idx, match in enumerate(matches):
        start = match.start()
        end = matches[idx + 1].start() if idx + 1 < len(matches) else len(text)
        sections.append(text[start:end].strip())
    return sections

def split_chunks(text: str):
    """Split text into chunks with improved separators for contract language - optimized for 15 neighbors"""
    splitter = RecursiveCharacterTextSplitter(
        chunk_size=CHUNK_SIZE,
        chunk_overlap=CHUNK_OVERLAP,
        separators=["\n\n", "\n", ". ", "; ", ", ", " ", ""],
        length_function=len  # Ensure accurate character count
    )
    return splitter.create_documents([text])

def find_clauses(text: str):
    """Find clause numbers with improved extraction"""
    return list({m.group(1) for m in CLAUSE_REGEX.finditer(text)})

def extract_topics(text: str) -> List[str]:
    """Extract topics from text with confidence scoring"""
    topics = []
    for topic, pattern in ENHANCED_PATTERNS.items():
        if pattern.search(text):
            topics.append(topic)
    return topics

def extract_date_references(text: str) -> List[str]:
    """Extract date references from text"""
    date_pattern = re.compile(r'(\d{1,2}[/-]\d{1,2}[/-]\d{2,4}|\b(?:January|February|March|April|May|June|July|August|September|October|November|December)\s+\d{1,2},?\s+\d{4}\b)', re.IGNORECASE)
    return [m.group(0) for m in date_pattern.finditer(text)]

def embed_texts_batch(texts: List[str]) -> List[List[float]]:
    """Embed multiple texts using OpenAI's large embedding model"""
    for attempt in range(1, MAX_RETRIES + 1):
        try:
            # Explicitly using text-embedding-3-large to ensure 3072 dimensions
            response = openai.embeddings.create(
                model="text-embedding-3-large",  # Hardcoding the model name to ensure correct usage
                input=texts
                # Not specifying dimensions parameter to use the model's default (3072)
            )
            return [data.embedding for data in response.data]
        except Exception as e:
            logging.warning(f"Embedding attempt {attempt} failed: {e}")
            if attempt < MAX_RETRIES:
                # Exponential backoff
                delay = RETRY_DELAY * (2 ** (attempt - 1))
                logging.info(f"Retrying in {delay:.2f} seconds...")
                time.sleep(delay)
            else:
                logging.error("Embedding failed after all retries")
                return [None] * len(texts)

def embed_text(text: str):
    """Original function for backward compatibility (single text)"""
    embeddings = embed_texts_batch([text])
    return embeddings[0] if embeddings else None

def main():
    logging.info(f"Reading PDF: {PDF_PATH}")
    logging.info(f"Using embedding model: {EMBED_MODEL} (with default dimensions)")
    entries = []
    chunks_to_embed = []  # For batch processing
    stats = {"pages": 0, "sections": 0, "chunks": 0, "embedding_failures": 0}

    # First pass: create all chunks
    for page_num, page_text in extract_text_by_page(PDF_PATH):
        stats["pages"] += 1
        logging.info(f"Page {page_num}: splitting into sections...")
        sections = split_sections(page_text)
        stats["sections"] += len(sections)
        
        for sec_idx, section in enumerate(sections):
            heading_match = CLAUSE_REGEX.search(section)
            heading = heading_match.group(0) if heading_match else f"Page {page_num} Section {sec_idx}"
            
            # Improved chunking logic
            docs = []
            if len(section) <= CHUNK_SIZE:
                docs = [type('D', (), {'page_content': section})]
            else:
                docs = split_chunks(section)
            
            for idx, doc in enumerate(docs):
                content = doc.page_content
                stats["chunks"] += 1
                
                # Extract enhanced metadata
                topics = extract_topics(content)
                article_match = ENHANCED_PATTERNS['article'].search(content)
                article = article_match.group(1) if article_match else None
                dates = extract_date_references(content)
                
                # Calculate a relevance score based on metadata richness
                clauses_found = find_clauses(content)
                
                # Check for wage-related topics
                wage_terms = ["wage", "pay", "compensation", "salary"]
                wage_related = any(any(term in t.lower() for term in wage_terms) for t in topics)
                
                # Relevance factors - more metadata suggests more important content
                relevance_score = (
                    len(topics) * 0.5 +                    # Topics are valuable signals
                    (1 if article else 0) +                # Article headers are important
                    len(clauses_found) * 0.3 +             # Clauses indicate structural relevance
                    (0.5 if dates else 0) +                # Dates often indicate important provisions
                    (0.7 if wage_related else 0)           # Pay provisions are high-value
                )
                
                # Enhanced metadata with additional fields to support 15-neighbor retrieval
                data = {
                    "text": content,
                    "page": page_num,
                    "heading": heading,
                    "clauses": clauses_found,
                    # Enhanced metadata
                    "topics": topics,
                    "article": article,
                    "dates": dates,
                    "section_index": sec_idx,
                    "chunk_index": idx,
                    "char_length": len(content),
                    "relevance_score": round(relevance_score, 2),  # For filtering/ranking
                    "topic_count": len(topics),                    # For diversity filtering
                    "optimized_for_neighbors": NEIGHBOR_COUNT      # Track optimization setting
                    # Actual embedding dimensions will be recorded after embedding
                }
                
                chunk_info = {
                    "id": f"chunk-{page_num}-{sec_idx}-{idx}",  # Original ID format
                    "data": data,
                    "text": content
                }
                chunks_to_embed.append(chunk_info)

    # Second pass: batch embed all chunks
    logging.info(f"Embedding {len(chunks_to_embed)} chunks using {EMBED_MODEL} in batches of {BATCH_SIZE}...")
    logging.info(f"Retrieval optimization: Configured for {NEIGHBOR_COUNT} neighbors with {CHUNK_SIZE} chunk size and {CHUNK_OVERLAP} overlap")
    
    with tqdm(total=len(chunks_to_embed), desc="Embedding progress") as progress_bar:
        for i in range(0, len(chunks_to_embed), BATCH_SIZE):
            batch = chunks_to_embed[i:i + BATCH_SIZE]
            texts = [chunk["text"] for chunk in batch]
            embeddings = embed_texts_batch(texts)
            
            for chunk, embedding in zip(batch, embeddings):
                if embedding is not None:
                    # Log the actual embedding dimensions from the first few chunks
                    if len(entries) < 5:
                        logging.info(f"Embedding dimensions detected: {len(embedding)}")
                    
                    entries.append({
                        "id": chunk["id"],
                        "embedding": embedding,
                        "data": json.dumps(chunk["data"]),  # Original format
                        "embedding_model": EMBED_MODEL,
                        "embedding_dimensions": len(embedding)  # Record actual dimensions
                    })
                else:
                    stats["embedding_failures"] += 1
            
            progress_bar.update(len(batch))

    logging.info(f"Saving {len(entries)} chunks to {OUTPUT_JSONL}")
    with OUTPUT_JSONL.open("w") as f:
        for item in entries:
            f.write(json.dumps(item) + "\n")
    
    # Enhanced summary statistics
    logging.info("\n========== Processing Summary ==========")
    logging.info(f"PDF Pages processed: {stats['pages']}")
    logging.info(f"Contract sections identified: {stats['sections']}")
    logging.info(f"Total chunks created: {stats['chunks']}")
    logging.info(f"Successfully embedded: {len(entries)}")
    logging.info(f"Failed embeddings: {stats['embedding_failures']}")
    logging.info(f"Embedding model used: text-embedding-3-large (forced)")
    
    # Report actual dimensions from the first embedding if available
    if entries:
        actual_dimensions = len(entries[0]["embedding"])
        logging.info(f"Embedding dimensions detected: {actual_dimensions}")
        if actual_dimensions == 3072:
            logging.info("Successfully using full 3072-dimensional embeddings!")
        else:
            logging.warning(f"Expected 3072 dimensions but detected {actual_dimensions}.")
    logging.info(f"Neighbor count optimization: {NEIGHBOR_COUNT}")
    
    # Calculate average relevance score for diagnostics
    if chunks_to_embed:
        avg_relevance = sum(chunk["data"].get("relevance_score", 0) for chunk in chunks_to_embed) / len(chunks_to_embed)
        logging.info(f"Average relevance score: {avg_relevance:.2f}")
        
        # Chunk size statistics
        chunk_sizes = [len(chunk["text"]) for chunk in chunks_to_embed]
        avg_chunk_size = sum(chunk_sizes) / len(chunk_sizes)
        min_chunk_size = min(chunk_sizes)
        max_chunk_size = max(chunk_sizes)
        logging.info(f"Chunk size statistics - Avg: {avg_chunk_size:.1f}, Min: {min_chunk_size}, Max: {max_chunk_size}")
    
    # Topic distribution
    topic_counts = {}
    for chunk in chunks_to_embed:
        for topic in chunk["data"].get("topics", []):
            topic_counts[topic] = topic_counts.get(topic, 0) + 1
    
    if topic_counts:
        logging.info("\n========== Topic Distribution ==========")
        for topic, count in sorted(topic_counts.items(), key=lambda x: x[1], reverse=True):
            percentage = (count / stats["chunks"]) * 100
            logging.info(f"  {topic}: {count} chunks ({percentage:.1f}%)")
    
    logging.info("\nProcessing complete.")

if __name__ == "__main__":
    main()
