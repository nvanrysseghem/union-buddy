import json, sys
from pathlib import Path
lo, hi = int(sys.argv[1]), int(sys.argv[2])
src = sys.argv[3] if len(sys.argv) > 3 else "Exhibit B"
rows = []
for f in sorted(Path("books").glob("*.chunks.json")):
    for c in json.load(open(f)):
        if src.lower() not in c["source"].lower():
            continue
        p = c.get("page")
        if p is not None and lo <= p <= hi:
            rows.append(c)
rows.sort(key=lambda c: (c["page"], c["id"]))
for c in rows:
    trail = c["citation"]
    if trail.startswith(c["source"]):
        trail = trail[len(c["source"]):].lstrip(" >")
    text = c["text"]
    if c["citation"] and text.startswith(c["citation"]):
        text = text[len(c["citation"]):]
    text = " ".join(text.split())
    print(f"p{c['page']:<4} [{len(text):>5} ch] {trail[:88]}")
    print(f"           {text[:190]}")
    print()
