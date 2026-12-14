# Phase 3: Document ingestion

## Goal

An uploaded file is parsed, chunked, embedded through OpenRouter (`openai/text-embedding-3-small`) and stored in Pinecone. Its row in `documents` moves from `pending` to `ready`.

## Files

- `app/aws.py`: S3 client, presigned URLs, `embed()` (OpenRouter, 1024 dimensions)
- `app/vector.py`: creates the Pinecone index on first use, `upsert()`, `search()`
- `worker/ingest.py`: `process_s3_key()` runs the whole pipeline

## How it works

1. The browser asks `POST /api/documents/uploads` for a presigned URL. Allowed types are `.pdf`, `.docx`, `.txt` and `.md`.
2. The browser PUTs the file straight to S3 under `tenants/<tenant>/incoming/<doc_id>/v1<suffix>`.
3. The browser calls `POST /api/documents/complete`. That call runs `process_s3_key()` inside the request.
4. `parse()` reads text page by page. PDFs keep their page numbers. DOCX and text files count as one page.
5. `chunks()` splits text into 1,200-character pieces with 180 characters of overlap.
6. Each chunk is embedded and upserted into the namespace `tenant-<tenant>`. The vector metadata holds `document_id`, `title`, `page`, `text`, `allowed_groups` and `owner_sub`.
7. The document status becomes `ready`, and an `ingest_ready` audit event records the chunk count.

## Steps

You can test the upload and ingestion from the terminal with three API calls, without the UI. Phase 6 repeats this through the browser.

1. Create the Pinecone index and wait for it to be ready:

   ```bash
   source .venv/bin/activate
   python -c "from app.vector import index; print(index().describe_index_stats())"
   ```

   The first call creates `atlas-enterprise-ai-index` (1024 dimensions, cosine, serverless). It can take up to `PINECONE_READY_TIMEOUT` seconds (default 180).
2. Start the API in one terminal:

   ```bash
   uvicorn app.main:app --reload
   ```
3. In a second terminal, ask for a presigned upload URL. This adds a `documents` row with status `pending`. `FILE` can be any real `.pdf`, `.docx`, `.txt` or `.md` path. Do not paste `#` comments into zsh: it runs them as a command unless `setopt interactive_comments` is on.

   ```bash
   FILE=docs/Atlas_Enterprise_AI_Project_docs.pdf
   RESP=$(curl -s -X POST http://127.0.0.1:8000/api/documents/uploads \
     -H 'Content-Type: application/json' \
     -d "{\"filename\": \"$(basename "$FILE")\"}")
   echo "$RESP"
   DOC_ID=$(echo "$RESP" | python -c "import sys,json; print(json.load(sys.stdin)['document_id'])")
   URL=$(echo "$RESP" | python -c "import sys,json; print(json.load(sys.stdin)['upload_url'])")
   ```
4. Upload the file straight to S3. The URL expires after 300 seconds, and the `Content-Type` header must be `application/octet-stream` because the signature includes it.

   ```bash
   curl -s -X PUT "$URL" -H 'Content-Type: application/octet-stream' \
     --upload-file "$FILE" -w 'S3 status: %{http_code}\n'
   ```

   Expect `S3 status: 200`. A `403 SignatureDoesNotMatch` means the header differs or the URL expired.
5. Tell the API the upload is done. This runs `process_s3_key()` and returns when ingestion ends.

   ```bash
   curl -s -X POST http://127.0.0.1:8000/api/documents/complete \
     -H 'Content-Type: application/json' \
     -d "{\"document_id\": \"$DOC_ID\"}"
   ```

   Expect `{"status":"ready"}`. A `502` means ingestion failed: read the uvicorn log.
6. Check the result:

   ```bash
   S3_BUCKET=$(python -c "from app.config import settings; print(settings().s3_bucket)")
   aws s3 ls "s3://$S3_BUCKET/tenants/demo-workspace/incoming/$DOC_ID/"
   python -c "from app.vector import index; print(index().describe_index_stats())"
   ```

   Then run the SQL checks in the deliverables table below.

Curl talks to S3 directly, so the S3 CORS rule does not apply here. CORS matters only for the browser upload in Phase 6.

## Deliverables

| #   | Deliverable                                                                                                                     | How to check it                                                                           |
| --- | ------------------------------------------------------------------------------------------------------------------------------- | ----------------------------------------------------------------------------------------- |
| 3.1 | Pinecone index `atlas-enterprise-ai-index` (the `config.py` default, used because `.env` sets no `PINECONE_INDEX_NAME`) | The Pinecone console shows dimension 1024 and metric cosine                               |
| 3.2 | File stored in S3                                                                                                               | The object exists under `tenants/demo-workspace/incoming/`                              |
| 3.3 | Vectors in the tenant namespace                                                                                                 | `describe_index_stats()` shows a non-zero count for `tenant-demo-workspace`           |
| 3.4 | Document marked ready                                                                                                           | `SELECT title, status FROM documents;` shows `ready`                                  |
| 3.5 | Audit record                                                                                                                    | `SELECT * FROM audit_events WHERE action='ingest_ready';` returns a row with `chunks` |

## Watch out for

- Scanned PDFs have no text layer. `extract_text()` returns an empty string and you get zero chunks. OCR is not built.
- Ingestion runs in the request. A large file can time out the upload call. Production would move this to a queue such as SQS.
- If the index already exists with a different dimension, `index()` raises an error. Use a new index name or set `EMBED_DIM` to match.
