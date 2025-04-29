#!/usr/bin/env python3
import os
import json
import re
import time
import logging
from pathlib import Path
from dotenv import load_dotenv
import pdfplumber
from tqdm import tqdm
from langchain.text_splitter import RecursiveCharacterTextSplitter
import openai

# Load environment variables
load_dotenv()
PDF_PATH = Path(os.getenv("PDF_PATH", "Stellantis_National_Hourly.pdf"))
OUTPUT_JSONL = Path(os.getenv("OUTPUT_JSONL", "contract_vectors.jsonl"))
CHUNK_SIZE = int(os.getenv("CHUNK_SIZE", 1000))
CHUNK_OVERLAP = int(os.getenv("CHUNK_OVERLAP", 200))
EMBED_MODEL = os.getenv("EMBEDDING_MODEL", "text-embedding-3-small")
MAX_RETRIES = int(os.getenv("MAX_RETRIES", 3))
RETRY_DELAY = float(os.getenv("RETRY_DELAY", 2))

# Setup logging
logging.basicConfig(level=logging.INFO, format="[%(levelname)s] %(message)s")
openai.api_key = os.getenv("OPENAI_API_KEY")

# Regex to identify section headings (e.g., "Clause 5: Vacation Benefits")
SECTION_REGEX = re.compile(
    r"(Clause\s+\d+[^\n]+?)(?=(Clause\s+\d+|Section\s+\d+|$))",
    re.S
)
CLAUSE_REGEX = re.compile(
    r"(?:Clause|Section)?\s*(\d+(?:\.\d+)*)[^\n]*"
)

def extract_text_by_page(path: Path):
    """Extracts raw text from each page using pdfplumber for better table handling."""
    with pdfplumber.open(str(path)) as pdf:
        for i, page in enumerate(pdf.pages, start=1):
            yield i, page.extract_text() or ""

def split_sections(text: str):
    """Splits page text into contract sections by heading."""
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
    """Further split large sections into overlapping chunks."""
    splitter = RecursiveCharacterTextSplitter(
        chunk_size=CHUNK_SIZE,
        chunk_overlap=CHUNK_OVERLAP,
        separators=["\n\n", "\n", ".", " ", ""]
    )
    return splitter.create_documents([text])

def find_clauses(text: str):
    """Extract clause numbers present in the text."""
    return list({m.group(1) for m in CLAUSE_REGEX.finditer(text)})

def embed_text(text: str):
    """Generates embedding with retry logic."""
    for attempt in range(1, MAX_RETRIES + 1):
        try:
            resp = openai.embeddings.create(model=EMBED_MODEL, input=text)
            return resp.data[0].embedding
        except Exception as e:
            logging.warning(f"Embed attempt {attempt} failed: {e}")
            time.sleep(RETRY_DELAY)
    logging.error("Embedding failed after retries.")
    return None

def main():
    logging.info(f"Reading PDF: {PDF_PATH}")
    entries = []

    for page_num, page_text in extract_text_by_page(PDF_PATH):
        logging.info(f"Page {page_num}: splitting into sections...")
        sections = split_sections(page_text)

        for sec_idx, section in enumerate(sections):
            heading_match = CLAUSE_REGEX.search(section)
            heading = heading_match.group(0) if heading_match else f"Page {page_num} Section {sec_idx}"

            # If section is small, keep as one chunk; otherwise split
            docs = (
                [type('D', (), {'page_content': section})]
                if len(section) <= CHUNK_SIZE
                else split_chunks(section)
            )

            for idx, doc in enumerate(docs):
                content = doc.page_content
                emb = embed_text(content)
                if emb is None:
                    continue

                data = {
                    "text": content,
                    "page": page_num,
                    "heading": heading,
                    "clauses": find_clauses(content)
                }
                entries.append({
                    "id": f"chunk-{page_num}-{sec_idx}-{idx}",
                    "embedding": emb,
                    "data": json.dumps(data)
                })

    logging.info(f"Saving {len(entries)} chunks to {OUTPUT_JSONL}")
    with OUTPUT_JSONL.open("w") as f:
        for item in entries:
            f.write(json.dumps(item) + "\n")
    logging.info("Done.")

if __name__ == "__main__":
    main()
