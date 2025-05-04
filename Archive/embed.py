#!/usr/bin/env python3
"""
Improved contract chunking script - backward compatible with existing embed.py
Maintains the same chunk ID format and data structure while adding improvements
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

CHUNK_SIZE = int(os.getenv("CHUNK_SIZE", 1000))
CHUNK_OVERLAP = int(os.getenv("CHUNK_OVERLAP", 200))
EMBED_MODEL = os.getenv("EMBEDDING_MODEL", "text-embedding-3-small")
MAX_RETRIES = int(os.getenv("MAX_RETRIES", 3))
RETRY_DELAY = float(os.getenv("RETRY_DELAY", 2))
BATCH_SIZE = int(os.getenv("BATCH_SIZE", 20))  # For embedding batches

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

# Additional patterns for enhanced extraction
ENHANCED_PATTERNS = {
    'article': re.compile(r'(Article\s+(\d+)[^\n]*)', re.IGNORECASE),
    'wages': re.compile(r'(wage[s]?|pay|compensation|salary)', re.IGNORECASE),
    'overtime': re.compile(r'(overtime|OT|time and a half|double time)', re.IGNORECASE),
    'vacation': re.compile(r'(vacation|holiday[s]?|time off|PTO)', re.IGNORECASE),
    'benefits': re.compile(r'(benefit[s]?|insurance|health|dental|vision)', re.IGNORECASE),
    'retirement': re.compile(r'(retirement|pension|401k)', re.IGNORECASE),
}

def extract_text_by_page(path: Path):
    """Original function preserved for compatibility"""
    with pdfplumber.open(str(path)) as pdf:
        for i, page in enumerate(pdf.pages, start=1):
            yield i, page.extract_text() or ""

def split_sections(text: str):
    """Original function preserved for compatibility"""
    matches = list(SECTION_REGEX.finditer(text))
    if not matches:
        return [text]
    sections = []
    for idx, match in enumerate(matches):
        start = match.start()
        end = matches[idx + 1].start() if idx + 1 < len(matches) else len(text)
        sections.append(text[start:end].strip())
    return sections

def split_chunks(text: str):
    """Original function preserved for compatibility"""
    splitter = RecursiveCharacterTextSplitter(
        chunk_size=CHUNK_SIZE,
        chunk_overlap=CHUNK_OVERLAP,
        separators=["\n\n", "\n", ".", " ", ""]
    )
    return splitter.create_documents([text])

def find_clauses(text: str):
    """Original function preserved for compatibility"""
    return list({m.group(1) for m in CLAUSE_REGEX.finditer(text)})

def extract_topics(text: str) -> List[str]:
    """New function to extract topics from text"""
    topics = []
    for topic, pattern in ENHANCED_PATTERNS.items():
        if pattern.search(text):
            topics.append(topic)
    return topics

def embed_texts_batch(texts: List[str]) -> List[List[float]]:
    """Embed multiple texts in a single API call for efficiency"""
    for attempt in range(1, MAX_RETRIES + 1):
        try:
            response = openai.embeddings.create(
                model=EMBED_MODEL,
                input=texts
            )
            return [data.embedding for data in response.data]
        except Exception as e:
            logging.warning(f"Embedding attempt {attempt} failed: {e}")
            if attempt < MAX_RETRIES:
                time.sleep(RETRY_DELAY)
            else:
                logging.error("Embedding failed after all retries")
                return [None] * len(texts)

def embed_text(text: str):
    """Original function for backward compatibility (single text)"""
    embeddings = embed_texts_batch([text])
    return embeddings[0] if embeddings else None

def main():
    logging.info(f"Reading PDF: {PDF_PATH}")
    entries = []
    chunks_to_embed = []  # For batch processing

    # First pass: create all chunks
    for page_num, page_text in extract_text_by_page(PDF_PATH):
        logging.info(f"Page {page_num}: splitting into sections...")
        for sec_idx, section in enumerate(split_sections(page_text)):
            heading_match = CLAUSE_REGEX.search(section)
            heading = heading_match.group(0) if heading_match else f"Page {page_num} Section {sec_idx}"
            docs = (
                [type('D', (), {'page_content': section})]
                if len(section) <= CHUNK_SIZE
                else split_chunks(section)
            )
            for idx, doc in enumerate(docs):
                content = doc.page_content
                
                # Extract enhanced metadata
                topics = extract_topics(content)
                article_match = ENHANCED_PATTERNS['article'].search(content)
                article = article_match.group(1) if article_match else None
                
                data = {
                    "text": content,
                    "page": page_num,
                    "heading": heading,
                    "clauses": find_clauses(content),
                    # New fields for enhanced functionality
                    "topics": topics,
                    "article": article
                }
                
                chunk_info = {
                    "id": f"chunk-{page_num}-{sec_idx}-{idx}",  # Original ID format
                    "data": data,
                    "text": content
                }
                chunks_to_embed.append(chunk_info)

    # Second pass: batch embed all chunks
    logging.info(f"Embedding {len(chunks_to_embed)} chunks in batches...")
    for i in tqdm(range(0, len(chunks_to_embed), BATCH_SIZE), desc="Embedding batches"):
        batch = chunks_to_embed[i:i + BATCH_SIZE]
        texts = [chunk["text"] for chunk in batch]
        embeddings = embed_texts_batch(texts)
        
        for chunk, embedding in zip(batch, embeddings):
            if embedding is not None:
                entries.append({
                    "id": chunk["id"],
                    "embedding": embedding,
                    "data": json.dumps(chunk["data"])  # Original format
                })

    logging.info(f"Saving {len(entries)} chunks to {OUTPUT_JSONL}")
    with OUTPUT_JSONL.open("w") as f:
        for item in entries:
            f.write(json.dumps(item) + "\n")
    
    # Summary statistics
    logging.info("\nProcessing Summary:")
    logging.info(f"Total chunks created: {len(chunks_to_embed)}")
    logging.info(f"Successfully embedded: {len(entries)}")
    logging.info(f"Failed embeddings: {len(chunks_to_embed) - len(entries)}")
    
    # Topic distribution
    topic_counts = {}
    for chunk in chunks_to_embed:
        for topic in chunk["data"].get("topics", []):
            topic_counts[topic] = topic_counts.get(topic, 0) + 1
    
    if topic_counts:
        logging.info("\nTopic Distribution:")
        for topic, count in sorted(topic_counts.items(), key=lambda x: x[1], reverse=True):
            logging.info(f"  {topic}: {count} chunks")
    
    logging.info("\nDone.")

if __name__ == "__main__":
    main()
