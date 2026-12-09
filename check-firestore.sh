#!/usr/bin/env bash
# What Firestore is actually configured as, and whether it matches what
# Union Buddy assumes.
#
#   cd ~/union-buddy && ./check-firestore.sh
#
# Read-only. Every check prints what it found or says it could not read it;
# nothing here changes anything.

REGION="${REGION:-us-central1}"
DB="${FIRESTORE_DB:-(default)}"
PROJECT="$(gcloud config get project 2>/dev/null)"

say() { printf '\n=== %s\n' "$1"; }
cant() { echo "    could not read this from the CLI -- check it in the console"; }

echo "project: ${PROJECT:-unknown}   Cloud Run region: $REGION"

say "Database: where it lives and what kind it is"
if info=$(gcloud firestore databases describe --database="$DB" \
          --format='value(locationId,type,concurrencyMode,pointInTimeRecoveryEnablement)' 2>/dev/null); then
  loc=$(echo "$info" | cut -f1); type=$(echo "$info" | cut -f2)
  echo "    location: $loc"
  echo "    type:     $type"
  echo "    rest:     $(echo "$info" | cut -f3-)"
  case "$type" in
    *NATIVE*) ;;
    *) echo "    WRONG MODE: vector search needs Native mode, not Datastore mode." ;;
  esac
  # The one that matters for the dropped streams. A multi-region database
  # (nam5, eur3) or one in a different region from Cloud Run means every
  # vector query crosses a network boundary, which is where "Stream removed
  # (ping timeout)" comes from. Same region is one hop.
  if [ "$loc" = "$REGION" ]; then
    echo "    OK: same region as Cloud Run, so queries stay local."
  else
    echo "    MISMATCH: Cloud Run is in $REGION, Firestore is in $loc."
    echo "    Every query crosses regions. That is slower, and it is the"
    echo "    usual reason a vector-search stream gets dropped mid-flight."
    echo "    A database cannot be moved; it would mean a new one and a reload."
  fi
else
  cant
fi

say "Vector index on the chunk embeddings"
if idx=$(gcloud firestore indexes composite list --database="$DB" \
         --format='value(name,state,fields)' 2>/dev/null); then
  if echo "$idx" | grep -qi vector; then
    echo "$idx" | grep -i vector | sed 's/^/    /'
    echo "$idx" | grep -i vector | grep -qi ready \
      && echo "    OK: ready." \
      || echo "    NOT READY: retrieval will fail or fall back until it builds."
  else
    echo "    no vector index found -- retrieval cannot work without one"
  fi
else
  cant
fi

say "TTL policies (what expires on its own)"
for group in messages feedback; do
  echo "  collection '$group', field expiresAt:"
  if out=$(gcloud firestore fields ttls describe expiresAt \
           --collection-group="$group" --database="$DB" \
           --format='value(ttlConfig.state)' 2>/dev/null) && [ -n "$out" ]; then
    echo "    $out"
    [ "$out" = "ACTIVE" ] || echo "    not ACTIVE yet -- nothing is being deleted"
  else
    echo "    no TTL policy. Documents in '$group' are kept for ever."
    [ "$group" = feedback ] && echo "    Members' typed questions live here; this one is meant to expire."
  fi
done

say "How much is stored"
if command -v python3 >/dev/null && [ -f embed_to_firestore.py ] && [ -n "$OPENAI_API_KEY" ]; then
  python3 embed_to_firestore.py sources 2>/dev/null | sed 's/^/    /' || cant
else
  echo "    skipped (needs OPENAI_API_KEY): python3 embed_to_firestore.py sources"
fi

say "Security rules"
echo "    Not readable from gcloud. Firebase console -> Firestore -> Rules,"
echo "    and check the published version matches firestore.rules in this repo:"
if [ -f firestore.rules ]; then
  echo "    local file is $(wc -l < firestore.rules) lines, last changed $(date -r firestore.rules '+%Y-%m-%d' 2>/dev/null || echo unknown)"
fi

say "Recent errors from the service"
gcloud run services logs read cloudrun --region "$REGION" --limit 200 2>/dev/null \
  | grep -ciE "ServiceUnavailable|DeadlineExceeded|Stream removed" \
  | sed 's/^/    dropped streams in the last 200 log lines: /' || cant
echo "    These are retried three times before a member sees anything."
echo
