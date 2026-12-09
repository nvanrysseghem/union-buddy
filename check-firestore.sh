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
TOKEN="$(gcloud auth print-access-token 2>/dev/null)"
# "(default)" has to be percent-encoded in a URL path.
DBPATH="$(printf '%s' "$DB" | sed 's/(/%28/; s/)/%29/')"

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
# Through the Admin API rather than gcloud: vector indexes do not reliably
# show up in `gcloud firestore indexes composite list`, and an earlier
# version of this script reported "no vector index found" about a database
# that was answering queries perfectly well. A check that cries wolf is
# worse than no check.
if [ -n "$TOKEN" ]; then
  idx=$(curl -sS -H "Authorization: Bearer $TOKEN" \
    "https://firestore.googleapis.com/v1/projects/$PROJECT/databases/$DBPATH/collectionGroups/-/indexes" 2>/dev/null)
  if echo "$idx" | jq -e '.indexes' >/dev/null 2>&1; then
    echo "$idx" | jq -r '
      .indexes[]? | select(.fields[]?.vectorConfig)
      | "    \(.state)  \(.name | split("/") | .[-3])  dims=\(
          [.fields[]? | select(.vectorConfig) | .vectorConfig.dimension][0])"' \
      | sort -u | grep . || echo "    no vector index on any collection"
    echo "$idx" | jq -e '[.indexes[]? | select(.fields[]?.vectorConfig) | select(.state=="READY")] | length > 0' \
      >/dev/null 2>&1 && echo "    OK: ready." \
      || echo "    none READY -- retrieval will fail until one builds"
  else
    echo "    API said: $(echo "$idx" | jq -r '.error.message? // "unreadable"' 2>/dev/null)"
  fi
else
  cant
fi

say "TTL policies (what expires on its own)"
# Also through the Admin API. `gcloud firestore fields ttls describe` either
# does not exist on every gcloud version or wants a different field path; it
# returned nothing for a policy that is actually there.
if [ -n "$TOKEN" ]; then
  for group in messages feedback; do
    echo "  collection '$group', field expiresAt:"
    out=$(curl -sS -H "Authorization: Bearer $TOKEN" \
      "https://firestore.googleapis.com/v1/projects/$PROJECT/databases/$DBPATH/collectionGroups/$group/fields/expiresAt" 2>/dev/null)
    state=$(echo "$out" | jq -r '.ttlConfig.state? // empty' 2>/dev/null)
    if [ -n "$state" ]; then
      echo "    $state"
      [ "$state" = "ACTIVE" ] || echo "    not ACTIVE yet -- nothing is being deleted"
    elif echo "$out" | jq -e '.error' >/dev/null 2>&1; then
      echo "    API said: $(echo "$out" | jq -r '.error.message')"
    else
      echo "    no TTL policy. Documents in '$group' are kept for ever."
      [ "$group" = feedback ] && echo "    Members' typed questions live here; this one is meant to expire."
    fi
  done
else
  cant
fi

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
