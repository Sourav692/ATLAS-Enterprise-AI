# Phase 1: Cloud setup and configuration

**Status:** done.

## Goal

Every external service the app calls exists, and the app can reach it with the credentials in `.env`.

## Files

- `.env.example`: the list of variables
- `.env`: your real values (git-ignored, never commit it)
- `app/config.py`: loads and types every variable
- `requirements.txt`: dependencies

## Steps

1. Create the Python environment.
   ```bash
   uv venv --python 3.12
   uv pip install -r requirements.txt
   ```
2. Create an IAM user (or use a profile) with `s3:PutObject` and `s3:GetObject` on the bucket. The app uses AWS only for S3.
3. Create an OpenRouter API key at https://openrouter.ai/keys and add credits. The app calls `openai/text-embedding-3-small` (1024 dimensions) and `amazon/nova-lite-v1` through it.
4. Create a private, encrypted S3 bucket. Add the CORS rule that allows `PUT` from `http://127.0.0.1:8000` and `http://localhost:8000`.
5. Create a Pinecone API key. Do not create the index by hand. Phase 3 creates it.
6. Create a Render PostgreSQL database. Copy the External Database URL and add `?sslmode=require`.
7. Get a Rius API key from GlassFlow, or set `RIUS_DISABLED=true`.
8. Copy `.env.example` to `.env` and fill in every value.

## Deliverables

| # | Deliverable | How to check it |
|---|---|---|
| 1.1 | `.venv` with all dependencies | `python -c "import fastapi, langgraph, pinecone, boto3, psycopg"` exits 0 |
| 1.2 | Complete `.env` | `python test.py` prints the embed model ID |
| 1.3 | OpenRouter access for both models | `python test/openrouter_test.py` prints `Embedding OK` and `Chat OK` |
| 1.4 | Private S3 bucket with CORS | The bucket's Permissions tab shows the CORS JSON and "Block all public access: On" |
| 1.5 | Pinecone API key | Key is in `.env` and the Pinecone console shows the project |
| 1.6 | Render PostgreSQL URL | `DATABASE_URL` ends with `sslmode=require` |
| 1.7 | Rius key or kill switch | `RIUS_API_KEY` is set, or `RIUS_DISABLED=true` |

## Watch out for

- A bucket outside `us-east-1` needs SigV4 presigned URLs. `app/aws.py` sets this, otherwise uploads get `307 TemporaryRedirect`.
- The project first used Amazon Bedrock. It moved to OpenRouter because a new AWS account cannot call Bedrock until AWS verifies it.
- Use the URL-encoded form of a database password that contains `@`, `/` or `#`.
