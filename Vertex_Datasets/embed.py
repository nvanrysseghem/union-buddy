#!/usr/bin/env python3
import os
import re
import json
import uuid
import time
import argparse
from dotenv import load_dotenv
from PyPDF2 import PdfReader
from langchain.text_splitter import RecursiveCharacterTextSplitter
import openai

# ─── Configuration & CLI ──────────────────────────────────────────────────────
load_dotenv()  # load variables from .env

def parse_args():
    p = argparse.ArgumentParser(description="Chunk & embed a PDF for Vertex AI")
    p.add_argument("--pdf",        type=str,   default=os.getenv("PDF_PATH"),        help="PDF file to process")
    p.add_argument("--output",     type=str,   default=os.getenv("OUTPUT_JSONL"),    help="Output JSONL filename")
    p.add_argument("--model",      type=str,   default=os.getenv("EMBEDDING_MODEL","text-embedding-ada-002"), help="OpenAI embedding model")
    p.add_argument("--chunksize",  type=int,   default=int(os.getenv("CHUNK_SIZE",1000)),      help="Maximum chars per chunk")
    p.add_argument("--overlap",    type=int,   default=int(os.getenv("CHUNK_OVERLAP",200)),    help="Overlap chars between chunks")
    p.add_argument("--max_retries",type=int,   default=int(os.getenv("MAX_RETRIES",5)),        help="Retries on API failure")
    p.add_argument("--retry_delay",type=float, default=float(os.getenv("RETRY_DELAY",3)),     help="Delay (s) between retries")
    return p.parse_args()

args = parse_args()
openai.api_key = os.getenv("OPENAI_API_KEY")

# ─── Helpers ────────────────────────────────────────────────────────────────
CLAUSE_REGEX = r"(Clause|Section)?\s*(\d+(?:\.\d+)*)(?:\s*-\s*(.+))?"

def extract_text_by_page(pdf_path):
    reader = PdfReader(pdf_path)
    pages = []
    for i, page in enumerate(reader.pages):
        text = page.extract_text() or ""
        pages.append({"page": i+1, "text": text})
    return pages

def chunk_text(text):
    splitter = RecursiveCharacterTextSplitter(
        chunk_size=args.chunksize,
        chunk_overlap=args.overlap,
        separators=["\n\n","\n","."," ",""]
    )
    return splitter.create_documents([text])

def parse_clause_info(text):
    m = re.search(CLAUSE_REGEX, text)
    if m:
        num   = m.group(2)
        title = m.group(3) or ""
        return num, title.strip()
    return None, ""

def generate_embedding(text):
    for attempt in range(1, args.max_retries+1):
        try:
            resp = openai.embeddings.create(model=args.model, input=text)
            return resp.data[0].embedding
        except Exception as e:
            print(f"⚠️ Retry {attempt}/{args.max_retries} failed: {e}")
            time.sleep(args.retry_delay)
    raise RuntimeError("Embedding failed after retries")

def load_seen_ids(path):
    if not os.path.exists(path):
        return set()
    seen = set()
    with open(path, "r") as f:
        for line in f:
            try:
                seen.add(json.loads(line)["id"])
            except:
                pass
    return seen

# ─── Main ──────────────────────────────────────────────────────────────────
def main():
    if not args.pdf:
        raise ValueError("No PDF path provided. Use --pdf or set PDF_PATH in .env")

    pages = extract_text_by_page(args.pdf)
    seen_ids = load_seen_ids(args.output)

    with open(args.output, "a") as out:
        for pg in pages:
            page_no = pg["page"]
            for doc in chunk_text(pg["text"]):
                content = doc.page_content.strip()
                if not content:
                    continue

                chunk_id = str(uuid.uuid4())
                if chunk_id in seen_ids:
                    continue

                clause_num, clause_title = parse_clause_info(content)

                # get first 1000 chars for embedding call
                emb_text = content[:1000]

                embedding = generate_embedding(emb_text)

                entry = {
                    "id": chunk_id,
                    "embedding": embedding,
                    "metadata": {
                        "page": page_no,
                        "clause": clause_num or "",
                        "title": clause_title,
                        "text": content
                    }
                }
                out.write(json.dumps(entry) + "\n")
                out.flush()
                print(f"✅ Page {page_no} chunk embedded ({chunk_id})")
                time.sleep(0.2)  # throttle

    print(f"🎉 All done! Output → {args.output}")

if __name__ == "__main__":
    main()
  
