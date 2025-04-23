#!/usr/bin/env python3
import os
import json
import re
import time
import logging
from pathlib import Path
from dotenv import load_dotenv
from PyPDF2 import PdfReader
from tqdm import tqdm
from langchain.text_splitter import RecursiveCharacterTextSplitter
import openai

# Constants & configuration via environment
load_dotenv()
PDF_PATH = Path(os.getenv("PDF_PATH", "Stellantis_National_Hourly.pdf"))
OUTPUT_JSONL = Path(os.getenv("OUTPUT_JSONL", "contract_vectors.jsonl"))
CHUNK_SIZE = int(os.getenv("CHUNK_SIZE", 1000))
CHUNK_OVERLAP = int(os.getenv("CHUNK_OVERLAP", 200))
EMBED_MODEL = os.getenv("EMBEDDING_MODEL", "text-embedding-3-small")
MAX_RETRIES = int(os.getenv("MAX_RETRIES", 3))
RETRY_DELAY = float(os.getenv("RETRY_DELAY", 2))

logging.basicConfig(level=logging.INFO, format="[%(levelname)s] %(message)s")
openai.api_key = os.getenv("OPENAI_API_KEY")

CLAUSE_REGEX = re.compile(r"(?:Clause|Section)?\s*(\d+(?:\.\d+)*)[^\n]*")

def extract_text_by_page(path: Path):
    reader = PdfReader(str(path))
    for i, page in enumerate(reader.pages, start=1):
        text = page.extract_text() or ""
        yield i, text

def split_chunks(text: str):
    splitter = RecursiveCharacterTextSplitter(
        chunk_size=CHUNK_SIZE,
        chunk_overlap=CHUNK_OVERLAP,
        separators=["\n\n", "\n", ".", " ", ""]
    )
    return splitter.create_documents([text])

def find_clauses(text: str):
    return list({m.group(1) for m in CLAUSE_REGEX.finditer(text)})

def embed_text(text: str):
    for attempt in range(MAX_RETRIES):
        try:
            resp = openai.embeddings.create(model=EMBED_MODEL, input=text)
            return resp.data[0].embedding
        except Exception as e:
            logging.warning(f"Embed attempt {attempt+1} failed: {e}")
            time.sleep(RETRY_DELAY)
    logging.error("Embedding failed after retries.")
    return None

def main():
    logging.info(f"Reading PDF: {PDF_PATH}")
    entries = []

    for page_num, text in extract_text_by_page(PDF_PATH):
        logging.info(f"Page {page_num}: splitting text...")
        for idx, doc in enumerate(split_chunks(text)):
            embedding = embed_text(doc.page_content)
            if not embedding:
                continue
            data = {
                "text": doc.page_content,
                "page": page_num,
                "clauses": find_clauses(doc.page_content)
            }
            entries.append({
                "id": f"chunk-{page_num}-{idx}",
                "embedding": embedding,
                "data": json.dumps(data),
            })

    logging.info(f"Saving {len(entries)} chunks to {OUTPUT_JSONL}")
    with OUTPUT_JSONL.open("w") as f:
        for item in entries:
            f.write(json.dumps(item) + "\n")
    logging.info("Done.")

if __name__ == "__main__":
    main()
