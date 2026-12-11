#!/usr/bin/env bash
# Load the UAW-Stellantis books into Union Buddy's retrieval index.
#
#   cd ~/union-buddy && git pull && ./load-benefit-books.sh
#
# Needs OPENAI_API_KEY in the environment (the Secret Manager line from your
# ~/.bashrc). Safe to re-run: --prune replaces a book's chunks rather than
# duplicating them.
#
# The four benefit books are downloaded. The three already in the index are
# processed only if their PDF is sitting in books/, because the copies on
# uaw.org are NOT the same files you loaded first time round (201 pages
# against your 204) and the page ranges below are cut to yours.
#
# Re-run the three you already have as well. Every citation in the index
# today points at the PDF's page number rather than the one printed in the
# book -- eight pages out in the national agreement, sixteen in the Letters
# book -- so a member who turns to the cited page lands in the wrong section.

set -euo pipefail
cd ~/union-buddy

: "${OPENAI_API_KEY:?Run the Secret Manager export first}"
pip install --user --break-system-packages -q pdfplumber pypdf openai google-cloud-firestore

mkdir -p books

# Editions matter. uaw.org also hosts Kokomo battery-plant versions of
# Exhibit B and the Savings Plan; these are the Production, Maintenance &
# Parts books that cover Sterling Heights.
#
# uaw.org's firewall answers 403 to curl's own user-agent, so send a browser
# one. If it still refuses -- it may be blocking Google's address range
# rather than the agent -- say so and carry on: the file can be uploaded by
# hand, and a book already in books/ is never re-downloaded.
base=https://uaw.org/wp-content/uploads
UA='Mozilla/5.0 (X11; Linux x86_64) AppleWebKit/537.36 (KHTML, like Gecko) Chrome/131.0 Safari/537.36'

fetch() {   # fetch <local name> <url path>
  [ -f "books/$1.pdf" ] && return 0
  if curl -sSfL -A "$UA" --retry 2 -o "books/$1.pdf" "$base/$2"; then
    return 0
  fi
  rm -f "books/$1.pdf"
  echo "    could not download $1.pdf from uaw.org -- upload it to books/$1.pdf yourself"
  return 0
}

echo "Fetching the benefit books..."
fetch exhibit-b   2024/11/UAW-FCA-Exhibit-B-2023.pdf
fetch exhibits-cf 2025/06/UAW-FCA-Exhibits-C-F.pdf
fetch savings     2024/11/UAW-FCA-Savings-Plan-2023.pdf
fetch pension     2024/11/UAW-FCA-Pension-Plan-2023.pdf

# file : first page : last page : extra flags : the label every answer cites.
# The ranges skip the table of contents at the front, and the calendar images
# and NOTES pages at the back. Page numbers inside are detected and converted
# to the number printed in the book, so no offset is given here.
books=(
  "exhibit-b:8:339::Exhibit B (Health Care)"
  "exhibits-cf:7:152::Exhibits C-F (SUB, Profit Sharing, Legal)"
  "savings:6:109::Savings Plan"
  "pension:4:230::Pension Agreement"
  # Stops at 191. 192-195 are the "Connected Language from 2023 CBA"
  # cross-reference table and 196 is the 2024 calendar -- all five are
  # scanned, upside down, and unreadable without OCR. The table is worth
  # more as retrieval metadata than as chunks: see connected_language.py.
  "national:9:191::National Agreement"
  "local1700:7:65:--strip-watermark:Local 1700 Agreement"
)

for spec in "${books[@]}"; do
  IFS=: read -r f first last extra title <<< "$spec"
  if [ ! -f "books/$f.pdf" ]; then
    echo
    echo "--- $title: books/$f.pdf not here, skipping."
    echo "    Put your copy there and re-run to fix its page citations."
    continue
  fi
  echo
  echo "=== $title"
  python3 pdf_to_markdown.py "books/$f.pdf" -o "books/$f.md" \
          -t "$title" --first-page "$first" --last-page "$last" $extra
  python3 chunk_markdown.py "books/$f.md" -o "books/$f.chunks.json" --source "$title"
  python3 embed_to_firestore.py load "books/$f.chunks.json" --prune
done

# The Letters book has its own converter: it places each letter using the
# book's own index rather than guessing from the text.
if [ -f books/lma.pdf ]; then
  echo
  echo "=== Letters, Memoranda and Agreements"
  python3 lma_to_markdown.py books/lma.pdf -o books/lma.md
  python3 chunk_markdown.py books/lma.md -o books/lma.chunks.json --source "LMA Book"
  python3 embed_to_firestore.py load books/lma.chunks.json --prune
else
  echo
  echo "--- LMA book: books/lma.pdf not here, skipping."
  echo "    Put your copy there and re-run; its citations are 16 pages out."
fi

echo
echo "=== Every source now in the index:"
python3 embed_to_firestore.py sources
