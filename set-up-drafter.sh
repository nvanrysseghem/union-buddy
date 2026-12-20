#!/usr/bin/env bash
# Create (or update) the scheduled drafter: a Cloud Run job that checks
# the channel for episodes nobody has summarised, drafts them into
# Firestore as unreviewed, and stops there.
#
# Run this once. After that the schedule does its own thing and the
# only command you need is:
#
#   python3 draft_episode.py fetch     bring drafts down to review
#
# Nothing this job writes is visible to a member. Everything goes in
# with reviewed false, and the site only ever serves reviewed
# episodes, so the worst a bad week of drafting can do is waste your
# reading time. That is the property worth protecting, and it is why
# the job has no publish step and no credentials to add one.
set -euo pipefail
cd "$(dirname "$0")"

REGION="${REGION:-us-central1}"
JOB="${JOB:-episode-drafter}"
SERVICE_ACCOUNT="${SERVICE_ACCOUNT:-}"
WHEN="${WHEN:-0 6 * * 1}"          # Mondays at 6am, after a weekend of posting
# Without this the schedule is read as UTC, which made "Mondays at 6am"
# mean 1am on a Monday in Michigan. Harmless for a job nobody watches,
# and still a schedule that said one thing and did another.
TZ_NAME="${TZ_NAME:-America/Detroit}"
PROJECT="$(gcloud config get-value project 2>/dev/null)"

if [ -z "$PROJECT" ]; then
  echo "No project set:  gcloud config set project <id>" >&2
  exit 1
fi
echo "Project: $PROJECT   Region: $REGION   Job: $JOB"
echo "Schedule: $WHEN  ($TZ_NAME)"
echo

# The job runs the same image as the site, with a different entrypoint.
# One image means the drafter cannot drift away from the code that was
# tested -- the deprecated-model bug sat in this file for eight days
# precisely because nothing exercised it.
echo "Building and creating the job..."
gcloud run jobs deploy "$JOB" --quiet \
  --source . \
  --region "$REGION" \
  --command python3 \
  --args draft_episode.py,auto \
  --set-secrets "OPENAI_API_KEY=OPENAI_API_KEY:latest" \
  --max-retries 1 \
  --task-timeout 30m \
  ${SERVICE_ACCOUNT:+--service-account "$SERVICE_ACCOUNT"}

echo
# Before anything that might ask. A gcloud command whose stderr is
# redirected can prompt invisibly -- "API not enabled. Enable?" waiting
# on an answer nobody can see -- and the script looks hung. That is
# what happened the first time this was run.
echo "Making sure Cloud Scheduler is on (slow the first time)..."
gcloud services enable cloudscheduler.googleapis.com --quiet

echo
echo "Pointing a schedule at it..."
echo "(a 'Job not found' on the next line is normal the first time)"
SA="${SERVICE_ACCOUNT:-$(gcloud projects describe "$PROJECT" \
  --format='value(projectNumber)')-compute@developer.gserviceaccount.com}"
URI="https://${REGION}-run.googleapis.com/apis/run.googleapis.com/v1/namespaces/${PROJECT}/jobs/${JOB}:run"

# "does it exist yet" -- a non-zero answer is the normal first run, so
# it must not trip set -e. stderr stays visible: a hidden prompt here
# is what made this look hung the first time it was used.
if gcloud scheduler jobs describe "${JOB}-schedule" \
     --location "$REGION" --quiet >/dev/null; then
  gcloud scheduler jobs update http "${JOB}-schedule" --quiet \
    --location "$REGION" --schedule "$WHEN" --time-zone "$TZ_NAME" \
    --uri "$URI" --http-method POST \
    --oauth-service-account-email "$SA"
else
  gcloud scheduler jobs create http "${JOB}-schedule" --quiet \
    --location "$REGION" --schedule "$WHEN" --time-zone "$TZ_NAME" \
    --uri "$URI" --http-method POST \
    --oauth-service-account-email "$SA"
fi

cat <<'DONE'

Set up.

  Run it now, without waiting for Monday:
    gcloud run jobs execute episode-drafter --region us-central1 --wait

  See what it did:
    gcloud run jobs executions list --job episode-drafter --region us-central1

  Bring any drafts down to review:
    python3 draft_episode.py fetch

It drafts at most two episodes a run (AUTO_MAX_EPISODES), oldest
first, so the dozen episodes nobody has summarised arrive at the rate
a person can actually read them.
DONE
