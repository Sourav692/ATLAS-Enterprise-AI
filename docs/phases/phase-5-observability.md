# Phase 5: Observability with GlassFlow Rius

## Goal

Every graph node and every external call shows up as a timed trace in the Rius dashboard. No document text, prompt or secret leaves the app.

## Files

- `app/observability.py`: `initialize()` and the `@trace(name)` decorator
- `app/graph.py`: traces `chat` (the root span), `guard`, `retrieve`, `no_evidence`, `generate`, `validate`
- `app/vector.py`: traces `upsert` and `search`
- `app/aws.py`: traces `embed` and `answer` (the OpenRouter calls)
- `worker/ingest.py`: traces `process_s3_key`, the whole ingestion run

## How it works

- `initialize()` turns tracing on only when `RIUS_API_KEY` is set and `RIUS_DISABLED` is not `true`. Without a key, no telemetry is sent.
- `@trace` wraps a function with `rius.observe(capture_input=False, capture_output=False)`. Traces record name, duration and errors, but no arguments or return values.
- If the `rius` package is missing, `@trace` returns the function unchanged and the app runs without tracing.

## Steps

Open two terminals in the repo root and run `source .venv/bin/activate` in both. Terminal A runs the server. Terminal B sends requests. Keep the Rius dashboard open in the browser and filter it by the service name `atlas-ai-enterprise`.

### 5.1 Tracing turned on

1. Check `.env` has `RIUS_API_KEY` set, `RIUS_SERVICE_NAME=atlas-ai-enterprise` and `RIUS_DISABLED=false`.
2. In terminal A, start the server:
   ```bash
   uvicorn app.main:app --reload
   ```
3. Pass if the startup log contains `Rius observability enabled`. The line `rius.init() was already called; keeping the existing configuration` may also appear. That is expected (see "Watch out for").

### 5.2 Ingestion traces

1. In terminal B, upload a small file through the Phase 3 API calls. This example uses the phase index, which is a real Markdown file:
   ```bash
   FILE=docs/phases/README.md
   RESP=$(curl -s -X POST http://127.0.0.1:8000/api/documents/uploads \
     -H 'Content-Type: application/json' \
     -d "{\"filename\": \"$(basename "$FILE")\"}")
   DOC_ID=$(printf '%s' "$RESP" | python -c "import sys,json; print(json.load(sys.stdin)['document_id'])")
   URL=$(printf '%s' "$RESP" | python -c "import sys,json; print(json.load(sys.stdin)['upload_url'])")
   curl -s -X PUT "$URL" -H 'Content-Type: application/octet-stream' --upload-file "$FILE" -w 'S3 status: %{http_code}\n'
   curl -s -X POST http://127.0.0.1:8000/api/documents/complete \
     -H 'Content-Type: application/json' -d "{\"document_id\": \"$DOC_ID\"}"
   ```

   Expect `S3 status: 200`, then `{"status":"ready"}`. Terminal A logs `Ingested document <id> chunks=<N>`.
2. In the Rius dashboard, open the newest `process_s3_key` trace.
3. Pass if it contains `<N>` `embed` spans and at least one `upsert` span. `upsert` sends 50 vectors per call, so a small file has one.

### 5.3 Chat traces

1. In terminal B, define the `ask` helper from Phase 4, step 2, if this shell does not have it yet.
2. Ask one question the documents answer and one they do not:
   ```bash
   ask "What is the goal of Atlas Enterprise AI?"
   ask "What is the boiling point of mercury?"
   ```
3. In Rius, open the two newest `chat` traces.
4. Pass if the answered trace has this tree, and the second trace stops at `no_evidence` without `generate` or `answer`:
   ```text
   chat
   ├── guard
   ├── retrieve
   │   ├── embed
   │   └── search
   ├── generate
   │   └── answer
   └── validate
   ```

`ask` calls `/api/chat`. A question that the input guardrail or the HITL check stops never reaches `chat()`, so it creates no trace. That is expected.

### 5.4 Latency per stage

1. Open the answered `chat` trace from 5.3.
2. Read the duration of each span. Pass if you can see separate times for:
   - `answer`: the OpenRouter chat call, usually the largest
   - `embed` inside `retrieve`: the OpenRouter embedding call
   - `search`: the Pinecone query. The first query after a server start is slower because the client connects to Pinecone.
3. The `chat` span duration is the total. It should be close to the sum of the child spans.

### 5.5 No content in telemetry

1. Open the `answer`, `generate` and `retrieve` spans from the answered trace.
2. Look at each span's attributes, input and output fields.
3. Pass if none of them contains the question text, the answer text or any document text. You should see only names, timings, status and service metadata.

### 5.6 Kill switch

1. In terminal A, stop the server with Ctrl+C. Start it again with tracing turned off. The shell variable overrides the value in `.env`, so you do not need to edit the file:
   ```bash
   RIUS_DISABLED=true uvicorn app.main:app --reload
   ```
2. Pass if the log says `Rius observability disabled (no key or kill switch)`.
3. In terminal B, ask one question:
   ```bash
   ask "What is the goal of Atlas Enterprise AI?"
   ```
4. Wait one minute and refresh Rius. Pass if no new `chat` trace appears.
5. Stop the server and start it again normally with `uvicorn app.main:app --reload`.

### Optional: automated check

`scripts/check_observability.py` checks 5.1, 5.3, 5.4 and 5.5 in one run and confirms that Rius accepted the spans. It records spans locally as well as sending them, so you do not need the dashboard:

```bash
python scripts/check_observability.py
```

Expect `PASS` on every line, ending with `PASS delivery: spans exported to Rius`. It makes one OpenRouter chat call and two embedding calls. It does not upload anything, so use the manual 5.2 steps for ingestion spans.

## Deliverables

| #   | Deliverable             | How to check it                                                                                                                            |
| --- | ----------------------- | ------------------------------------------------------------------------------------------------------------------------------------------ |
| 5.1 | Tracing turned on       | The startup log says `Rius observability enabled`                                                                                        |
| 5.2 | Ingestion traces        | `process_s3_key`, `embed` and `upsert` spans appear after an upload                                                                  |
| 5.3 | Chat traces             | Each question shows `guard`, `retrieve` (with `embed` and `search` inside), then `generate` (with `answer`) or `no_evidence` |
| 5.4 | Latency per stage       | You can read how long OpenRouter and Pinecone each took for one question                                                                   |
| 5.5 | No content in telemetry | Span details show no prompt, answer or document text                                                                                       |
| 5.6 | Kill switch works       | With `RIUS_DISABLED=true` the log says disabled and no new traces arrive                                                                 |

## Watch out for

- `initialize()` passes `capture_content=False` as a fixed value. It ignores `RIUS_CAPTURE_CONTENT`, so changing that variable has no effect.
- Call `initialize()` before the traced modules load, or their decorators run before Rius is ready.
- `initialize()` runs twice at startup, once from `worker/ingest.py` and once from `app/main.py`. The log shows `rius.init() was already called; keeping the existing configuration`. This is harmless.
