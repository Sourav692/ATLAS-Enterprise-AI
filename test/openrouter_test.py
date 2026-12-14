"""Smoke test for the OpenRouter models used by the app. Run: python test/openrouter_test.py"""
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
from app.aws import embed, answer  # noqa: E402
from app.config import settings  # noqa: E402

vector = embed('Hello OpenRouter')
assert len(vector) == settings().embed_dim, len(vector)
print(f'Embedding OK: {settings().embed_model}, {len(vector)} dimensions')

reply = answer('What colour is the sky in the evidence?', '[1] The sky is blue.')
assert reply.strip(), 'empty chat reply'
print(f'Chat OK: {settings().chat_model}: {reply[:120]}')
