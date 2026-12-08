#!/usr/bin/env bash
# Load the four UAW-Stellantis benefit books into Union Buddy's index.
#
# Run in Cloud Shell, from ~/union-buddy, after: git pull
# Needs OPENAI_API_KEY in the environment (the Secret Manager line from
# your ~/.bashrc). Downloads, converts, chunks, embeds. Safe to re-run:
# --prune replaces a book's chunks rather than duplicating them.

set -euo pipefail
cd ~/union-buddy

: "${OPENAI_API_KEY:?Run the Secret Manager export first}"
pip install --user --break-system-packages -q pdfplumber openai google-cloud-firestore

mkdir -p books

# Editions matter. uaw.org also hosts Kokomo battery-plant versions of
# Exhibit B and the Savings Plan; these four are the Production,
# Maintenance & Parts books that cover Sterling Heights.
base=https://uaw.org/wp-content/uploads
curl -sSfL -o books/exhibit-b.pdf   $base/2024/11/UAW-FCA-Exhibit-B-2023.pdf
curl -sSfL -o books/exhibits-cf.pdf $base/2025/06/UAW-FCA-Exhibits-C-F.pdf
curl -sSfL -o books/savings.pdf     $base/2024/11/UAW-FCA-Savings-Plan-2023.pdf
curl -sSfL -o books/pension.pdf     $base/2024/11/UAW-FCA-Pension-Plan-2023.pdf

# file : first page : last page : the label every answer will cite.
# The page ranges skip the table of contents at the front and the
# calendar images and NOTES pages at the back.
books=(
  "exhibit-b:8:339:Exhibit B (Health Care)"
  "exhibits-cf:7:152:Exhibits C-F (SUB, Profit Sharing, Legal)"
  "savings:6:109:Savings Plan"
  "pension:4:230:Pension Agreement"
)

for spec in "${books[@]}"; do
  IFS=: read -r f first last title <<< "$spec"
  echo
  echo "=== $title"
  python3 pdf_to_markdown.py "books/$f.pdf" -o "books/$f.md" \
          -t "$title" --first-page "$first" --last-page "$last"
  python3 chunk_markdown.py "books/$f.md" -o "books/$f.chunks.json" \
          --source "$title"
  python3 embed_to_firestore.py load "books/$f.chunks.json" --prune
done

echo
echo "=== Loaded. Every source now in the index:"
python3 embed_to_firestore.py sources
