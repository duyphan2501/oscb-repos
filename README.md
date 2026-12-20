# OptiBot Mini-Clone

An automated pipeline that syncs articles from support.optisigns.com into a Google Gemini File Search Store to power the OptiBot Assistant via delta-sync updates.

## Setup

```bash
git clone https://github.com/duyphan2501/oscb-repos
cd oscb-repos
pip install -r requirements.txt
cp .env.sample .env
```

Fill in `.env`:

- `GEMINI_API_KEY` — your Google Gemini API key (from Google AI Studio).
- `FILE_SEARCH_STORE_NAME` — create the File Search Store once with the command below, then copy the printed resource name (`fileSearchStores/...`) into `.env`:

```bash
python scripts/create_vector_store.py
```

## How to run locally

Run directly with Python:

```bash
python main.py
```

Test asking a question via CLI:

```bash
python ask.py "How do I add a YouTube video?"
```

Or run with Docker (builds once, runs once, then exits):

```bash
docker build -t renew-docs-ob .
docker run --rm \
  -e GEMINI_API_KEY=AIza-xxxx \
  -e FILE_SEARCH_STORE_NAME=fileSearchStores/xxxx \
  -e MAX_ARTICLES=30 \
  renew-docs-ob
```

## Chunking strategy

Measured across the 30 scraped Markdown articles via `python scripts/token_stats.py` (`~4 chars/token`): **min 227**, **median 889**, **mean 1,074**, **P75 1,416**, **P90 1,939**, **max 3,635 tokens** (5/30 ≤ 500, 23/30 in 500–2,000, 2/30 > 2,000).

Instead of relying on Gemini's undocumented auto-chunking defaults, the uploader sends an explicit `white_space_config` of **`500` tokens per chunk** with **`50` overlap tokens** (10%):

- Short articles (≤ 500 tokens) remain intact in a single chunk.
- Typical articles (500–2,000 tokens) split into 2–4 focused chunks so retrieval pinpoints specific setup steps without losing context across boundaries.
- Overlap can be tuned via environment variables (`CHUNK_SIZE_TOKENS` and `CHUNK_OVERLAP_TOKENS`).

Because the Gemini API does not expose the exact chunk count created during indexing, the upload job reports an `estimated_chunks` value calculated locally using the same ~4 characters/token estimator and configured chunk size/overlap.

## Daily job logs

The job runs automatically once a day on Railway (Cron Job service).
Railway does not provide a public, no-login link to view logs, so only the last run's result is included as a screenshot artefact:
![Last Run Artefact](./assets/LastRunArtefact.PNG)

## Screenshot

Assistant answering the sample question **"How do I add a YouTube video?"** with "Article URL:" citations:

![Sample answer](./assets/SampleQuestionAnswering.PNG)
