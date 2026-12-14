"""Check the Phase 5 observability deliverables without the UI.

Imports the app the same way uvicorn does (so Rius starts exactly as in production),
runs one embed + Pinecone search and one chat through the graph, then reports:
  - which spans were created (recorded locally with an in-memory exporter)
  - per-span duration
  - whether any span carries prompt/answer/document text
  - whether the spans were delivered to Rius (client.flush() result)

Run from the repo root: python scripts/check_observability.py
Needs at least one `ready` document. Makes one OpenRouter chat call and two embedding calls.
"""
import logging
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
logging.basicConfig(level=logging.INFO, format='%(name)s: %(message)s')

import app.main  # noqa: E402,F401  (runs initialize() as in production)
import rius.client as rius_client  # noqa: E402
from opentelemetry.sdk.trace.export import SimpleSpanProcessor  # noqa: E402
from opentelemetry.sdk.trace.export.in_memory_span_exporter import InMemorySpanExporter  # noqa: E402

client = rius_client._current_client
if client is None:
    sys.exit('FAIL 5.1: Rius is not initialized (no RIUS_API_KEY, RIUS_DISABLED=true, or init error above)')
print('PASS 5.1: Rius initialized')

local = InMemorySpanExporter()
client._provider.add_span_processor(SimpleSpanProcessor(local))

from app.aws import embed  # noqa: E402
from app.demo_context import principal  # noqa: E402
from app.rag import chat  # noqa: E402
from app.vector import search  # noqa: E402

p = principal()
QUESTION = 'What is the goal of Atlas Enterprise AI?'
hits = search(p.tenant, embed('Atlas project goal'), p.groups, p.subject)
result = chat(p, QUESTION)

spans = local.get_finished_spans()
names = [s.name for s in spans]
print(f'\nSpans recorded ({len(spans)}):')
for s in spans:
    print(f'  {s.name:<12} {(s.end_time - s.start_time) / 1e6:8.1f} ms  status={s.status.status_code.name}')

expected_ingest = {'embed', 'search'}  # upsert/process_s3_key need a real upload; see Phase 3
expected_chat = {'chat', 'guard', 'retrieve', 'embed', 'search', 'generate', 'answer', 'validate'}
missing = (expected_ingest | expected_chat) - set(names)
if result['status'] != 'answered':
    missing -= {'generate', 'answer', 'validate'}
    expected_chat -= {'generate', 'answer', 'validate'}
print(('PASS' if not missing else 'FAIL') + f' 5.2/5.3: expected spans present; missing={sorted(missing) or "none"}')

timed = {n for n in names if n in ('answer', 'search', 'embed')}
print(('PASS' if {'answer', 'search'} <= timed or result['status'] != 'answered' else 'FAIL')
      + ' 5.4: OpenRouter (answer/embed) and Pinecone (search) durations visible above')

leaks = []
needles = [QUESTION, result['answer'][:40]] + [h['metadata'].get('text', '')[:40] for h in hits]
for s in spans:
    blob = ' '.join(str(v) for v in (s.attributes or {}).values())
    if any(n and n in blob for n in needles):
        leaks.append(s.name)
print(('PASS' if not leaks else 'FAIL') + f' 5.5: no prompt/answer/document text in span attributes; leaking spans={leaks or "none"}')

delivered = client.flush()
print(('PASS' if delivered else 'FAIL') + ' delivery: spans exported to Rius' + ('' if delivered else ' (check the warning above: key, endpoint or network)'))
