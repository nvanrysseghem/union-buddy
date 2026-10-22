# Union Buddy

A chat assistant that answers questions about the UAW-Stellantis contract. The website lives in `unionbuddy.app/`. The chat backend is `main.py`, which Cloud Build deploys to Cloud Run (`cloudbuild.yaml`).

## How it works

```
Member's browser ──POST /chat──▶ Cloud Run (main.py) ──▶ Gemini API + File Search
                                                          (searches the contract PDF)
                ◀── answer + page citations ─────────────┘
```

The contract PDF is loaded once into a **Gemini File Search store**. For each question, Gemini searches the store, answers only from what it finds, and returns the page numbers it used. The backend adds those pages to the end of the answer.

The request and response are the same as before: the site sends `{"query": "...", "language": "en"}` and gets back `{"answer": "..."}`. The response also includes a `sources` list now. The site's language setting is honored: answers come back in Spanish or French when the member picks those.

## What it costs

| | Before | Now |
|---|---|---|
| Search | Vertex AI Vector Search, billed every hour it's deployed | Gemini File Search: storing the contract and running searches are free |
| Answers | OpenAI GPT-4, plus OpenAI embeddings for every question | Gemini 3.5 Flash-Lite, about a quarter of a cent per question (roughly $2–4 per 1,000) |
| Loading the contract | — | A few cents, once |
| When nobody's using it | Hourly charges | $0 (Cloud Run scales to zero) |

The per-question estimate assumes about 3,500 input tokens and 700 output tokens per question, at Gemini's paid-tier prices of $0.30 and $2.50 per million tokens (October 2026).

## One-time setup

### 1. Create a Gemini API key

1. Go to [Google AI Studio](https://aistudio.google.com), click **Get API key**, then **Create API key**, and choose the Google Cloud project Union Buddy runs in.
2. Check that AI Studio shows the project on a **paid** tier. It should, because billing is already turned on for the project. On the free tier, Google can use what's sent to improve its products. On the paid tier it doesn't, which is what you want for members' questions.
3. Copy the key. You'll paste it once, into Secret Manager.

### 2. Put the key in Secret Manager

1. In the Cloud console, go to **Security → Secret Manager → Create secret**.
2. Name it `gemini-api-key`, paste the key as the secret value, and click **Create secret**.
3. Open the secret, go to the **Permissions** tab, and click **Grant access**. Add the Cloud Run service account as the principal, with the role **Secret Manager Secret Accessor**. The service account is shown on the `cloudrun` service's details. Unless you changed it, it's `1031265233885-compute@developer.gserviceaccount.com`.

### 3. Load the contract into File Search

This takes about five minutes in Cloud Shell, the terminal built into the Cloud console.

1. Open Cloud Shell with the **>_** button at the top of the console.
2. From Cloud Shell's **⋮** menu, choose **Upload** and upload two files: `scripts/setup_file_search.py` from this repo, and the contract PDF.
3. Run:

   ```bash
   python3 -m venv ~/ub && source ~/ub/bin/activate
   pip install google-genai==2.32.0
   export GEMINI_API_KEY=$(gcloud secrets versions access latest --secret=gemini-api-key)
   python3 setup_file_search.py setup Stellantis_National_Hourly.pdf
   ```

   If `gcloud` asks for a project, run `gcloud config set project YOUR_PROJECT_ID` first.

The script creates the store, uploads and indexes the PDF, and asks a test question so you can see an answer with page citations. At the end it prints a line like `FILE_SEARCH_STORE = fileSearchStores/union-buddy-abc123`. Copy that value.

### 4. Deploy the new code

Merge this change into `main`. Cloud Build builds it and deploys it to the `cloudrun` service as usual. If the old service was deleted, the deploy creates it again at the same URL.

### 5. Point Cloud Run at the key and the store

1. In the console, go to **Cloud Run** and open the `cloudrun` service. Edit it with **Edit & deploy new revision** (on some consoles, it's the **Containers** tab).
2. Under **Variables & Secrets**:
   - Add a variable named `FILE_SEARCH_STORE`, with the value from step 3.
   - Click **Reference a secret**. Set the name to `GEMINI_API_KEY`, the secret to `gemini-api-key`, and the version to `latest`.
   - Delete the old variables, which nothing uses now: `OPENAI_API_KEY`, `PROJECT_ID`, `REGION`, `INDEX_ID`, `INDEX_ENDPOINT`, `VECTOR_SEARCH_ENDPOINT` and `EMBEDDING_MODEL`.
3. Deploy.

### 6. Check that it works

- Open <https://cloudrun-1031265233885.us-central1.run.app/health>. It should show `"configured": true`.
- Ask a question on the site.
- In Cloud Run's **Logs** tab, each question adds an `Answered question` line with timing and token counts. The question itself is never logged.

### 7. Shut off the old pieces

- **Vector Search:** if an index is still deployed, undeploy it (**Vertex AI → Vector Search → Index endpoints**), then delete the endpoint and the index. In Cloud Shell, the same thing is:

  ```bash
  gcloud ai index-endpoints list --region=us-central1
  gcloud ai index-endpoints undeploy-index ENDPOINT_ID --region=us-central1 --deployed-index-id=Stellantis_Index_Deployed
  ```

- **OpenAI:** after deleting `OPENAI_API_KEY` in step 5, revoke the key in your OpenAI account too.
- **Optional:** the Firestore `contract_chunks` collection and any Cloud Storage bucket used for the old embeddings aren't used anymore.
- **Budget alert:** under **Billing → Budgets & alerts**, set a small monthly budget, such as $10, with email alerts.

## Settings

All settings are environment variables on the Cloud Run service.

| Variable | Default | What it does |
|---|---|---|
| `GEMINI_API_KEY` | required | Gemini API key, referenced from Secret Manager |
| `FILE_SEARCH_STORE` | required | The store the setup script printed (`fileSearchStores/...`) |
| `GEMINI_MODEL` | `gemini-3.5-flash-lite` | Model that writes the answers |
| `THINKING_LEVEL` | `low` | How much the model reasons before answering: `minimal`, `low`, `medium` or `high`. `minimal` is cheapest and fastest. |
| `MAX_OUTPUT_TOKENS` | `2048` | Upper limit on answer length, which also caps cost per question |
| `MAX_QUESTION_CHARS` | `2000` | Longest question accepted |
| `RATE_LIMIT_PER_MINUTE` | `10` | Questions per minute from one IP address (`0` turns it off) |
| `DAILY_QUESTION_LIMIT` | `2000` | Questions per day per server instance (`0` turns it off) |
| `REQUEST_TIMEOUT_SECONDS` | `45` | How long to wait for Gemini |

## Cost guardrails

The `/chat` endpoint is public, so a few limits keep a runaway script from running up the bill:

- The per-IP rate limit and the daily cap above.
- `cloudbuild.yaml` caps the service at 3 instances, so the daily cap is at most 3 × `DAILY_QUESTION_LIMIT`.
- The question length and answer length caps.

The counters live in memory, so they reset when an instance restarts. The budget alert from step 7 is the backstop.

## Adding documents later

Everything in the store is searchable as soon as it's indexed. To add a document, such as job descriptions or a local agreement:

```bash
python3 setup_file_search.py add "Job Descriptions.pdf" --store fileSearchStores/union-buddy-abc123 \
    --title "Job Descriptions" --meta doc_type=job_description
```

- `--title` is what members see in the answer's Sources line.
- `--meta key=value` adds searchable labels. For documents that apply to only some plants, add `--meta plant="Warren Truck"`. The site already sends the member's plant (`plantLocation`), so the backend can later limit searches to their plant's documents.
- `python3 setup_file_search.py list --store fileSearchStores/...` shows what's loaded.
- `python3 setup_file_search.py ask "your question" --store fileSearchStores/...` tries a question from the command line.

## Development

```bash
pip install -r requirements-dev.txt
pytest
```

The tests don't need network access or an API key. They use a fake Gemini client, plus a local stand-in for the Gemini API that exercises the real `google-genai` SDK.

To run the backend locally, set the environment variables and run `python main.py`. It listens on port 8080.

## Files

- `main.py`: the chat backend
- `scripts/setup_file_search.py`: loads documents into File Search
- `tests/`: tests for both
- `unionbuddy.app/`: the website (unchanged)
- `ingest.py`, `Archive/`: the old OpenAI and Vector Search pipeline, kept for reference and no longer used
