# Phase 8: Enterprise hardening (not built yet)

## Goal

Close the gaps between the demo and an enterprise RAG system: real identity, access control that blocks something, better retrieval, and tests.

## Current gaps

| Area | What the code does today | Where |
|---|---|---|
| Authentication | `principal()` always returns `demo-operator`, tenant `demo-workspace`, admin | `app/demo_context.py` |
| Document ACL | Every upload gets `allowed_groups=["workspace"]`, which the demo user always has | `app/main.py:75` |
| Admin check | `/api/admin/metrics` has no `p.admin` check | `app/main.py:148` |
| Reranking | One Pinecone query, `top_k=5`, cosine score only | `app/vector.py`, `app/graph.py:30` |
| HITL trigger | Keyword match on 4 phrases | `app/main.py:121` |
| Ingestion | Runs inside the upload request | `app/main.py:87` |
| Tests | No automated tests for the app flows | `test/` |

## Work items

1. **Authentication.** Replace `principal()` with a FastAPI dependency that verifies an OIDC JWT from Cognito, Entra ID or Okta. Map the token claims to `subject`, `tenant`, `groups` and `admin`. Every route already uses `Depends(principal)`, so only that one function changes.
2. **Authorization.** Let the uploader choose `allowed_groups` (limited to groups they belong to). Add the admin check to `/api/admin/metrics`.
3. **Reranking.** In `retrieve()`, ask Pinecone for about 20 candidates, rerank them with a rerank model such as Cohere Rerank 3.5, and keep the top 5.
4. **Async ingestion.** Send the S3 key to SQS from `/api/documents/complete` and run `process_s3_key()` in a separate worker.
5. **HITL classifier.** Replace the keyword list with an intent check that does not flag "How do I export a report?".
6. **Tests and evaluation.** Add `pytest` tests for upload, chat, guardrails and approvals. Add a small question set with expected sources to measure retrieval quality before and after reranking. Run both in the CI `integration` job.

## Deliverables

| # | Deliverable | How to check it |
|---|---|---|
| 8.1 | JWT authentication | A request without a valid token gets 401 |
| 8.2 | Per-user principal | Two users from different tenants cannot see each other's documents or chat history |
| 8.3 | Enforced document ACL | A user outside a document's `allowed_groups` gets "no evidence" for questions about it |
| 8.4 | All admin routes protected | A non-admin gets 403 on every `/api/admin/*` and approval route |
| 8.5 | Reranked retrieval | The evaluation set scores higher with reranking than without, and the report shows both numbers |
| 8.6 | Async ingestion | A large upload returns at once with `processing`, then reaches `ready` |
| 8.7 | Tests in CI | The `integration` job runs `pytest` and fails the pipeline on a failing test |
