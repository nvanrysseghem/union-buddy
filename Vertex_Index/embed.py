import os
import json
import re
import time
from PyPDF2 import PdfReader
from langchain.text_splitter import RecursiveCharacterTextSplitter
from tqdm import tqdm
import openai

# ========== CONFIG ==========
PDF_PATH = "./Stellantis_National_Hourly.pdf"
OUTPUT_JSONL = "contract_vectors.jsonl"
CHUNK_SIZE = 1000
CHUNK_OVERLAP = 200
EMBEDDING_MODEL = "text-embedding-3-small"
MAX_RETRIES = 3
RETRY_DELAY = 2
openai.api_key = os.getenv("OPENAI_API_KEY")
# ============================

CLAUSE_REGEX = r"(Clause|Section)?\s*(\d+(?:\.\d+)*)(?::\s*-\s*(.+))?"


def extract_text_by_page(pdf_path):
    reader = PdfReader(pdf_path)
    pages = []
    for i, page in enumerate(reader.pages):
        text = page.extract_text()
        if text:
            pages.append({"page_number": i + 1, "text": text})
    return pages


def chunk_text(text):
    splitter = RecursiveCharacterTextSplitter(
        chunk_size=CHUNK_SIZE,
        chunk_overlap=CHUNK_OVERLAP,
        separators=["\n\n", "\n", ".", " ", ""]
    )
    return splitter.create_documents([text])


def find_clauses(text):
    matches = re.findall(CLAUSE_REGEX, text)
    return list(set(["".join(m).strip() for m in matches if any(m)]))


def generate_embedding(text):
    for attempt in range(MAX_RETRIES):
        try:
            response = openai.embeddings.create(
                model=EMBEDDING_MODEL,
                input=text
            )
            return response.data[0].embedding
        except Exception as e:
            print(f"❌ Embedding error: {e}")
            if attempt < MAX_RETRIES - 1:
                time.sleep(RETRY_DELAY)
            else:
                print(f"⚠️ Skipping chunk due to persistent embedding error.")
                return None


def main():
    print("📄 Extracting text from PDF...")
    pages = extract_text_by_page(PDF_PATH)

    print(f"📚 Processing {len(pages)} pages...")
    datapoints = []

    for page in tqdm(pages, desc="📚 Processing pages"):
        chunks = chunk_text(page["text"])
        for i, doc in enumerate(chunks):
            embedding = generate_embedding(doc.page_content)
            if not embedding:
                continue

            entry = {
                "id": f"chunk-{page['page_number']}-{i}",
                "embedding": embedding,
                "data": json.dumps({
                    "text": doc.page_content,
                    "page": page["page_number"],
                    "clauses": find_clauses(doc.page_content)
                }),
                "restricts": [
                    {"namespace": "source", "allow": ["stellantis"]},
                    {"namespace": "page", "allow": [str(page["page_number"])]}
                ]
            }
            datapoints.append(entry)

    print(f"💾 Saving {len(datapoints)} vectors to {OUTPUT_JSONL}...")
    with open(OUTPUT_JSONL, "w") as f:
        for item in datapoints:
            f.write(json.dumps(item) + "\n")

    print("✅ Done!")


if __name__ == "__main__":
    main()
